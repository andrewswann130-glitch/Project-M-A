"""Browser checks: things only a real browser can show. SYNTHETIC demo room, temporary files, local server.

    pip install -r requirements-test.txt
    python -m playwright install chromium          # or: set TIEOUT_BROWSER_CHANNEL=chrome to use a local Chrome
    python -m pytest tools/tests/test_browser.py -q

Locally these skip when no browser is available. With TIEOUT_REQUIRE_BROWSER=1 (CI) a missing browser FAILS:
a broken setup must never look like a pass. On failure a screenshot and trace go to test-artifacts/.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

ARTIFACTS = REPO / "test-artifacts"
REQUIRED = os.environ.get("TIEOUT_REQUIRE_BROWSER") == "1"
CHANNEL = os.environ.get("TIEOUT_BROWSER_CHANNEL") or None
WIDTHS = (1440, 1024, 768, 390)
ACCOUNT_PW = "synthetic browser passphrase"
SCREENS = ARTIFACTS / "client-flows" if os.environ.get("TIEOUT_KEEP_SCREENS") == "1" else None
STAFF_PAGES = ("/overview", "", "/numbers", "/addbacks", "/issues", "/requests", "/time", "/activity", "/client",
               "/checklist", "/releases", "/about", "/summary", "/value")
OWNER_PAGES = ("/portal", "/portal/documents", "/portal/upload", "/portal/questions", "/portal/about", "/portal/expenses", "/portal/reports",
               "/portal/templates", "/portal/templates/customer_revenue", "/portal/templates/debt_equipment")

# A control is unreachable when it sits past the right edge and no ancestor lets you scroll to it.
UNREACHABLE = """() => {
  const W = document.documentElement.clientWidth;
  const shown = e => { const b = e.getBoundingClientRect(), s = getComputedStyle(e);
    return b.width > 0 && b.height > 0 && s.visibility !== 'hidden' && !e.closest('.sr-only, .skip-link, .hp')
      && !(e.closest('details:not([open])') && !e.closest('summary')); };
  const canScroll = e => { for (let x = e.parentElement; x; x = x.parentElement) {
    if (/(auto|scroll)/.test(getComputedStyle(x).overflowX)) return true; } return false; };
  return [...document.querySelectorAll('a, button, input, select, textarea, summary')].filter(shown)
    .filter(e => { const b = e.getBoundingClientRect(); return (b.right > W + 1 || b.left < -1) && !canScroll(e); })
    .map(e => e.tagName + ' ' + (e.textContent || e.name || '').trim().slice(0, 30)); }"""
UNLABELED = """() => [...document.querySelectorAll('input:not([type=hidden]), select, textarea')]
  .filter(e => !e.closest('.hp') && !(e.id && document.querySelector('label[for="' + e.id + '"]')) && !e.closest('label')
    && !e.getAttribute('aria-label') && !e.getAttribute('aria-labelledby')).map(e => e.name)"""
OVERFLOW = "document.documentElement.scrollWidth - document.documentElement.clientWidth"
# Which elements stick out, so a failure says what to fix. Elements inside something that scrolls sideways don't count.
WIDEST = """() => { const W = document.documentElement.clientWidth;
  const inScroller = e => { for (let x = e.parentElement; x; x = x.parentElement) { if (/(auto|scroll)/.test(getComputedStyle(x).overflowX)) return true; } return false; };
  return [...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().right > W + 0.5 && !inScroller(e)).slice(0, 6)
    .map(e => e.tagName + '.' + (e.getAttribute('class') || '') + ' right=' + Math.round(e.getBoundingClientRect().right) + ' "' + (e.textContent || '').trim().slice(0, 30) + '"'); }"""
FOCUS = """() => { const e = document.activeElement, s = getComputedStyle(e);
  return e.tagName === 'BODY' || (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 1); }"""


def _unavailable(why: str):
    if REQUIRED:
        pytest.fail(f"TIEOUT_REQUIRE_BROWSER is set but the browser isn't usable: {why}", pytrace=False)
    raise unittest.SkipTest(why)


@pytest.fixture(scope="module")
def browser():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        _unavailable("Playwright is not installed (pip install -r requirements-test.txt)")
    pw = sync_playwright().start()
    b = None
    try:
        b = pw.chromium.launch(channel=CHANNEL, headless=True)
    except Exception as exc:
        if not CHANNEL and not REQUIRED:
            try:
                b = pw.chromium.launch(channel="chrome", headless=True)
            except Exception:
                b = None
        if b is None:
            pw.stop()
            _unavailable(f"could not start the browser: {str(exc)[:300]}")
    yield b
    b.close()
    pw.stop()


@pytest.fixture(scope="module")
def site():
    from werkzeug.serving import make_server
    from intake import config
    from intake.web import create_app
    d = Path(tempfile.mkdtemp(prefix="intake_browser_"))
    cfg = config.Settings(secret_key="test-only", demo_mode=True, demo_allow_uploads=False, data_dir=d, port=0, admin_password=None,
                          database_url=None, secure_cookies=False)
    log = _capture_server_log()
    server = make_server("127.0.0.1", 0, create_app(d / "intake.db", settings=cfg), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"base": f"http://127.0.0.1:{server.server_port}", "cfg": cfg, "log": log}
    server.shutdown()


def _capture_server_log() -> list[str]:
    lines: list[str] = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(self.format(record))
    logging.getLogger("werkzeug").addHandler(Keep())
    logging.getLogger("werkzeug").setLevel(logging.INFO)
    return lines


@pytest.fixture(scope="module")
def open_site():
    """A local server that takes accounts: synthetic rooms, and email written to files instead of being sent."""
    from werkzeug.serving import make_server
    from intake import auth, config, portal_db, store
    from intake.web import create_app
    d = Path(tempfile.mkdtemp(prefix="intake_accounts_"))
    cfg = config.Settings(secret_key="test-only", demo_mode=False, demo_allow_uploads=False, data_dir=d, port=0, admin_password=None,
                          database_url=None, secure_cookies=False, accounts_enabled=True, mail_provider="capture", secrets_key="k" * 40)
    app = create_app(d / "intake.db", settings=cfg)
    conn = store.connect(d / "intake.db")
    room = store.add_client(conn, "SYNTHETIC Browser Room", "setup")
    portal_db.seed_checklist(conn, room, "setup")
    portal_db.create_user(conn, "staff.b@example.test", "SYNTHETIC Staff", "staff", auth.hash_password(ACCOUNT_PW))
    log = _capture_server_log()
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"base": f"http://127.0.0.1:{server.server_port}", "cfg": cfg, "conn": conn, "d": d, "room": room, "log": log}
    server.shutdown()
    conn.close()


@pytest.fixture
def new_page(browser, request):
    """Pages for this test, with a trace. On failure everything is kept, in its own timestamped folder, and each piece
    is saved on its own: a screenshot that can't be taken must not cost us the trace, and nothing here hides the
    test's original error. Timeouts are bounded, so a stall fails as a stall."""
    contexts = []

    def make(**kw):
        c = browser.new_context(**{"viewport": {"width": 1440, "height": 900}, **kw})
        c.set_default_timeout(15_000)
        c.set_default_navigation_timeout(30_000)
        # No outside network in these checks: a slow font host can't stall a run, and pages must hold up on fallback fonts.
        c.route(re.compile(r"^https://fonts\.(googleapis|gstatic)\.com/"), lambda r: r.abort())
        c.tracing.start(screenshots=True, snapshots=True)
        c.diagnostics = {"console": [], "failed_requests": [], "slow_requests": []}
        c.on("requestfinished", lambda r: c.diagnostics["slow_requests"].append((r.url, r.timing["responseEnd"]))
             if r.timing.get("responseEnd", 0) > 3000 else None)
        c.on("requestfailed", lambda r: None if "fonts." in r.url else c.diagnostics["failed_requests"].append((r.url, r.failure)))
        contexts.append(c)
        p = c.new_page()
        p.js_errors = []
        p.on("pageerror", lambda e: p.js_errors.append(str(e)[:200]))
        p.on("console", lambda m: c.diagnostics["console"].append((m.type, m.text[:300])) if m.type in ("error", "warning") else None)
        return p

    started = time.time()
    yield make
    failed = getattr(request.node, "call_failed", False)
    folder = ARTIFACTS / f"{time.strftime('%Y%m%d-%H%M%S')}_{request.node.name}"
    if failed:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "failure.txt").write_text(f"test: {request.node.nodeid}\nseconds: {time.time() - started:.1f}\n\n"
                                            f"{getattr(request.node, 'call_error', '')}\n", encoding="utf-8")
        server_log = request.getfixturevalue("site").get("log") if "site" in request.fixturenames else None
        if server_log is not None:
            (folder / "server.log").write_text("\n".join(server_log[-300:]), encoding="utf-8")
    for n, c in enumerate(contexts):
        if failed:
            for m, page in enumerate(c.pages):
                try:
                    (folder / f"context{n}_page{m}.url.txt").write_text(page.url, encoding="utf-8")
                    page.screenshot(path=str(folder / f"context{n}_page{m}.png"), full_page=True, timeout=10_000)
                except Exception as exc:  # noqa: BLE001
                    (folder / f"context{n}_page{m}.screenshot-failed.txt").write_text(str(exc)[:1000], encoding="utf-8")
            try:
                (folder / f"context{n}_diagnostics.json").write_text(json.dumps(c.diagnostics, indent=1, default=str), encoding="utf-8")
            except Exception:  # noqa: BLE001
                pass
            try:
                c.tracing.stop(path=str(folder / f"context{n}_trace.zip"))
            except Exception as exc:  # noqa: BLE001
                (folder / f"context{n}_trace-failed.txt").write_text(str(exc)[:1000], encoding="utf-8")
        else:
            c.tracing.stop()
        c.close()


