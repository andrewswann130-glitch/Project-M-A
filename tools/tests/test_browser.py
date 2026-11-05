"""Browser checks: things only a real browser can show. SYNTHETIC demo room, temporary files, local server.

    pip install -r requirements-test.txt
    python -m playwright install chromium          # or: set TIEOUT_BROWSER_CHANNEL=chrome to use a local Chrome
    python -m pytest tools/tests/test_browser.py -q

Locally these skip when no browser is available. With TIEOUT_REQUIRE_BROWSER=1 (CI) a missing browser FAILS:
a broken setup must never look like a pass. On failure a screenshot and trace go to test-artifacts/.
"""
from __future__ import annotations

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
    server = make_server("127.0.0.1", 0, create_app(d / "intake.db", settings=cfg), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"base": f"http://127.0.0.1:{server.server_port}", "cfg": cfg}
    server.shutdown()


@pytest.fixture
def new_page(browser, request):
    """Pages for this test, with a trace; kept only if the test fails."""
    contexts = []

    def make(**kw):
        c = browser.new_context(**{"viewport": {"width": 1440, "height": 900}, **kw})
        # No outside network in these checks: a slow font host can't stall a run, and pages must hold up on fallback fonts.
        c.route(re.compile(r"^https://fonts\.(googleapis|gstatic)\.com/"), lambda r: r.abort())
        c.tracing.start(screenshots=True, snapshots=True)
        contexts.append(c)
        p = c.new_page()
        p.js_errors = []
        p.on("pageerror", lambda e: p.js_errors.append(str(e)[:200]))
        return p

    yield make
    failed = getattr(request.node, "call_failed", False)
    for n, c in enumerate(contexts):
        if failed:
            ARTIFACTS.mkdir(exist_ok=True)
            stem = ARTIFACTS / f"{request.node.name}_{n}"
            for page in c.pages:
                page.screenshot(path=str(stem) + ".png", full_page=True)
            c.tracing.stop(path=str(stem) + ".zip")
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
    assert "Get your business records ready for a buyer." in text and "(12,650)" in text and "$12,650" in text
    assert "sign-in required" in text and "3,500" not in text and "of the sale price" in text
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
    p.locator(".exhibit a", has_text="sample report").click()
    p.wait_for_url("**/sample-report")
    assert "fictitious" in p.inner_text("main") and p.locator(".synthetic-mark").count() >= 1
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


def test_staff_drawer_works_from_the_keyboard(new_page, site):
    p = _staff(new_page, site)
    room = _room(p, site)
    p.set_viewport_size({"width": 390, "height": 844})
    p.goto(site["base"] + room + "/overview")
    p.click("#nav-open")
    assert p.get_attribute("#nav", "role") == "dialog" and p.evaluate("document.activeElement.closest('#nav') !== null")
    assert p.locator("#nav .folders a").first.is_visible()
    p.keyboard.press("Escape")
    assert p.get_attribute("#nav-open", "aria-expanded") == "false" and p.evaluate("document.activeElement.id") == "nav-open"
    p.click("#search-toggle")
    assert p.locator("#gq").is_visible()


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
        p.wait_for_load_state()
        seen.append(p.inner_text("main"))
    assert "isn't a type we can take" in seen[0]
    assert "isn't a type" not in seen[1] and good.name in seen[1]
    assert "didn't add it again" in seen[2]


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
