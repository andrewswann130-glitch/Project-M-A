"""Synthetic browser regressions for owner uploads, draft saving and printed pages."""
from __future__ import annotations

from pathlib import Path

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader
import pytest

from test_browser import _owner, browser, new_page, site  # noqa: F401


PENDING_SAVES = """(() => {
  const original = window.fetch;
  window.pendingSaves = [];
  window.fetch = (url, options) => {
    if (options && options.body instanceof FormData && options.body.get('action') === 'autosave') {
      return new Promise(resolve => window.pendingSaves.push({data: Object.fromEntries(options.body), resolve}));
    }
    return original(url, options);
  };
})();"""

HOLD_SAVED_RESPONSES = """(() => {
  const original = window.fetch;
  window.savedResponses = [];
  window.fetch = (url, options) => {
    if (options && options.body instanceof FormData && options.body.get('action') === 'autosave') {
      const call = {data: Object.fromEntries(options.body), release: null};
      savedResponses.push(call);
      return original(url, options).then(response => new Promise(resolve => { call.release = () => resolve(response); }));
    }
    return original(url, options);
  };
})();"""


def _resolve(page, index=0, ok=True):
    page.evaluate("""([index, ok]) => window.pendingSaves[index].resolve(new Response(
      JSON.stringify({saved: ok}), {status: ok ? 200 : 500, headers: {'Content-Type': 'application/json'}}))""", [index, ok])


def _sheet(new_page, site):
    p = _owner(new_page, site)
    p.add_init_script(PENDING_SAVES)
    p.goto(site["base"] + "/portal/templates/customer_revenue")
    return p


def _leave_is_blocked(page):
    return page.evaluate("""() => { const e = new Event('beforeunload', {cancelable: true});
      window.dispatchEvent(e); return e.defaultPrevented; }""")


def test_upload_can_be_submitted_without_javascript(new_page, site):
    p = _owner(new_page, site, java_script_enabled=False)
    p.goto(site["base"] + "/portal/upload")
    p.set_input_files("#files", {"name": "SYNTHETIC_without_javascript.csv", "mimeType": "text/csv",
                                  "buffer": b"SYNTHETIC no-JavaScript upload\nCustomer,Total\nExample,100\n"})
    assert p.locator("#go").is_enabled()
    p.click("#go")
    p.wait_for_url("**/portal/documents")
    assert "SYNTHETIC_without_javascript.csv" in p.inner_text("main")


def test_upload_fields_have_distinct_labels_and_ignore_old_filename_guesses(new_page, site):
    p = _owner(new_page, site)
    p.goto(site["base"] + "/portal/upload")
    p.evaluate("""() => { window.guesses = []; window.fetch = () => new Promise(resolve => guesses.push(resolve)); }""")
    p.set_input_files("#files", {"name": "SYNTHETIC_old_2024.csv", "mimeType": "text/csv", "buffer": b"old"})
    p.set_input_files("#files", [
        {"name": "SYNTHETIC_new_2025.csv", "mimeType": "text/csv", "buffer": b"new"},
        {"name": "SYNTHETIC_second_2025.csv", "mimeType": "text/csv", "buffer": b"second"},
    ])
    guessed_item = p.locator("#rowlist select.item").first.locator("option").nth(1).get_attribute("value")
    p.locator("#rowlist input.year").nth(1).fill("2022")
    p.evaluate("""item => guesses[1](new Response(JSON.stringify([
      {year:2025, item_id:item}, {year:2025, item_id:item}]), {status:200}))""", guessed_item)
    p.wait_for_function("document.querySelectorAll('#rowlist .fname').length === 2")
    p.evaluate("guesses[0](new Response(JSON.stringify([{year:2024}]), {status:200}))")
    p.wait_for_timeout(50)
    assert p.locator("#rowlist .fname").all_text_contents() == ["SYNTHETIC_new_2025.csv", "SYNTHETIC_second_2025.csv"]
    assert p.locator("#rowlist input.year").evaluate_all("els => els.map(e => e.value)") == ["2025", "2022"]
    assert p.locator("#rowlist select.item").first.input_value() == guessed_item
    assert p.locator("#rowlist input, #rowlist select").evaluate_all("""els => els.every(e =>
      e.id && [...e.labels].some(label => label.htmlFor === e.id))""")
    assert p.locator("#rowlist input, #rowlist select").evaluate_all("els => new Set(els.map(e => e.id)).size") == 4