def _login(page, site, email, password):
    page.goto(site["base"] + "/login")
    page.fill("#email", email)
    page.fill("#password", password)
    page.click('form[action="/login"] button[type=submit]')
    page.wait_for_load_state()
    return page


def _staff(new_page, site, **kw):
    return _login(new_page(**kw), site, "demo-staff@tieout.example", site["cfg"].demo_staff_password)


def _owner(new_page, site, **kw):
    return _login(new_page(**kw), site, "owner@hollinscreek.example", site["cfg"].demo_owner_password)


def _room(page, site):
    page.goto(site["base"] + "/demo")
    return page.locator('a[href*="/demo/c/"]', has_text="Hollins Creek").first.get_attribute("href").split("/overview")[0]


def _layout_problems(page) -> dict:
    out = {}
    if page.evaluate(OVERFLOW) > 0:
        out["sideways scroll"] = page.evaluate(OVERFLOW)
        out["sticking out"] = page.evaluate(WIDEST)
    if unreachable := page.evaluate(UNREACHABLE):
        out["unreachable"] = unreachable[:3]
    if unlabeled := page.evaluate(UNLABELED):
        out["unlabeled"] = unlabeled[:3]
    if page.js_errors:
        out["js errors"] = page.js_errors[:2]
    return out


# ---------------------------------------------------------------- visitor

def test_exhibit_a_on_a_fresh_start_and_public_navigation(new_page, site):
    p = new_page()
    p.goto(site["base"] + "/")
    text = " ".join(p.inner_text("body").split())
    assert "Financials a buyer's lender will accept." in text and "(12,650)" in text and "$12,650" in text
    assert "Which P&L is final?" in text and "Illustrative engagement" in text
    assert "sign-in required" in text and "3,500" not in text and "Nothing more when the business sells." in text
    assert "licensed partner" not in text and "% of the sale price" not in text  # D-001: no success fee
    assert not re.findall(r"(?i)\b(audit\w*|review\w*|compilation\w*)", text)
    for word in ("not a CPA firm", "no assurance", "legal, tax or investment advice"):
        assert word in text
    p.set_viewport_size({"width": 390, "height": 844})
    p.goto(site["base"] + "/")
    p.click("#menu-toggle")
    assert p.get_attribute("#menu-toggle", "aria-expanded") == "true"
    assert p.locator("#site-nav a", has_text="Client sign in").is_visible()
    p.keyboard.press("Escape")
    assert p.evaluate("document.activeElement.id") == "menu-toggle"


