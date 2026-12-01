"""SYNTHETIC VDR navigation: context survives filtering, preview, and returning to the index.

The HTTP checks use real CSRF sessions. Browser checks exercise working controls and
no-JavaScript forms rather than asserting a particular visual composition.
"""
from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
import sys
import threading
from urllib.parse import parse_qs, urlsplit

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import analysis, demo, listings_demo, pipeline, store  # noqa: E402
from test_browser import browser, new_page, _layout_problems, _sign_in  # noqa: E402, F401
from test_listings import PW, World  # noqa: E402
from test_marketplace_assurance import _login  # noqa: E402


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.items = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.items.append(dict(attrs))


@pytest.fixture
def vdr_world(tmp_path):
    w = World(tmp_path)
    w.app.config["CSRF_ENABLED"] = True
    w.room_path = f"/demo/c/{store.client(w.conn, w.room)['uid']}"
    docs = analysis.run(w.conn, w.room, w.asof)["docs"]
    w.filter_doc = next(d for d in docs if d["doc_type"] == "pnl" and not d["needs_human"] and not d["duplicate_of"])
    w.filters = {"folder": "2.1", "q": w.filter_doc["original_name"], "status": "filed"}
    yield w
    w.conn.close()


@pytest.fixture
def vdr_site(vdr_world):
    from werkzeug.serving import make_server
    server = make_server("127.0.0.1", 0, vdr_world.app, threaded=True)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    yield {"base": f"http://127.0.0.1:{server.server_port}", "w": vdr_world}
    server.shutdown()
    worker.join(timeout=5)


def _doc_links(html):
    return [a for a in Links(html).items if "docname" in a.get("class", "").split()]


def _back(html, attribute):
    return next(a["href"] for a in Links(html).items if attribute in a)


def test_document_index_links_carry_the_allowlisted_filter_context(vdr_world):
    w = vdr_world
    staff = _login(w, demo.DEMO_STAFF[0])
    response = staff.get(w.room_path, query_string={**w.filters, "next": "https://outside.example/", "junk": "discard"})
    assert response.status_code == 200
    links = _doc_links(response.get_data(as_text=True))
    assert links
    for link in links:
        target = urlsplit(link["href"])
        assert not target.scheme and not target.netloc
        assert target.path.startswith(w.room_path + "/doc/")
        assert parse_qs(target.query) == {"index": ["2.1"], "q": [w.filters["q"]], "status": ["filed"]}


@pytest.mark.parametrize("index", ["2.1", "all"])
def test_preview_back_and_adjacent_links_retain_only_the_same_rooms_context(vdr_world, index):
    w = vdr_world
    staff = _login(w, demo.DEMO_STAFF[0])
    context = {"index": index, "q": w.filters["q"], "status": "filed"}
    response = staff.get(w.room_path + f"/doc/{w.filter_doc['id']}", query_string={
        **context, "return_to": "https://outside.example/", "next": "//outside.example/", "client_id": "99999"})
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    back = urlsplit(_back(html, "data-back-to-index"))
    assert not back.scheme and not back.netloc and back.path == w.room_path
    expected = {"q": [w.filters["q"]], "status": ["filed"]}
    if index != "all":
        expected["folder"] = [index]
    assert parse_qs(back.query) == expected
    adjacent = [a for a in Links(html).items if a.get("data-nav") in ("prev", "next")]
    assert adjacent, "The synthetic P&L folder must exercise adjacent-document navigation"
    for a in adjacent:
        target = urlsplit(a["href"])
        assert not target.scheme and not target.netloc and target.path.startswith(w.room_path + "/doc/")
        assert parse_qs(target.query) == {k: [v] for k, v in context.items()}


def test_a_long_filename_filter_survives_preview_and_return_without_truncation(vdr_world):
    w = vdr_world
    name = "SYNTHETIC_" + "financial_statement_" * 7 + ".csv"
    assert len(name) > 100
    w.conn.execute("UPDATE documents SET original_name=? WHERE id=?", (name, w.filter_doc["id"]))
    w.conn.commit()
    staff = _login(w, demo.DEMO_STAFF[0])
    html = staff.get(w.room_path, query_string={"folder": "2.1", "q": name, "status": "filed"}).get_data(as_text=True)
    target = next(a["href"] for a in _doc_links(html) if urlsplit(a["href"]).path.endswith(f"/doc/{w.filter_doc['id']}"))
    preview = staff.get(target)
    assert preview.status_code == 200
    back = _back(preview.get_data(as_text=True), "data-back-to-index")
    assert parse_qs(urlsplit(back).query)["q"] == [name]
    assert staff.get(back).status_code == 200