def test_autosave_keeps_newer_edits_dirty_and_serializes_requests(new_page, site):
    p = _sheet(new_page, site)
    field = p.locator('input[name="customers.0.customer"]')
    field.fill("SYNTHETIC first value")
    p.wait_for_function("pendingSaves.length === 1")
    field.fill("SYNTHETIC newer value")
    p.wait_for_timeout(1300)
    assert p.evaluate("pendingSaves.length") == 1
    _resolve(p)
    p.wait_for_function("pendingSaves.length === 2")
    assert p.evaluate("pendingSaves[1].data['customers.0.customer']") == "SYNTHETIC newer value"
    assert p.inner_text("#saved") != "Saved just now"
    assert _leave_is_blocked(p)
    _resolve(p, 1)
    p.wait_for_function("document.getElementById('saved').textContent === 'Saved just now'")
    assert not _leave_is_blocked(p)


def test_failed_autosave_keeps_navigation_warning(new_page, site):
    p = _sheet(new_page, site)
    p.locator('input[name="customers.0.customer"]').fill("SYNTHETIC unsaved")
    p.wait_for_function("pendingSaves.length === 1")
    _resolve(p, ok=False)
    p.wait_for_function("document.getElementById('saved').textContent.startsWith('Not saved.')")
    assert _leave_is_blocked(p)


def test_send_waits_for_inflight_save_and_posts_latest_rows_once(new_page, site):
    p = _sheet(new_page, site)
    p.evaluate("""() => { window.finalSubmissions = []; document.addEventListener('submit', e => {
      if (e.target.id === 'sheet' && !e.defaultPrevented) {
        finalSubmissions.push(Object.fromEntries(new FormData(e.target, e.submitter))); e.preventDefault();
      }
    }); }""")
    field = p.locator('input[name="customers.0.customer"]')
    field.fill("SYNTHETIC old snapshot")
    p.wait_for_function("pendingSaves.length === 1")
    field.fill("SYNTHETIC final submitted value")
    p.locator('button[value="send"]').click()
    assert p.evaluate("finalSubmissions.length") == 0
    _resolve(p)
    p.wait_for_function("finalSubmissions.length === 1")
    assert p.evaluate("finalSubmissions[0].action") == "send"
    assert p.evaluate("finalSubmissions[0]['customers.0.customer']") == "SYNTHETIC final submitted value"
    p.wait_for_timeout(1300)
    assert p.evaluate("pendingSaves.length") == 1
    assert not _leave_is_blocked(p)


@pytest.mark.parametrize("older_save_inflight", [False, True])
def test_rejected_excel_import_keeps_the_latest_table_draft(new_page, site, older_save_inflight):
    p = _owner(new_page, site)
    p.add_init_script(HOLD_SAVED_RESPONSES)
    p.goto(site["base"] + "/portal/templates/customer_revenue")
    field = p.locator('input[name="customers.0.customer"]')
    if older_save_inflight:
        field.fill("SYNTHETIC older saved revision")
        p.wait_for_function("savedResponses.length === 1 && savedResponses[0].release !== null")
    field.fill("SYNTHETIC latest draft before rejected Excel")
    p.set_input_files("#xl", {"name": "SYNTHETIC_invalid.xlsx", "mimeType": "application/octet-stream",
                              "buffer": b"SYNTHETIC deliberately invalid workbook"})
    p.locator('form[enctype="multipart/form-data"] button').click()
    if older_save_inflight:
        assert _leave_is_blocked(p)
        p.evaluate("savedResponses[0].release()")
    latest = 1 if older_save_inflight else 0
    p.wait_for_function(f"savedResponses.length === {latest + 1} && savedResponses[{latest}].release !== null")
    assert p.evaluate(f"savedResponses[{latest}].data['customers.0.customer']") == "SYNTHETIC latest draft before rejected Excel"
    with p.expect_navigation():
        p.evaluate(f"savedResponses[{latest}].release()")
    assert field.input_value() == "SYNTHETIC latest draft before rejected Excel"
    assert "SYNTHETIC_invalid.xlsx" in p.inner_text("main")