def test_the_finding_sits_beside_the_headline_on_desktop_and_below_the_actions_on_a_phone(new_page, site):
    """The redesign's main visual: the SYNTHETIC FY2024 finding. Desktop: to the right of the headline.
    Phone: straight after the two actions, before anything else."""
    p = new_page()
    p.goto(site["base"] + "/")
    h1, ex = p.locator("#hero-h").bounding_box(), p.locator(".hero .finding").bounding_box()
    assert ex["x"] > h1["x"] + h1["width"] and ex["y"] < h1["y"] + h1["height"], (h1, ex)
    assert p.locator(".hero .cta .btn").nth(0).inner_text() == "Book a consultation"
    assert p.locator(".hero .cta .btn").nth(1).inner_text() == "See how it works"
    p.set_viewport_size({"width": 390, "height": 844})
    p.goto(site["base"] + "/")
    actions = p.locator(".hero .cta").bounding_box()
    ex = p.locator(".hero .finding").bounding_box()
    assert actions["y"] + actions["height"] <= ex["y"] < actions["y"] + actions["height"] + 140, (actions, ex)
    assert p.evaluate(OVERFLOW) == 0


def test_sample_report_separates_the_finding_records_and_open_questions(new_page, site):
    p = new_page()
    p.goto(site["base"] + "/sample-report")
    ys = [p.locator(s).bounding_box()["y"] for s in ("#finding", "#records", "#questions")]
    assert ys == sorted(ys)
    for anchor in ("#finding", "#records", "#questions"):
        assert p.locator(f'.report-map a[href="{anchor}"]').count() == 1
    assert "Does not agree" in p.inner_text("#finding") and "Which P&L is final?" in p.inner_text("#finding")


def test_public_page_screenshots_for_the_evidence_artifact(new_page, site):
    """Proposed visual baselines for the public homepage and sample report, kept in CI's test-evidence artifact
    (test-artifacts/public-pages/) when TIEOUT_KEEP_SCREENS=1. Each page must also fit its width."""
    folder = ARTIFACTS / "public-pages" if SCREENS else None
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
    for w, h in ((1440, 900), (390, 844)):
        p = new_page(viewport={"width": w, "height": h})
        for path, name in (("/", "home"), ("/sample-report", "sample-report")):
            p.goto(site["base"] + path)
            p.wait_for_load_state("networkidle")
            assert p.evaluate(OVERFLOW) == 0, (w, path, p.evaluate(WIDEST))
            if folder:
                p.screenshot(path=str(folder / f"{name}-{w}.png"), full_page=True)


def test_readiness_form_explains_errors_and_keeps_answers(new_page, site):
    p = new_page()
    p.goto(site["base"] + "/")
    p.fill("#name", "SYNTHETIC Visitor")
    p.fill("#email", "visitor@example.com")
    p.select_option("#role", index=1)
    p.fill("#message", "SYNTHETIC browser check")
    p.check("[name=is_test]")
    p.evaluate("document.querySelector('form[action=\"/request\"]').noValidate = true")
    p.click('form[action="/request"] button[type=submit]')
    p.wait_for_load_state()
    assert "wasn't sent" in p.inner_text("#form-error") and p.input_value("#message") == "SYNTHETIC browser check"
    assert p.is_checked("[name=is_test]") and p.evaluate("document.activeElement.id") == "form-error"
    p.select_option("#revenue_band", index=1)
    p.click('form[action="/request"] button[type=submit]')
    p.wait_for_url("**/thanks")
    assert "no automatic" in p.inner_text("main").lower()


def test_sample_report_opens_and_downloads_without_sign_in(new_page, site):
    p = new_page()
    p.goto(site["base"] + "/")
    p.locator(".report-preview a", has_text="sample report").click()
    p.wait_for_url("**/sample-report")
    assert "fictional" in p.inner_text("main") and p.locator(".footnote").count() == 1
    with p.expect_download() as dl:
        p.click("text=Download this sample")
    assert "SYNTHETIC" in dl.value.suggested_filename
    assert Path(dl.value.path()).read_bytes()[:2] == b"PK"


# ---------------------------------------------------------------- staff

def test_staff_actions_stay_reachable_on_narrow_screens(new_page, site):
    # Found Nov 4: Purge, the request and checklist status controls and activity links were cut off at
    # 390 and 768px inside panels with overflow:hidden, with no way to scroll to them.
    p = _staff(new_page, site)
    room = _room(p, site)
    bad = {}
    for width in (390, 768):
        p.set_viewport_size({"width": width, "height": 900})
        for path in ("/demo", *(room + x for x in STAFF_PAGES)):
            p.goto(site["base"] + path)
            if found := p.evaluate(UNREACHABLE):
                bad[f"{width} {path.replace(room, '')}"] = found[:3]
    assert not bad, f"controls nobody can reach: {bad}"


def test_document_index_search_and_source_findings_work_at_desktop_and_phone(new_page, site):
    p = _staff(new_page, site)
    room = _room(p, site)
    p.goto(site["base"] + room)
    for width in (1440, 1024, 390):
        p.set_viewport_size({"width": width, "height": 900})
        assert p.locator("#register-tools").is_visible()
        assert p.locator("#dq").is_visible()
        assert p.evaluate(OVERFLOW) == 0
        assert p.evaluate("""() => {
          const tools = document.querySelector('#register-tools');
          const next = document.querySelector('#up') || document.querySelector('.register-wrap');
          return Boolean(tools.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING);
        }""")

    p.goto(site["base"] + room + "/issues")
    source = p.locator(".issue dl dd a[href*='/doc/']").first
    assert source.is_visible()
    filename = source.inner_text()
    source.click()
    assert p.locator(".copy-note").is_visible()
    assert filename in p.locator(".page-head h1").inner_text()
    p.locator("[data-back-to-index]").click()
    assert p.url.startswith(site["base"] + room) and "folder=" in p.url

    p.goto(site["base"] + room + "/requests")
    help_text = p.locator("p[id^='visibility-help-']").first
    assert "Internal notes stay with Tieout" in help_text.inner_text()
    assert "replies appear in the owner's portal" in help_text.inner_text()
    assert p.locator("input[name=visibility][value=internal]").first.is_checked()
    assert "staff only" in p.locator("label", has_text="Internal note").first.inner_text()
    assert "owner can see" in p.locator("label", has_text="Reply to owner").first.inner_text()


