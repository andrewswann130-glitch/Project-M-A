"""The /healthz/agent self-test endpoint (tools/intake/web.py).

Offline: the model is scripted or monkeypatched, so no network and no keys. These
pin the endpoint's contract:
  * it is 404 where /admin/inquiries is 404 (no ADMIN_PASSWORD / strict server)
  * it needs the admin password (401 without / with a wrong one)
  * missing keys -> 503 "not_configured" (a config gap, not a crash)
  * a working run -> 200 with the tools called and the synthesis, on SYNTHETIC data
  * a model failure -> 502, caught and reported, never a 500

Run: python -m pytest tools/tests/test_agent_selftest.py -q
"""
from __future__ import annotations

import base64
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import agent_router  # noqa: E402
from test_intake import _site  # noqa: E402

URL = "/healthz/agent"


def _auth(pw: str) -> dict:
    return {"Authorization": "Basic " + base64.b64encode(f"admin:{pw}".encode()).decode()}


def test_absent_without_admin_password():
    _, web, _ = _site(demo=False, admin_password=None)
    assert web.get(URL).status_code == 404


def test_requires_the_admin_password():
    _, web, _ = _site(demo=True, admin_password="correct horse")
    assert web.get(URL).status_code == 401                      # no credentials
    assert web.get(URL, headers=_auth("wrong")).status_code == 401


def test_missing_keys_report_not_configured(monkeypatch):
    def boom():
        raise RuntimeError("routine model not configured: set OPENWEIGHT_BASE_URL, ...")
    monkeypatch.setattr(agent_router, "from_env", boom)
    _, web, _ = _site(demo=True, admin_password="pw")
    r = web.get(URL, headers=_auth("pw"))
    assert r.status_code == 503
    body = r.get_json()
    assert body["status"] == "not_configured" and "OPENWEIGHT" in body["detail"]


def test_working_run_reports_tools_and_synthesis(monkeypatch):
    scripted = agent_router.ScriptedModel.sweeping(
        "tie_out", "earnings", "list_issues", "readiness_score", text="Synthetic summary.")
    monkeypatch.setattr(agent_router, "from_env", lambda: (scripted, None))
    _, web, _ = _site(demo=True, admin_password="pw")
    r = web.get(URL, headers=_auth("pw"))
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    assert body["synthetic"] is True
    assert body["stopped"] == "done"
    assert body["tools_called"] == ["tie_out", "earnings", "list_issues", "readiness_score"]
    assert body["final_synthesis"] == "Synthetic summary."


def test_a_model_failure_is_caught_as_502(monkeypatch):
    class Failing:
        def complete(self, system, messages, tools):
            raise RuntimeError("deepseek 402 Insufficient Balance")
    monkeypatch.setattr(agent_router, "from_env", lambda: (Failing(), None))
    _, web, _ = _site(demo=True, admin_password="pw")
    r = web.get(URL, headers=_auth("pw"))
    assert r.status_code == 502
    body = r.get_json()
    assert body["status"] == "error" and body["error"] == "RuntimeError"