def test_failed_latest_save_stops_excel_import_and_keeps_edits_dirty(new_page, site):
    p = _sheet(new_page, site)
    p.evaluate("""() => { window.importPosts = 0; document.addEventListener('submit', e => {
      if (e.target.enctype === 'multipart/form-data' && !e.defaultPrevented) {
        importPosts += 1; e.preventDefault();
      }
    }); }""")
    field = p.locator('input[name="customers.0.customer"]')
    field.fill("SYNTHETIC latest unsaved draft")
    p.set_input_files("#xl", {"name": "SYNTHETIC_invalid.xlsx", "mimeType": "application/octet-stream", "buffer": b"invalid"})
    p.locator('form[enctype="multipart/form-data"] button').click()
    p.wait_for_function("pendingSaves.length === 1")
    _resolve(p, ok=False)
    p.wait_for_function("document.getElementById('saved').textContent.includes('has not been uploaded')")
    assert p.evaluate("importPosts") == 0 and _leave_is_blocked(p)
    field.fill("SYNTHETIC edit after failed import preparation")
    p.wait_for_function("pendingSaves.length === 2")
    _resolve(p, 1)


def test_invalidated_import_selection_resumes_saving_and_navigation_warning(new_page, site):
    p = _sheet(new_page, site)
    field = p.locator('input[name="customers.0.customer"]')
    field.fill("SYNTHETIC older snapshot")
    p.wait_for_function("pendingSaves.length === 1")
    field.fill("SYNTHETIC newer edit while saving")
    p.set_input_files("#xl", {"name": "SYNTHETIC_invalid.xlsx", "mimeType": "application/octet-stream", "buffer": b"invalid"})
    p.locator('form[enctype="multipart/form-data"] button').click()
    p.set_input_files("#xl", [])
    _resolve(p)
    p.wait_for_function("document.getElementById('saved').textContent === 'Not saved yet…'")
    assert _leave_is_blocked(p)
    field.fill("SYNTHETIC edit after choosing no file")
    p.wait_for_function("pendingSaves.length === 2")
    _resolve(p, 1)


def test_owner_home_mentions_unfinished_questionnaire_and_waiting_agreement():
    root = Path(__file__).resolve().parents[1] / "intake" / "templates"
    env = Environment(loader=ChoiceLoader([DictLoader({"portal/base.html": "{% block body %}{% endblock %}"}),
                                          FileSystemLoader(root)]), autoescape=True)
    template = env.get_template("portal/home.html")
    ctx = dict(me="SYNTHETIC Owner", viewing_as=False, questions_waiting=0, next_items=[], n_next=0,
               stage="Getting set up", activity=[], reports=[],
               progress=dict(done=0, total=0, sent=0, pct=0, sent_pct=0), contact=dict(name="Team", email="", phone=""),
               url_for=lambda endpoint, **kwargs: "/" + endpoint)
    owner_step = dict(key="questionnaire", label="Tell us about the business", done=False,
                      waiting_on="you", href="portal_about", now=True, detail="0 of 5 answered.")
    html = template.render(**ctx, agreement_needed=False, onboard=[owner_step])
    assert "You're all caught up" not in html
    assert "What we need from you next" in html
    assert 'href="/portal_about"' in html
    assert "Received means Tieout has the file." in html
    assert "Accepted means a person has checked it and marked it all set." in html
    waiting = dict(key="agreements", label="Confidentiality agreement", done=False,
                   waiting_on="Tieout", href=None, now=True, detail="Tieout will send it.")
    html = template.render(**ctx, agreement_needed=True, onboard=[waiting])
    assert "You're all caught up" not in html and "We're getting your workspace ready" in html
    html = template.render(**ctx, agreement_needed=False, onboard=[])
    assert "You're all caught up" in html


def test_public_print_headings_and_links_remain_visible(new_page, site):
    p = new_page()
    p.goto(site["base"] + "/")
    p.emulate_media(media="print")
    for selector in (".records h2", ".records h3", ".records p", ".records a", ".site-footer h2", ".site-footer a"):
        colors = p.locator(selector).evaluate_all("els => els.map(e => getComputedStyle(e).color)")
        assert colors and all(c == "rgb(0, 0, 0)" for c in colors), (selector, colors)