def test_ai_analysis_runs_once_and_reads_on_a_phone(new_page, site, monkeypatch):
    """The AI analysis page: keyboard-reachable choices, a run button that can't start a second set of paid calls,
    and a result (write-up, checks, every step) that fits a desktop and a phone. Scripted models, no network."""
    from intake import agent_router as ar
    calls = {"routine": 0}

    class SlowRoutine:                         # slow enough to see the busy state, then gathers and stops
        def __init__(self):
            self.inner = ar.ScriptedModel.sweeping("tie_out", "list_issues", text="Gathered.")

        def complete(self, system, messages, tools):
            calls["routine"] += 1
            time.sleep(0.6)
            return self.inner.complete(system, messages, tools)
    strong = ar.ScriptedModel([ar.ModelResponse(text="SYNTHETIC write-up. Revenue figure $123,456 is not from a tool.")])
    monkeypatch.setattr(ar, "from_env", lambda **kw: (SlowRoutine(), strong))
    p = _staff(new_page, site)
    url = site["base"] + _room(p, site) + "/ai-analysis"
    p.goto(url)
    hybrid, baseline = p.locator('input[name=mode][value=hybrid]'), p.locator('input[name=mode][value=baseline]')
    assert hybrid.is_checked()
    hybrid.focus()
    p.keyboard.press("ArrowDown")              # radios move with the arrow keys
    assert baseline.is_checked() and not hybrid.is_checked()
    p.keyboard.press("ArrowUp")
    assert hybrid.is_checked()
    assert p.get_by_role("button", name="Run AI analysis").is_visible()
    # Click, look at the busy state, and send again, all in one step inside the page: Playwright's own click waits
    # for the navigation, and a separate evaluate can land after the result page replaces this one.
    busy, disabled, label = p.evaluate("""() => new Promise(done => {
      const f = document.querySelector('form[data-busy]'), b = f.querySelector('button');
      b.click();
      setTimeout(() => { const seen = [f.getAttribute('aria-busy'), b.disabled, b.textContent]; f.requestSubmit(); done(seen); }, 50);
    })""")
    assert busy == "true" and disabled and "Running" in label
    p.wait_for_selector("text=Every step", timeout=20_000)
    assert calls["routine"] == 2               # one run: two routine calls (tools, then stop), not four
    assert "<mark>$123,456</mark>" in p.content()
    for width in (1440, 390):
        p.set_viewport_size({"width": width, "height": 900})
        assert not _layout_problems(p), (width, _layout_problems(p))


def test_staff_drawer_works_from_the_keyboard(new_page, site):
    p = _staff(new_page, site)
    room = _room(p, site)
    p.set_viewport_size({"width": 390, "height": 844})
    p.goto(site["base"] + room + "/overview")
    p.click("#nav-open")
    assert p.get_attribute("#nav", "role") == "dialog" and p.evaluate("document.activeElement.closest('#nav') !== null")
    assert p.locator("#nav .folders a").first.is_visible()
    toggle = p.locator("#nav .document-menu summary")
    assert toggle.inner_text() == ""
    assert toggle.get_attribute("aria-label") == "Document folders"
    assert p.locator("#nav .document-section > a .lbl").inner_text() == "Documents"
    row = p.locator("#nav .document-section > a")
    assert row.locator(".ix").inner_text().isdigit()
    count = row.locator(".n").bounding_box()
    assert count["x"] + count["width"] <= toggle.bounding_box()["x"]
    toggle.focus()
    toggle.press("Enter")
    assert p.locator("#nav .folders a").first.is_hidden()
    toggle.press("Enter")
    assert p.locator("#nav .folders a").first.is_visible()
    p.keyboard.press("Escape")
    assert p.get_attribute("#nav-open", "aria-expanded") == "false" and p.evaluate("document.activeElement.id") == "nav-open"
    p.click("#search-toggle")
    assert p.locator("#gq").is_visible()


def test_marketplace_is_reachable_from_staff_navigation_on_a_phone(new_page, site):
    p = _staff(new_page, site, viewport={"width": 390, "height": 844})
    room = _room(p, site)
    p.goto(site["base"] + room + "/overview")
    p.click("#nav-open")
    p.locator("#nav a", has_text="Marketplace").click()
    p.wait_for_url("**/staff/marketplace")
    assert p.locator("h1").inner_text() == "Marketplace listings"
    p.goto(site["base"] + "/ops")
    assert p.evaluate(OVERFLOW) == 0
    p.locator(".page-head .actions a", has_text="Marketplace listings").click()
    p.wait_for_url("**/staff/marketplace")


def test_add_back_needs_support_and_overlaps_are_resolved_in_the_page(new_page, site):
    p = _staff(new_page, site)
    room = _room(p, site)
    p.goto(site["base"] + room + "/addbacks")
    tag = str(int(time.time()))
    add = p.locator('form[action$="/addbacks/new"]')
    add.locator("[name=year]").fill("2025")
    add.locator("[name=label]").fill(f"SYNTHETIC ski trip {tag} on the Amex")
    add.locator("[name=amount]").fill("6400")
    add.locator("[name=evidence]").fill("no document yet")
    add.locator("button").click()
    p.wait_for_load_state()
    row = p.locator("tr", has_text=f"SYNTHETIC ski trip {tag}")
    row.locator('button[value="accepted"]').click()
    p.wait_for_load_state()
    assert "Not accepted" in p.inner_text("main") and "Choose the document" in p.inner_text("main")
    assert p.locator("tr", has_text=f"SYNTHETIC ski trip {tag}").locator('button[value="accepted"]').count() == 1
    sde_before = p.locator(".panelhead", has_text="FY2025").inner_text()
    pair = p.locator(".overlap", has_text=f"SYNTHETIC ski trip {tag}").first
    assert pair.locator(".compare-rec").count() == 2 and pair.locator(".overlap-why").inner_text().strip()
    pair.locator('button[value="separate"]').click()
    p.wait_for_load_state()
    assert "Write why these are separate" in p.inner_text("main")
    pair = p.locator(".overlap", has_text=f"SYNTHETIC ski trip {tag}").first
    pair.locator("input[name=note]").fill("SYNTHETIC: a different trip.")
    pair.locator('button[value="separate"]').click()
    p.wait_for_load_state()
    assert p.locator(".panelhead", has_text="FY2025").inner_text() == sde_before
    row = p.locator("tr", has_text=f"SYNTHETIC ski trip {tag}")
    row.locator("select[name=evidence_doc_id]").select_option(index=1)
    row.locator("input[name=basis]").fill("SYNTHETIC: the statement shows it.")
    row.locator('button[value="accepted"]').click()
    p.wait_for_load_state()
    if "Not accepted" in p.inner_text("main"):      # other demo records may also overlap it: that refusal must say so
        assert "overlap" in p.inner_text("main").lower()
    assert not p.js_errors


