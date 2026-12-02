"""Hybrid model router: the agent loop that drives the tie-out tool layer.

The design decided for the engine is a hybrid: a cheap open-weight model runs the
routine agentic steps (gather the tie-out, earnings, issues by calling tools), and
a stronger model (Claude) writes the final synthesis and verifies it. This module
is that loop. The deterministic tools (agent_tools) do all the arithmetic; the
models only decide what to look at and how to say it.

House rules this follows (CLAUDE.md / AGENTS.md):
  * No live model call without configured, authorized credentials. The loop takes
    injected ``ModelClient`` objects; ``from_env()`` builds real ones only when keys
    are present, and tests use a ``ScriptedModel`` with no network.
  * Every step is recorded. ``RunResult.to_dict()`` is a visible workflow history:
    which model ran, which tools it called, and exactly what each returned.
  * No fabricated numbers. The models never compute; they call tools, and the tool
    results (each figure already carrying its source) are what the synthesis rests
    on. The strong-model system prompt forbids inventing figures.
  * Baseline vs hybrid is a config, not a rewrite: pass ``strong_model=None`` (or the
    same client for both) to get an all-one-model baseline to compare the hybrid
    against, which is exactly what the frontier-experiment rubric asks for.

NOTE: ``ScriptedModel`` and ``AgentRouter`` are exercised offline by the tests. The
live adapters (``AnthropicModel``, ``OpenAICompatibleModel``) are NOT exercised in
CI - they need a credentialed smoke test before anyone trusts the live path.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import dataclass, field
from typing import Protocol

from . import agent_tools
from .agent_tools import Session


# --------------------------------------------------------------------------- #
# Neutral conversation types. Each ModelClient translates these to/from its own
# wire format, so the loop itself is provider-neutral.
# --------------------------------------------------------------------------- #

@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict = field(default_factory=dict)


@dataclass
class ModelResponse:
    """What a model returned: free text, tool calls, or both."""
    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)


class ModelClient(Protocol):
    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> ModelResponse:
        """messages are neutral dicts (see _user/_assistant/_tool_result below).
        tools are JSON-schema specs in the flavor this client expects."""
        ...


def _user(text: str) -> dict:
    return {"role": "user", "text": text}


def _assistant(resp: ModelResponse) -> dict:
    return {"role": "assistant", "text": resp.text, "tool_calls": resp.tool_calls}


def _tool_result(call: ToolCall, result: dict) -> dict:
    return {"role": "tool", "tool_call_id": call.id, "name": call.name,
            "content": json.dumps(result)}


# --------------------------------------------------------------------------- #
# Transcript / result
# --------------------------------------------------------------------------- #

@dataclass
class Step:
    model: str                      # "routine" | "strong"
    text: str | None
    tool_calls: list[dict] = field(default_factory=list)   # [{name, arguments}]
    tool_results: list[dict] = field(default_factory=list)  # [{name, result}]

    def to_dict(self) -> dict:
        return {"model": self.model, "text": self.text,
                "tool_calls": self.tool_calls, "tool_results": self.tool_results}


@dataclass
class RunResult:
    final_text: str | None
    steps: list[Step]
    stopped: str                    # "done" | "max_steps" | "time_budget"
    elapsed: float = 0.0            # wall-clock seconds for the whole run, synthesis included

    def to_dict(self) -> dict:
        return {"final_text": self.final_text, "stopped": self.stopped,
                "elapsed": round(self.elapsed, 2),
                "steps": [s.to_dict() for s in self.steps]}

    def tool_calls_made(self) -> list[str]:
        return [c["name"] for s in self.steps for c in s.tool_calls]


# --------------------------------------------------------------------------- #
# System prompts
# --------------------------------------------------------------------------- #

ROUTINE_SYSTEM = (
    "You prepare a small business's records for sale. Use the tools to gather the "
    "facts: the revenue tie-out, adjusted earnings, add-back candidates, issues a "
    "buyer will raise, and the readiness score. Call tools until you have what you "
    "need, then stop. Do not compute or guess any number yourself - the tools are "
    "the only source of figures. Do not write the final report; another step does that."
)

STRONG_SYSTEM = (
    "You write the final, blind buyer-facing synthesis for a business being prepared "
    "for sale, using ONLY the tool results already gathered in this conversation. "
    "Every figure must appear in a tool result; never invent or adjust one. Keep any "
    "value range and readiness score labelled as an ESTIMATE, as the tools return "
    "them. Name no people, customers, or towns. Plain, factual tone."
)


# --------------------------------------------------------------------------- #
# The loop
# --------------------------------------------------------------------------- #

class AgentRouter:
    """Runs the hybrid loop over one engagement.

    routine_model drives the tool-calling loop. When it stops calling tools, its
    gathered conversation is handed to strong_model for the final synthesis. With
    strong_model=None the routine model's own last text is the final answer (the
    single-model baseline).
    """

    def __init__(self, session: Session, routine_model: ModelClient,
                 strong_model: ModelClient | None = None, *, max_steps: int = 8):
        self.session = session
        self.routine = routine_model
        self.strong = strong_model
        self.max_steps = max_steps
        self.tool_specs = agent_tools.specs("anthropic")

    def run(self, task: str, *, time_budget: float | None = None) -> RunResult:
        """time_budget (seconds) stops the routine loop before it starts another model
        call once that much time has passed; the strong model still writes from what
        was gathered. It is checked between calls, so a caller with a hard limit (a web
        request) also needs per-call timeouts on the clients - see from_env(timeout=)."""
        start = time.monotonic()
        messages: list[dict] = [_user(task)]
        steps: list[Step] = []
        stopped = "max_steps"

        for _ in range(self.max_steps):
            if time_budget is not None and time.monotonic() - start >= time_budget:
                stopped = "time_budget"
                break
            resp = self.routine.complete(ROUTINE_SYSTEM, messages, self.tool_specs)
            messages.append(_assistant(resp))

            if not resp.tool_calls:
                stopped = "done"
                steps.append(Step("routine", resp.text))
                break

            results = []
            for call in resp.tool_calls:
                result = agent_tools.dispatch(self.session, call.name, call.arguments)
                messages.append(_tool_result(call, result))
                results.append({"name": call.name, "result": result})
            steps.append(Step(
                "routine", resp.text,
                tool_calls=[{"name": c.name, "arguments": c.arguments} for c in resp.tool_calls],
                tool_results=results))

        # Hand off to the strong model for synthesis + verification, if configured.
        if self.strong is not None:
            final = self.strong.complete(
                STRONG_SYSTEM,
                messages + [_user("Write the final synthesis now, using only the tool "
                                  "results above.")],
                [])  # the strong model synthesises; it does not call tools in v1
            steps.append(Step("strong", final.text))
            return RunResult(final.text, steps, stopped, time.monotonic() - start)

        final_text = steps[-1].text if steps else None
        return RunResult(final_text, steps, stopped, time.monotonic() - start)


class Deadline:
    """A ModelClient whose complete() returns, or raises TimeoutError, within ``seconds`` of
    wall-clock time - for callers with a hard limit (the staff page under gunicorn's 120 s).

    Socket timeouts alone aren't a total limit: each one restarts whenever bytes arrive, and
    some hosts (DeepSeek) send keep-alive bytes while a non-streaming reply is pending. So the
    call runs in a daemon thread; on timeout that thread is left to finish on its own and its
    answer is thrown away. Model calls touch no database, so nothing it does can collide with
    the request that gave up on it."""

    def __init__(self, inner: ModelClient, seconds: float):
        self.inner, self.seconds = inner, seconds

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> ModelResponse:
        import threading
        box: dict = {}

        def call():
            try:
                box["response"] = self.inner.complete(system, list(messages), tools)
            except BaseException as exc:  # handed back to the caller's thread below
                box["error"] = exc
        worker = threading.Thread(target=call, name="model-call", daemon=True)
        worker.start()
        worker.join(self.seconds)
        if worker.is_alive():
            raise TimeoutError(f"the model took longer than {self.seconds:g} seconds to answer")
        if "error" in box:
            raise box["error"]
        return box["response"]


# --------------------------------------------------------------------------- #
# Figure check - the deterministic half of "Claude verifies". The models never
# compute, so every dollar amount in the write-up should be one a tool returned.
# This finds the ones that aren't, so a person checks them before anything is used.
# --------------------------------------------------------------------------- #

# "$96,325", "$1,157,750.00", "$-12,650", "$1.16 million", "$1.2M", "$97k", "$1.2bn".
# A minus sign or brackets don't matter: amounts are compared by size.
_DOLLARS = re.compile(r"\$\s?-?(\d[\d,]*)(?:\.(\d+))?(?:\s?(billion|million|thousand|bn|mm|b|m|k)\b)?", re.I)
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}


def _known_numbers(obj, out: set[float]) -> set[float]:
    """Every number in the tool results: numeric fields, and numbers written inside
    strings (issue details and source lines quote amounts)."""
    if isinstance(obj, bool):
        return out
    if isinstance(obj, (int, float)):
        out.add(abs(float(obj)))
    elif isinstance(obj, str):
        for m in _NUMBER.finditer(obj):
            try:
                out.add(abs(float(m.group(0).replace(",", ""))))
            except ValueError:
                pass
    elif isinstance(obj, dict):
        for v in obj.values():
            _known_numbers(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _known_numbers(v, out)
    return out


def check_figures(result: RunResult) -> dict:
    """Which dollar amounts in the final text can be matched to a tool result.

    An amount matches when some tool-result number rounds to it at the precision it
    was written: "$96,325" must be within 50 cents, "$96,300" within $50, "$1.16 million"
    within $5,000. Only amounts written with a "$" are read ("1,157,750 dollars" is not). Only dollar amounts are checked (not percentages or counts), and a
    match says the number came from a tool, not that the sentence around it is right.
    """
    known = set()
    for s in result.steps:
        for r in s.tool_results:
            _known_numbers(r["result"], known)
    checked, unmatched = [], []
    for m in _DOLLARS.finditer(result.final_text or ""):
        whole, frac, scale = m.group(1).replace(",", ""), m.group(2) or "", (m.group(3) or "").lower()
        written = m.group(0).strip()
        written = written if len(written) <= 40 else written[:37] + "..."
        try:
            value = float(f"{whole}.{frac}" if frac else whole) * _SCALE.get(scale, 1)
            if value == 0:
                continue                              # "$0" carries no claim to check
            if scale:
                unit = _SCALE[scale] / 10 ** len(frac)
            elif frac:
                unit = 10.0 ** -len(frac)
            else:
                unit = 10.0 ** (len(whole) - len(whole.rstrip("0")))
            # Read at least two significant figures, so "$1,000,000" or "$1M" can't pass
            # for $1,157,750 - a round number that far off is for a person to look at.
            unit = min(unit, 10.0 ** (math.floor(math.log10(value)) - 1))
            tol = unit / 2
            ok = math.isfinite(value) and any(abs(k - value) <= tol for k in known)
        except (ValueError, OverflowError, ZeroDivisionError):
            ok = False                                # an amount no tool could have returned
        checked.append(written)
        if not ok:
            unmatched.append(written)
    return {"checked": len(checked), "matched": len(checked) - len(unmatched), "unmatched": unmatched}


# --------------------------------------------------------------------------- #
# Offline, deterministic model - for tests, demos, and the baseline experiment.
# --------------------------------------------------------------------------- #

class ScriptedModel:
    """A ModelClient that returns pre-set responses in order. No network.

    Give it a list of ModelResponse; each ``complete`` pops the next one. Use
    ``ScriptedModel.sweeping(names..., text=...)`` for the common case: call each
    named tool once, then stop with a final text.
    """

    def __init__(self, responses: list[ModelResponse]):
        self._queue = list(responses)
        self.calls: list[tuple[str, list[dict]]] = []   # (system, messages seen)

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> ModelResponse:
        self.calls.append((system, list(messages)))
        if not self._queue:
            return ModelResponse(text="(scripted model exhausted)")
        return self._queue.pop(0)

    @classmethod
    def sweeping(cls, *names: str, text: str = "Gathered.") -> "ScriptedModel":
        calls = [ToolCall(id=f"c{i}", name=n) for i, n in enumerate(names)]
        return cls([ModelResponse(tool_calls=calls), ModelResponse(text=text)])


# --------------------------------------------------------------------------- #
# Live adapters - credential-gated, NOT exercised by CI. Smoke-test before trust.
# --------------------------------------------------------------------------- #

class AnthropicModel:
    """Claude via the anthropic SDK (already a dependency). Strong tier."""

    def __init__(self, model: str, client=None, max_tokens: int = 1500,
                 timeout: float | None = None):
        self.model, self._client, self.max_tokens = model, client, max_tokens
        self.timeout = timeout

    def _ensure(self):
        if self._client is None:
            import anthropic
            # With a timeout set (a web request), no SDK retries either: a retry would
            # run past the caller's limit, and the person can press Try again.
            self._client = (anthropic.Anthropic() if self.timeout is None
                            else anthropic.Anthropic(timeout=self.timeout, max_retries=0))
        return self._client

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> ModelResponse:
        conv = []
        for m in messages:
            if m["role"] == "user":
                conv.append({"role": "user", "content": [{"type": "text", "text": m["text"]}]})
            elif m["role"] == "assistant":
                content = []
                if m.get("text"):
                    content.append({"type": "text", "text": m["text"]})
                for tc in m.get("tool_calls", []):
                    content.append({"type": "tool_use", "id": tc.id, "name": tc.name,
                                    "input": tc.arguments})
                conv.append({"role": "assistant", "content": content})
            elif m["role"] == "tool":
                conv.append({"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}]})
        kwargs = dict(model=self.model, max_tokens=self.max_tokens, system=system, messages=conv)
        if tools:
            kwargs["tools"] = tools
        msg = self._ensure().messages.create(**kwargs)
        text, calls = None, []
        for block in msg.content:
            if block.type == "text":
                text = (text or "") + block.text
            elif block.type == "tool_use":
                calls.append(ToolCall(id=block.id, name=block.name, arguments=dict(block.input)))
        return ModelResponse(text=text, tool_calls=calls)


class OpenAICompatibleModel:
    """An open-weight model behind an OpenAI-compatible /chat/completions endpoint
    (Together, DeepInfra, Groq, DeepSeek). Routine tier."""

    def __init__(self, model: str, base_url: str, api_key: str, max_tokens: int = 1500,
                 timeout: float = 60):
        self.model, self.base_url, self.api_key, self.max_tokens = model, base_url.rstrip("/"), api_key, max_tokens
        self.timeout = timeout

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> ModelResponse:
        import requests
        conv = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "user":
                conv.append({"role": "user", "content": m["text"]})
            elif m["role"] == "assistant":
                turn = {"role": "assistant", "content": m.get("text") or ""}
                if m.get("tool_calls"):
                    turn["tool_calls"] = [{"id": tc.id, "type": "function",
                                           "function": {"name": tc.name,
                                                        "arguments": json.dumps(tc.arguments)}}
                                          for tc in m["tool_calls"]]
                conv.append(turn)
            elif m["role"] == "tool":
                conv.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        payload = {"model": self.model, "messages": conv, "max_tokens": self.max_tokens}
        if tools:
            payload["tools"] = agent_tools.specs("openai")
            payload["tool_choice"] = "auto"
        r = requests.post(f"{self.base_url}/chat/completions", json=payload,
                          headers={"Authorization": f"Bearer {self.api_key}"}, timeout=self.timeout)
        r.raise_for_status()
        choice = r.json()["choices"][0]["message"]
        calls = [ToolCall(id=tc.get("id", f"c{i}"), name=tc["function"]["name"],
                          arguments=json.loads(tc["function"].get("arguments") or "{}"))
                 for i, tc in enumerate(choice.get("tool_calls") or [])]
        return ModelResponse(text=choice.get("content"), tool_calls=calls)


def from_env(*, timeout: float | None = None) -> tuple[ModelClient, ModelClient | None]:
    """Build (routine, strong) from environment / .env. Raises RuntimeError naming
    what is missing, so a caller never silently runs a half-configured agent.

    Routine (open-weight host, OpenAI-compatible):
        OPENWEIGHT_BASE_URL, OPENWEIGHT_API_KEY, OPENWEIGHT_MODEL
    Strong (Claude):
        ANTHROPIC_API_KEY, STRONG_MODEL (default claude-sonnet-5-5)

    timeout (seconds) caps every model call, for callers with a hard limit such as
    the staff page; None keeps each adapter's default (the CLI and self-test).
    """
    from . import ai_assist
    ai_assist._load_env()  # reuse the repo's .env loader

    base = os.environ.get("OPENWEIGHT_BASE_URL")
    key = os.environ.get("OPENWEIGHT_API_KEY")
    model = os.environ.get("OPENWEIGHT_MODEL")
    if not (base and key and model):
        raise RuntimeError("routine model not configured: set OPENWEIGHT_BASE_URL, "
                           "OPENWEIGHT_API_KEY, OPENWEIGHT_MODEL")
    routine = (OpenAICompatibleModel(model, base, key) if timeout is None
               else OpenAICompatibleModel(model, base, key, timeout=timeout))

    strong = None
    if os.environ.get("ANTHROPIC_API_KEY"):
        strong = AnthropicModel(os.environ.get("STRONG_MODEL", "claude-sonnet-5-5"), timeout=timeout)
    return routine, strong


def routine_from_env() -> ModelClient | None:
    """Just the routine (open-weight) client, or None when it isn't configured.

    Unlike ``from_env``, this never raises: it is for callers that can fall back to
    Claude (or to a person) when the cheap model isn't set up - e.g. the intake
    classifier. Returns None unless all of OPENWEIGHT_BASE_URL/_API_KEY/_MODEL are
    present, so a missing config is a quiet fallback, never a half-built client."""
    from . import ai_assist
    ai_assist._load_env()
    base = os.environ.get("OPENWEIGHT_BASE_URL")
    key = os.environ.get("OPENWEIGHT_API_KEY")
    model = os.environ.get("OPENWEIGHT_MODEL")
    if base and key and model:
        return OpenAICompatibleModel(model, base, key)
    return None


# --------------------------------------------------------------------------- #
# Live smoke test - the credentialed check the adapters above are NOT given in
# CI. It runs the real hybrid loop on the SYNTHETIC practice company (never a
# real room), so the only thing a model ever sees is synthetic data, and prints
# which model ran, which tools it called, and the synthesis. This is the proof
# that the configured keys actually work in a given environment before anyone
# trusts the live path.
# --------------------------------------------------------------------------- #

DEFAULT_SELFTEST_TASK = (
    "Tie out revenue, summarise earnings and the main diligence issues for this "
    "business, and give the readiness score."
)


def _synthetic_session() -> "Session":
    """A throwaway Session seeded with the SYNTHETIC practice company, in a temp
    database. No real seller room is ever opened by the self-test."""
    import tempfile
    from pathlib import Path

    from . import demo, store
    conn = store.connect(Path(tempfile.mkdtemp(prefix="agent_selftest_")) / "selftest.db")
    cid = demo.seed(conn)
    return Session(conn, cid, demo.as_of())


def run_selftest(routine: ModelClient, strong: ModelClient | None = None, *,
                 task: str = DEFAULT_SELFTEST_TASK, max_steps: int = 8) -> RunResult:
    """Run the hybrid loop once on the synthetic practice company and return the
    RunResult. ``routine``/``strong`` are injected so tests drive it with a
    ScriptedModel and no network; the CLI passes the real clients from_env builds.
    With ``strong=None`` this is the single-model baseline."""
    session = _synthetic_session()
    try:
        return AgentRouter(session, routine, strong_model=strong, max_steps=max_steps).run(task)
    finally:
        try:
            session.conn.close()
        except Exception:
            pass


def describe_model(m: ModelClient | None) -> str:
    """'deepseek-chat via https://api.deepseek.com/v1', 'claude-sonnet-5-5', or '(none)'."""
    if m is None:
        return "(none)"
    name = getattr(m, "model", None) or type(m).__name__
    base = getattr(m, "base_url", None)
    return f"{name} via {base}" if base else str(name)


def main(argv: list[str] | None = None) -> int:
    """`python -m intake.agent_router` - run the live hybrid self-test.

    Exit codes: 0 ran; 2 keys not configured (a config gap, not a crash);
    1 the live run raised (e.g. a bad key or an unreachable host)."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="python -m intake.agent_router",
        description="Run the hybrid analysis agent live on the SYNTHETIC practice "
                    "company, to confirm the configured model keys work. No real "
                    "seller data is ever sent to a model.")
    parser.add_argument("--baseline", action="store_true",
                        help="run the routine model alone (no Claude synthesis), the "
                             "single-model baseline to compare the hybrid against")
    parser.add_argument("--task", default=DEFAULT_SELFTEST_TASK,
                        help="the instruction given to the agent (default: the standard tie-out task)")
    parser.add_argument("--max-steps", type=int, default=8,
                        help="maximum routine tool-calling steps before the loop stops (default 8)")
    parser.add_argument("--json", action="store_true",
                        help="print the full RunResult (every step and tool result) as JSON")
    args = parser.parse_args(argv)

    try:
        routine, strong = from_env()
    except RuntimeError as exc:
        print("Not configured:", exc)
        print("Set the missing values in the repo's .env (see .env.example), then rerun.")
        return 2

    if args.baseline:
        strong = None

    print(f"Routine model: {describe_model(routine)}")
    print(f"Strong model:  {describe_model(strong)}"
          + ("  [baseline: routine model alone]" if args.baseline else ""))
    print(f"Task: {args.task}\n")

    try:
        result = run_selftest(routine, strong, task=args.task, max_steps=args.max_steps)
    except Exception as exc:  # a bad key, an unreachable host, a malformed response
        print(f"Live run failed ({type(exc).__name__}): {str(exc)[:400]}")
        print("Check the keys, base URL and model name in .env, then rerun.")
        return 1

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0

    print(f"Stopped: {result.stopped}   Steps: {len(result.steps)}")
    print("Tools called:", ", ".join(result.tool_calls_made()) or "(none)")
    print("\n--- synthesis (SYNTHETIC business) ---")
    print(result.final_text or "(no final text)")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
