"""Browser regression tests: things only a real layout engine can show. SYNTHETIC demo room, local server.

Skipped unless Playwright and a local Chrome are available (they are not project dependencies, and
CI doesn't install them):  pip install playwright, then  python -m pytest tools/tests/test_browser.py -q
"""
from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

STAFF_PAGES = ("/overview", "", "/numbers", "/addbacks", "/issues", "/requests", "/time", "/activity", "/client",
               "/checklist", "/releases", "/about")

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


def _browser():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise unittest.SkipTest("Playwright is not installed")
    pw = sync_playwright().start()
    try:
        return pw, pw.chromium.launch(channel="chrome", headless=True)
    except Exception as exc:
        pw.stop()
        raise unittest.SkipTest(f"No local Chrome for Playwright: {exc}")


def _serve():
    from werkzeug.serving import make_server
    from intake import config
    from intake.web import create_app
    d = Path(tempfile.mkdtemp(prefix="intake_browser_"))
    cfg = config.load()
    cfg = config.Settings(**{**cfg.__dict__, "secret_key": "test-only", "demo_mode": True, "demo_allow_uploads": False,
                             "data_dir": d, "port": 0, "admin_password": None, "database_url": None, "secure_cookies": False})
    server = make_server("127.0.0.1", 0, create_app(d / "intake.db", settings=cfg), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}", cfg


def test_b1_staff_actions_stay_reachable_on_narrow_screens():
    # Found Nov 4: Purge, the request and checklist status controls and activity links were cut off at
    # 390 and 768px inside panels with overflow:hidden, with no way to scroll to them.
    pw, browser = _browser()
    server, base, cfg = _serve()
    try:
        page = browser.new_context().new_page()
        page.goto(base + "/login")
        page.fill("#email", "demo-staff@tieout.example")
        page.fill("#password", cfg.demo_staff_password)
        page.click('form[action="/login"] button[type=submit]')
        page.wait_for_load_state()
        page.goto(base + "/demo")
        room = page.eval_on_selector('a[href*="/demo/c/"]', "a => a.getAttribute('href')").split("/overview")[0]
        bad = {}
        for width in (390, 768):
            page.set_viewport_size({"width": width, "height": 900})
            for path in ("/demo", *(room + p for p in STAFF_PAGES)):
                page.goto(base + path)
                found = page.evaluate(UNREACHABLE)
                if found:
                    bad[f"{width} {path.replace(room, '')}"] = found[:3]
        assert not bad, f"controls nobody can reach: {bad}"
    finally:
        browser.close()
        pw.stop()
        server.shutdown()