def test_long_filenames_wrap_instead_of_widening_the_page(new_page, site):
    p = _staff(new_page, site)
    room = _room(p, site)
    for width in (1440, 390):
        p.set_viewport_size({"width": width, "height": 900})
        p.goto(site["base"] + room)
        p.evaluate("document.querySelector('a.docname').textContent = 'SYNTHETIC_'.repeat(14) + '.pdf'")
        assert p.evaluate(OVERFLOW) <= 0, width


# ---------------------------------------------------------------- owner

def test_owner_upload_refuses_bad_files_and_reports_duplicates(new_page, site, tmp_path):
    p = _owner(new_page, site)
    good = tmp_path / "SYNTHETIC_browser_upload.csv"
    good.write_text(f"SYNTHETIC,browser,{time.time()}\n1,2,3\n")
    bad = tmp_path / "SYNTHETIC_bad.exe"
    bad.write_bytes(b"MZ not allowed")
    seen = []
    for path in (bad, good, good):
        p.goto(site["base"] + "/portal/upload")
        p.set_input_files("#files", str(path))
        p.click("#go")
        p.wait_for_url("**/portal/documents")      # sends in the background, then moves on by itself
        seen.append(p.inner_text("main"))
    assert "isn't a type we can take" in seen[0]
    assert "isn't a type" not in seen[1] and good.name in seen[1]
    assert "didn't add it again" in seen[2]


def test_owner_can_send_a_folder_with_subfolders_and_see_skipped_files(new_page, site, tmp_path):
    p = _owner(new_page, site)
    folder = tmp_path / "SYNTHETIC owner documents"
    nested = folder / "Bank"
    nested.mkdir(parents=True)
    (folder / "SYNTHETIC Folder P&L 2024.csv").write_text("Month,Revenue\nJan,733\n")
    (nested / "SYNTHETIC Folder Bank 2024.csv").write_text("Month,Deposits\nJan,734\n")
    (nested / "desktop.ini").write_text("unsupported")
    p.goto(site["base"] + "/portal/upload")
    for width in (1440, 390):
        p.set_viewport_size({"width": width, "height": 844})
        assert p.locator("#folder").is_visible()
        p.locator("#folder").focus()
        assert p.evaluate("document.activeElement.id") == "folder"
        assert p.evaluate(OVERFLOW) == 0
    p.set_input_files("#folder", str(folder))
    assert "2 ready to send" in p.locator("#folder-status").inner_text()
    p.click("#go")
    p.wait_for_function("document.querySelector('#folder-status').textContent.includes('2 received')")
    assert "1 skipped" in p.locator("#folder-status").inner_text()
    p.locator("#folder-skipped summary").click()
    assert "desktop.ini" in p.locator("#folder-problems").inner_text()
    if SCREENS:
        folder_artifacts = ARTIFACTS / "folder-upload"
        folder_artifacts.mkdir(parents=True, exist_ok=True)
        for width in (390, 1440):
            p.set_viewport_size({"width": width, "height": 844})
            p.screenshot(path=str(folder_artifacts / f"folder-upload-{width}.png"), full_page=True)
    p.click("#folder-documents")
    p.wait_for_url("**/portal/documents")
    assert "SYNTHETIC Folder P&L 2024.csv" in p.inner_text("main")
    assert "SYNTHETIC Folder Bank 2024.csv" in p.inner_text("main")


def test_questionnaire_autosave_is_honest_including_a_failed_save(new_page, site):
    p = _owner(new_page, site)
    p.goto(site["base"] + "/portal/about")
    box = p.locator("textarea[data-field]").first
    key = box.get_attribute("data-field")
    box.fill("SYNTHETIC browser answer")
    assert p.inner_text("#s_" + key) == "Not saved yet"
    p.wait_for_function(f"document.getElementById('s_{key}').textContent.startsWith('Saved at')", timeout=8000)
    p.reload()
    assert "SYNTHETIC browser answer" in p.locator("#" + key).input_value()
    p.context.route("**/portal/about", lambda r: r.fulfill(status=500, body="no") if r.request.method == "POST" else r.continue_())
    p.locator("#" + key).fill("SYNTHETIC second answer")
    p.wait_for_function(f"document.getElementById('s_{key}').textContent.startsWith('Not saved.')", timeout=8000)
    p.context.unroute("**/portal/about")


def test_owner_is_kept_out_of_staff_pages_and_other_rooms(new_page, site):
    staff = _staff(new_page, site)
    room = _room(staff, site)
    owner = _owner(new_page, site)
    for path in ("/demo", room + "/overview", room + "/addbacks", room + "/client", "/admin/inquiries"):
        assert owner.goto(site["base"] + path).status in (401, 403, 404), path
    r = owner.evaluate("""async url => (await fetch(url, {method: 'POST', body: new URLSearchParams({a: 1, b: 2, resolution: 'separate', note: 'x'})})).status""",
                       room + "/addbacks/overlaps")
    assert r in (400, 403), r


def test_view_as_client_is_read_only_on_the_server(new_page, site):
    p = _staff(new_page, site)
    room = _room(p, site)
    p.goto(site["base"] + room + "/client")
    p.locator('form[action*="view-as-client"] button').first.click()
    p.wait_for_load_state()
    assert "seeing exactly what the owner sees" in p.inner_text("body")
    assert p.locator("main form button:not([disabled])").count() == 0
    p.goto(site["base"] + "/portal/about")
    assert p.locator("textarea[data-field]").first.get_attribute("readonly") is not None
    status = p.evaluate("""async () => { const t = document.querySelector('input[name=csrf_token]');
      return (await fetch('/portal/about', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': t ? t.value : ''},
        body: JSON.stringify({field: 'history', value: 'x'})})).status; }""")
    assert status == 403
    p.locator('form[action*="view-as/exit"] button').click()