def test_empty_and_single_document_rooms_render_their_actual_contents(vdr_world):
    w = vdr_world
    cid, _ = w.other_room("SYNTHETIC Initially Empty Company")
    path = f"/demo/c/{store.client(w.conn, cid)['uid']}"
    staff = _login(w, demo.DEMO_STAFF[0])
    empty = staff.get(path)
    assert empty.status_code == 200
    html = empty.get_data(as_text=True)
    assert "This room has no documents yet." in html and not _doc_links(html)
    pipeline.process(w.conn, cid, "SYNTHETIC_single_profit_loss_2025.csv",
                     b"SYNTHETIC PRACTICE DATA\nMonth,Revenue\nJan,123\n", "SYNTHETIC setup", use_ai=False)
    single = staff.get(path)
    assert single.status_code == 200
    html = single.get_data(as_text=True)
    assert "This room has no documents yet." not in html
    assert len(_doc_links(html)) == 1 and "SYNTHETIC_single_profit_loss_2025.csv" in html
    assert "1 document in this room" in html


def test_marketplace_back_links_preserve_supported_search_and_ignore_unrelated_parameters(vdr_world):
    w = vdr_world
    assert listings_demo.seed(w.conn) == 4
    query = {"q": "landscaping", "industry": "Landscaping", "region": "Virginia", "sort": "newest",
             "revenue_min": "1", "sde_max": "1000000"}
    public = w.app.test_client()
    response = public.get("/marketplace", query_string={**query, "next": "https://outside.example/", "client_id": "99999"})
    assert response.status_code == 200
    result = next(a["href"] for a in Links(response.get_data(as_text=True)).items
                  if urlsplit(a.get("href", "")).path.startswith("/marketplace/"))
    detail_target = urlsplit(result)
    assert not detail_target.scheme and not detail_target.netloc
    assert parse_qs(detail_target.query) == {k: [v] for k, v in query.items()}
    detail = public.get(result)
    assert detail.status_code == 200
    back = urlsplit(_back(detail.get_data(as_text=True), "data-back-results"))
    assert not back.scheme and not back.netloc and back.path == "/marketplace"
    assert parse_qs(back.query) == {k: [v] for k, v in query.items()}


def test_marketplace_distinguishes_no_public_listings_from_a_search_with_no_matches(vdr_world):
    w = vdr_world
    public = w.app.test_client()
    for query in ({}, {"q": "SYNTHETIC missing business"}):
        response = public.get("/marketplace", query_string=query)
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert "No published listings yet." in html
        assert "No listings match your filters." not in html
        assert not [a for a in Links(html).items if urlsplit(a.get("href", "")).path.startswith("/marketplace/")]
    listings_demo.seed(w.conn)
    response = public.get("/marketplace", query_string={"q": "SYNTHETIC missing business"})
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "No listings match your filters." in html and "No published listings yet." not in html
    assert any(a.get("href") == "/marketplace" for a in Links(html).items)


def test_a_single_approved_synthetic_listing_renders_one_public_result(vdr_world):
    w = vdr_world
    listing = w.publish(w.make())
    response = w.app.test_client().get("/marketplace")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    detail_paths = {urlsplit(a["href"]).path for a in Links(html).items
                    if urlsplit(a.get("href", "")).path.startswith("/marketplace/")}
    assert detail_paths == {f"/marketplace/{listing['public_id']}"}
    assert "1 listing" in html and "No published listings yet." not in html
    assert "SYNTHETIC practice listings." in html