def test_a_report_reaches_the_owner_only_after_it_is_released(new_page, site):
    owner = _owner(new_page, site)
    owner.goto(site["base"] + "/portal/reports")
    before = owner.locator(".card a.btn").count()
    p = _staff(new_page, site)
    room = _room(p, site)
    p.goto(site["base"] + room + "/report")
    assert owner.goto(site["base"] + "/portal/reports") and owner.locator(".card a.btn").count() == before     # viewing isn't releasing
    p.goto(site["base"] + room + "/releases")
    p.on("dialog", lambda d: d.accept())
    p.select_option('form[action$="/releases"] select[name=kind], select[name=kind]', "sell_ready_report")
    p.click("text=Release to owner")
    p.wait_for_load_state()
    owner.goto(site["base"] + "/portal/reports")
    assert owner.locator(".card a.btn").count() == before + 1 and "Released by Tieout" in owner.inner_text("main")


# ---------------------------------------------------------------- every surface

def test_layouts_at_each_width(new_page, site):
    v = new_page()
    staff = _staff(new_page, site)
    room = _room(staff, site)
    owner = _owner(new_page, site)
    bad = {}
    for w in WIDTHS:
        for page, paths in ((v, ("/", "/sample-report", "/login")), (staff, tuple(room + x for x in STAFF_PAGES)), (owner, OWNER_PAGES)):
            page.set_viewport_size({"width": w, "height": 900})
            for path in paths:
                page.goto(site["base"] + path)
                if problems := _layout_problems(page):
                    bad[f"{w} {path.replace(room, 'ROOM')}"] = problems
    assert not bad, bad


def test_templates_tables_stay_inside_the_page_at_768(new_page, site):
    """The wide-table fix in portal.css (.sheet-wrap is position: relative): without it, hidden text in a table that
    scrolls sideways widens the whole page. Failing on purpose was checked by removing that rule."""
    owner = _owner(new_page, site, viewport={"width": 768, "height": 900})
    for kind in ("customer_revenue", "payroll", "personal_expenses", "debt_equipment"):
        assert owner.goto(f"{site['base']}/portal/templates/{kind}").status == 200, kind
        assert owner.locator(".sheet-wrap").count() >= 1, kind
        assert owner.evaluate(OVERFLOW) == 0, kind


def test_phone_layouts_hold_up_with_a_wide_font(new_page, site):
    """Repro of GitHub run 19: Linux's fallback font is wider than Windows', and a button that wouldn't wrap widened the
    page by 33px. The check had passed on the laptop. A device can end up with any font, so this forces a wide one."""
    wide = ("html, body, button, input, select, textarea, a, p, h1, h2, h3, small, b, span, td, th, label, div "
            "{ font-family: 'DejaVu Sans', Verdana, sans-serif !important; letter-spacing: .02em; }")
    owner = _owner(new_page, site, viewport={"width": 390, "height": 800})
    bad = {}
    for path in OWNER_PAGES:
        owner.goto(site["base"] + path)
        owner.add_style_tag(content=wide)
        if owner.evaluate(OVERFLOW) > 0:
            bad[path] = (owner.evaluate(OVERFLOW), owner.evaluate(WIDEST))
    assert not bad, bad


def test_every_surface_holds_up_with_web_fonts_unavailable(new_page, site):
    """Fonts are self-hosted. If they fail to load, pages fall back to system fonts and must still fit."""
    def no_fonts(p):
        p.context.route(re.compile(r"\.woff2(\?|$)"), lambda r: r.abort())
        return p
    v = no_fonts(new_page(viewport={"width": 390, "height": 800}))
    staff = no_fonts(_staff(new_page, site, viewport={"width": 768, "height": 900}))
    room = _room(staff, site)
    owner = no_fonts(_owner(new_page, site, viewport={"width": 390, "height": 800}))
    bad = {}
    for page, paths in ((v, ("/", "/sample-report", "/login", "/register", "/help")), (staff, ("/demo", "/ops", room, room + "/numbers", room + "/addbacks")), (owner, OWNER_PAGES)):
        for path in paths:
            page.goto(site["base"] + path)
            assert "Inter" not in page.evaluate("[...document.fonts].filter(f => f.status === 'loaded').map(f => f.family).join()"), path
            if problems := _layout_problems(page):
                bad[path.replace(room, "ROOM")] = problems
    assert not bad, bad


def test_the_owners_next_action_comes_before_everything_else_on_a_phone(new_page, site):
    owner = _owner(new_page, site, viewport={"width": 390, "height": 800})
    owner.goto(site["base"] + "/portal")
    top = lambda s: owner.locator(s).first.bounding_box()["y"]  # noqa: E731
    assert top(".card.attn") < top(".home-side") < top(".home-more")


def test_the_portal_header_keeps_the_business_name_readable_on_a_phone(new_page, site):
    """Adding Account and Help squeezed the name to one letter per line, with no overflow for the layout check to catch."""
    owner = _owner(new_page, site, viewport={"width": 390, "height": 800})
    owner.goto(site["base"] + "/portal")
    assert owner.locator(".bar .biz").bounding_box()["width"] > 200
    assert owner.evaluate(OVERFLOW) == 0, owner.evaluate(WIDEST)


def test_closed_account_pages_explain_themselves_on_the_demo(new_page, site):
    p = new_page()
    for w in WIDTHS:
        p.set_viewport_size({"width": w, "height": 900})
        for path in ("/register", "/forgot", "/verify/resend", "/help", "/privacy"):
            p.goto(site["base"] + path)
            assert not _layout_problems(p), (w, path, _layout_problems(p))
    p.goto(site["base"] + "/register")
    assert "public demo" in p.inner_text("main")
    assert p.locator('input[type=password]').count() == 0
    p.goto(site["base"] + "/login")
    assert "new invitation" not in p.inner_text("main")   # an invitation can't recover an existing account


def _mail_link(site, to, part):
    """Read the link from the captured email, as the recipient would."""
    import email
    from email import policy
    from intake import notify
    notify.deliver_due(site["conn"], site["cfg"])
    found = None
    for f in sorted((site["d"] / "mail_capture").glob("*.eml"), key=lambda x: x.stat().st_mtime_ns):
        m = email.message_from_bytes(f.read_bytes(), policy=policy.default)
        hit = re.search(rf"https?://\S*?(/{part}/\S+)", m.get_body().get_content())
        if m["To"] == to and hit:
            found = hit.group(1)
    assert found, f"no {part} email to {to}"
    return found


def _snap(page, name, width=None):
    if SCREENS:
        SCREENS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SCREENS / f"{name}{'_' + str(width) if width else ''}.png"), full_page=True)


def _check_widths(page, url, name):
    bad = {}
    for w in WIDTHS:
        page.set_viewport_size({"width": w, "height": 900})
        page.goto(url)
        if problems := _layout_problems(page):
            bad[w] = problems
        _snap(page, name, w if w in (1440, 390) else None)
    page.set_viewport_size({"width": 1440, "height": 900})
    assert not bad, (url, bad)


def _sign_in(page, base, email, pw):
    page.goto(base + "/login")
    page.fill("#email", email)
    page.fill("#password", pw)
    page.click('form[action="/login"] button[type=submit]')
    page.wait_for_load_state()


def test_the_client_journey_in_a_real_browser(new_page, open_site, tmp_path):
    from intake import portal_db, store
    base, conn = open_site["base"], open_site["conn"]
    email = "journey.browser@example.test"
    p = new_page()

    # Create account: errors are announced, answers are kept, and focus can reach everything.
    p.goto(base + "/")
    assert p.locator("a", has_text="Book a consultation").first.is_visible()
    p.locator("a", has_text="Create an account").first.click()
    assert p.url.endswith("/register")
    _check_widths(p, base + "/register", "1_create_account")
    p.fill("#name", "SYNTHETIC Journey Owner")
    p.fill("#email", email)
    p.fill("#password", ACCOUNT_PW)
    p.fill("#confirm", ACCOUNT_PW + " different")
    p.check('input[name="ack_scope"]')
    p.check('input[name="ack_privacy"]')
    p.click('form button[type=submit]:has-text("Create account")')
    assert "don't match" in p.locator('[role=alert]').inner_text()
    assert p.input_value("#email") == email
    p.fill("#password", ACCOUNT_PW)
    p.fill("#confirm", ACCOUNT_PW)
    p.check('input[name="ack_scope"]')
    p.check('input[name="ack_privacy"]')
    p.click('form button[type=submit]:has-text("Create account")')
    p.wait_for_url("**/register/sent")
    assert "If this email can be used" in p.inner_text("main")
    _snap(p, "2_check_your_email")

    # Sign in before confirming: only the status page, with a clear next step.
    _sign_in(p, base, email, ACCOUNT_PW)
    assert p.url.endswith("/account/status") and "confirm your email" in p.inner_text("main").lower()
    _check_widths(p, base + "/account/status", "3_pending_unconfirmed")
    assert p.goto(base + "/demo").status == 403
    assert "Not available" in p.inner_text("main")

    # Confirm.
    p.goto(base + _mail_link(open_site, email, "verify"))
    p.click('button:has-text("Confirm my email")')
    p.wait_for_url("**/login")
    assert "confirmed" in p.inner_text("main")
    _sign_in(p, base, email, ACCOUNT_PW)
    assert "looking at your request" in p.inner_text("main")
    _check_widths(p, base + "/account/status", "4_pending_waiting_for_approval")
    p.goto(base + "/portal")
    assert p.url.endswith("/account/status")

    # A used link says so usefully.
    used = new_page()
    used.goto(base + _mail_link(open_site, email, "verify"))
    assert "already been used" in used.inner_text("main") and used.locator('a:has-text("sign in")').count()

    # Staff approve from the hub.
    staff = new_page()
    _sign_in(staff, base, "staff.b@example.test", ACCOUNT_PW)
    _check_widths(staff, base + "/ops", "5_staff_hub")
    row = staff.locator("tr", has_text=email)
    row.locator("select").select_option(store.client(conn, open_site["room"])["uid"])
    row.locator('button:has-text("Approve")').click()
    staff.wait_for_load_state()
    assert "now has access" in staff.inner_text("main")
    assert portal_db.user_by_email(conn, email)["client_id"] == open_site["room"]

    # The owner's session was ended by the change of access. Signing in lands on onboarding.
    _sign_in(p, base, email, ACCOUNT_PW)
    assert p.url.endswith("/portal") and "Getting started" in p.inner_text("main")
    _check_widths(p, base + "/portal", "6_owner_home_onboarding")

    # Upload with progress: a refused file, then a good one; messages survive the script's redirect.
    good, bad = tmp_path / "SYNTHETIC long profit and loss statement for fiscal year 2025 final copy.csv", tmp_path / "renamed.pdf"
    good.write_text("Month,Revenue\nJan,100\n")
    bad.write_bytes(b"MZ this is not a pdf")
    p.goto(base + "/portal/upload")
    assert "25 MB" in p.inner_text("main")
    p.set_input_files("#files", str(bad))
    p.locator("#go").click()
    p.wait_for_url("**/portal/documents")
    assert "renamed.pdf" in p.inner_text("main")
    p.goto(base + "/portal/upload")
    p.set_input_files("#files", str(good))
    p.locator("#rows .item").first.wait_for()
    p.locator("#go").click()
    p.wait_for_url("**/portal/documents")
    main = p.inner_text("main")
    assert "Thank you" in main and "Uploaded and read" in main
    _check_widths(p, base + "/portal/documents", "7_documents")

    # Replace with a reason.
    fid = portal_db.files(conn, open_site["room"])[0]["id"]
    good2 = tmp_path / "second.csv"
    good2.write_text("Month,Revenue\nJan,100\nFeb,200\n")
    p.goto(f"{base}/portal/upload?replace={fid}")
    p.fill("#replace_reason", "SYNTHETIC first copy was missing a month")
    p.set_input_files("#files", str(good2))
    p.locator("#go").click()
    p.wait_for_url("**/portal/documents")
    replacement = p.locator(".file-register tr", has_text="second.csv")
    assert "missing a month" in replacement.inner_text()
    assert replacement.locator('[data-label="Version"]').inner_text() == "2"

    # A released report arrives under Reports.
    room_uid = store.client(conn, open_site["room"])["uid"]
    staff.goto(f"{base}/demo/c/{room_uid}/releases")
    staff.once("dialog", lambda d: d.accept())
    with staff.expect_navigation():
        staff.locator('form[action$="/releases"] button').first.click()
    _check_widths(p, base + "/portal/reports", "8_reports")
    assert portal_db.releases(conn, open_site["room"], active_only=True)
    with p.expect_download() as dl:
        p.locator("a.btn", has_text="Download").first.click()
    assert dl.value.suggested_filename.endswith(".docx")

    # Account settings and forgotten password: another browser's session ends, and the reset doesn't sign in.
    _check_widths(p, base + "/account", "9_account_settings")
    anon = new_page()
    anon.goto(base + "/login")
    anon.locator("a", has_text="Forgot your password?").click()
    anon.fill("#email", email)
    anon.click('button:has-text("Send link")')
    assert "If that email has a Tieout account" in anon.inner_text("main")
    anon.goto(base + _mail_link(open_site, email, "reset"))
    _snap(anon, "10_reset_password")
    anon.fill("#password", ACCOUNT_PW + " two")
    anon.fill("#confirm", ACCOUNT_PW + " two")
    anon.click('button:has-text("Change password")')
    anon.wait_for_url("**/login")
    assert "every device" in anon.inner_text("main")
    p.goto(base + "/portal")
    assert "/login" in p.url
    _sign_in(p, base, email, ACCOUNT_PW + " two")
    assert p.url.endswith("/portal")

    # MFA setup screen shows a scannable code and works on a phone.
    p.goto(base + "/account/mfa")
    p.click('button:has-text("Set up an authenticator app")')
    p.wait_for_url("**/account/mfa")
    assert p.locator(".qr svg").count() == 1
    _check_widths(p, base + "/account/mfa", "11_mfa_setup")

    # Disable: the owner's next click lands on sign-in.
    staff.goto(base + "/ops")
    with staff.expect_navigation():
        staff.locator("tr", has_text=email).locator('button:has-text("Disable")').click()
    p.goto(base + "/portal")
    assert "/login" in p.url