@pytest.mark.parametrize("width", [1440, 390])
def test_live_filter_keyboard_preview_and_return_restore_the_working_index(new_page, vdr_site, width):
    base, w = vdr_site["base"], vdr_site["w"]
    p = new_page(viewport={"width": width, "height": 1000})
    _sign_in(p, base, demo.DEMO_STAFF[0], PW)
    p.goto(base + w.room_path + "?folder=2.1")
    p.fill("#dq", w.filters["q"])
    p.locator('#register-tools button[data-status="filed"]').click()
    assert parse_qs(urlsplit(p.url).query) == {k: [v] for k, v in w.filters.items()}
    visible = p.locator("tr.doc:not([hidden]) a.docname")
    assert visible.count() == 1
    name = visible.first.inner_text()
    visible.first.focus()
    with p.expect_navigation():
        p.keyboard.press("Enter")
    assert parse_qs(urlsplit(p.url).query) == {"index": ["2.1"], "q": [w.filters["q"]], "status": ["filed"]}
    assert name in p.inner_text("main")
    assert p.locator("#page .wm").count() == 1
    text = p.locator("#page pre")
    before = text.evaluate("e => parseFloat(getComputedStyle(e).fontSize)")
    larger = p.get_by_role("button", name="Larger text", exact=True)
    larger.focus()
    p.keyboard.press("Enter")
    assert text.evaluate("e => parseFloat(getComputedStyle(e).fontSize)") > before
    assert larger.evaluate("e => e === document.activeElement")
    assert not _layout_problems(p)
    if width == 390:
        p.locator("#nav-open").click()
        assert p.locator("#nav-open").get_attribute("aria-expanded") == "true"
        p.keyboard.press("Escape")
        assert p.locator("#nav-open").get_attribute("aria-expanded") == "false"
        assert p.evaluate("document.activeElement.id") == "nav-open"
    p.locator("[data-back-to-index]").click()
    p.wait_for_load_state()
    assert parse_qs(urlsplit(p.url).query) == {k: [v] for k, v in w.filters.items()}
    assert p.input_value("#dq") == w.filters["q"]
    assert p.locator('#register-tools button[data-status="filed"]').get_attribute("aria-pressed") == "true"
    assert p.locator("tr.doc:not([hidden]) a.docname").count() == 1


def test_document_filter_form_works_without_javascript(new_page, vdr_site):
    base, w = vdr_site["base"], vdr_site["w"]
    p = new_page(java_script_enabled=False)
    _sign_in(p, base, demo.DEMO_STAFF[0], PW)
    p.goto(base + w.room_path + "?folder=2.1")
    p.fill("#dq", w.filters["q"])
    p.locator('#register-tools button[data-status="filed"]').click()
    p.wait_for_load_state()
    assert parse_qs(urlsplit(p.url).query) == {k: [v] for k, v in w.filters.items()}
    assert p.locator("tr.doc:not([hidden]) a.docname").count() == 1
    p.locator("tr.doc:not([hidden]) a.docname").first.click()
    p.wait_for_load_state()
    p.locator("[data-back-to-index]").click()
    p.wait_for_load_state()
    assert parse_qs(urlsplit(p.url).query) == {k: [v] for k, v in w.filters.items()}


def test_marketplace_financial_filters_are_discoverable_from_the_keyboard_and_stay_open_when_applied(new_page, vdr_site):
    base, w = vdr_site["base"], vdr_site["w"]
    listings_demo.seed(w.conn)
    p = new_page(viewport={"width": 390, "height": 1000})
    p.goto(base + "/marketplace")
    advanced = p.locator("details.mkt-financial-filters")
    assert advanced.count() == 1 and advanced.get_attribute("open") is None
    summary = advanced.locator("summary")
    summary.focus()
    p.keyboard.press("Enter")
    assert advanced.get_attribute("open") is not None
    p.fill("#revenue_min", "1000000")
    p.get_by_role("button", name="Apply financial filters", exact=True).click()
    p.wait_for_load_state()
    assert parse_qs(urlsplit(p.url).query)["revenue_min"] == ["1000000"]
    assert p.locator("details.mkt-financial-filters").get_attribute("open") is not None
    assert p.input_value("#revenue_min") == "1000000"
    assert not _layout_problems(p)


def test_an_owner_long_filename_upload_keeps_the_confirmation_inside_the_phone_page(new_page, vdr_site):
    base = vdr_site["base"]
    p = new_page(viewport={"width": 390, "height": 1000})
    _sign_in(p, base, demo.DEMO_OWNER[0], PW)
    p.goto(base + "/portal/upload")
    # Stay within the existing 180-character upload-name limit so this is an accepted upload,
    # not a refused name whose extension was truncated before validation.
    name = "SYNTHETIC_" + "long_document_name_" * 8 + ".csv"
    assert 100 < len(name) <= 180
    p.set_input_files("#files", {"name": name, "mimeType": "text/csv", "buffer": b"Month,Revenue\nJan,123\n"})
    p.locator("#go").click()
    p.wait_for_url("**/portal/documents")
    confirmation = p.locator(".flash", has_text=name)
    assert confirmation.count() == 1 and confirmation.is_visible()
    assert "We received 1 file" in confirmation.inner_text()
    assert p.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth") == 0
    assert not _layout_problems(p)