def test_account_forms_work_from_the_keyboard_and_announce_errors(new_page, open_site):
    p = new_page()
    p.goto(open_site["base"] + "/register")
    p.focus("#name")
    seen = []
    for _ in range(8):
        p.keyboard.press("Tab")
        seen.append(p.evaluate("document.activeElement.id || document.activeElement.name || document.activeElement.tagName"))
        assert p.evaluate(FOCUS), seen[-1]
    for field in ("email", "password", "confirm"):
        assert field in seen
    assert "website" not in seen                                   # the hidden field stays out of the tab order
    p.goto(open_site["base"] + "/login")
    p.fill("#email", "nobody@example.test")
    p.fill("#password", "wrong wrong wrong wrong")
    p.click('form[action="/login"] button[type=submit]')
    assert "match" in p.locator('[role=alert]').inner_text()


def test_keyboard_focus_is_visible(new_page, site):
    v = new_page()
    staff = _staff(new_page, site)
    room = _room(staff, site)
    owner = _owner(new_page, site)
    bad = []
    for page, path in ((v, "/"), (staff, room), (staff, room + "/addbacks"), (owner, "/portal")):
        page.goto(site["base"] + path)
        for _ in range(12):
            page.keyboard.press("Tab")
            if not page.evaluate(FOCUS):
                bad.append(f"{path}: {page.evaluate('document.activeElement.outerHTML.slice(0, 80)')}")
    assert not bad, bad


def test_200_percent_zoom_emulated(new_page, site):
    """EMULATION, not the browser's zoom control: headless Chromium has none. At 200%, a 1440px window lays
    out as 720 CSS pixels at twice the device pixels, which is what this sets up."""
    v = new_page(viewport={"width": 720, "height": 450}, device_scale_factor=2)
    staff = _staff(new_page, site, viewport={"width": 720, "height": 450}, device_scale_factor=2)
    room = _room(staff, site)
    owner = _owner(new_page, site, viewport={"width": 720, "height": 450}, device_scale_factor=2)
    bad = {}
    for page, paths in ((v, ("/", "/sample-report")), (staff, (room, room + "/addbacks", room + "/numbers")), (owner, ("/portal", "/portal/documents"))):
        for path in paths:
            page.goto(site["base"] + path)
            if problems := _layout_problems(page):
                bad[path.replace(room, "ROOM")] = problems
    assert not bad, bad


# ---------------------------------------------------------------- inquiries

def test_inquiry_queue_works_on_a_phone_and_from_the_keyboard(new_page, site):
    v = new_page()
    v.goto(site["base"] + "/")
    v.fill("#name", "SYNTHETIC Queue Prospect")
    v.fill("#email", "queue@example.com")
    v.select_option("#role", index=1)
    v.select_option("#revenue_band", index=1)
    v.click('form[action="/request"] button[type=submit]')
    v.wait_for_url("**/thanks")
    p = _staff(new_page, site)
    p.set_viewport_size({"width": 390, "height": 844})
    p.goto(site["base"] + "/pipeline")
    assert not _layout_problems(p), _layout_problems(p)
    link = p.locator("a", has_text="SYNTHETIC Queue Prospect").first
    link.focus()
    assert p.evaluate(FOCUS)
    p.keyboard.press("Enter")
    p.wait_for_url("**/pipeline/*")
    assert not _layout_problems(p), _layout_problems(p)
    assert "Not sent" in p.inner_text("main") and "Not yet" in p.inner_text("main")
    p.select_option("#stage", "qualified")
    p.click('form[action$="' + p.url.rsplit("/", 1)[1] + '"] button')
    p.wait_for_load_state()
    assert "Saved." in p.inner_text("main") and p.locator("#room_name").is_visible()
