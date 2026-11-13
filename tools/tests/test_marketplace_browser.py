"""SYNTHETIC marketplace through real browser forms, with CSRF enabled throughout.

Local Chromium/Chrome only; no external service, real seller, or paid agent is used.
The shared browser fixture fails rather than skips when CI requires the browser.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import demo, listings as L, listings_demo, store  # noqa: E402
from test_browser import browser, new_page, _layout_problems, _sign_in, _snap  # noqa: E402, F401
from test_listings import BODY, PW, World  # noqa: E402


@pytest.fixture
def marketplace_site(tmp_path):
    from werkzeug.serving import make_server
    w = World(tmp_path)
    w.app.config["CSRF_ENABLED"] = True
    assert listings_demo.seed(w.conn) == 4
    room, owner = w.other_room("SYNTHETIC Browser Approval Company", "marketplace.approval@example.test")
    server = make_server("127.0.0.1", 0, w.app, threaded=True)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    yield {"base": f"http://127.0.0.1:{server.server_port}", "w": w, "room": room, "owner": owner}
    server.shutdown()
    worker.join(timeout=5)
    w.conn.close()


def _check(page):
    problems = _layout_problems(page)
    assert not problems, (page.url, problems)


def test_public_marketplace_search_detail_empty_results_and_keyboard_at_phone_and_desktop(new_page, marketplace_site):
    base = marketplace_site["base"]
    for width in (390, 1440):
        p = new_page(viewport={"width": width, "height": 900})
        response = p.goto(base + "/marketplace")
        assert response.status == 200 and "no-store" in response.headers["cache-control"]
        assert "SYNTHETIC" in p.inner_text("main")
        _check(p)
        p.select_option("#industry", "Dental")
        p.locator('form[role="search"] button[type="submit"]').click()
        p.wait_for_load_state()
        assert "1 listing" in p.locator('[aria-live="polite"]').inner_text()
        assert "regional landscaping company" not in p.inner_text("main")
        _check(p)
        detail = p.get_by_role("link", name="Established single-location dental practice", exact=True)
        detail.focus()
        with p.expect_navigation():
            p.keyboard.press("Enter")
        assert p.get_by_role("heading", name="Established single-location dental practice", exact=True).is_visible()
        assert "SYNTHETIC" in p.inner_text("main")
        assert "Riverbend" not in p.inner_text("main") and "@example.test" not in p.inner_text("main")
        _check(p)
        _snap(p, "marketplace_public_detail", width)
        p.goto(base + "/marketplace?q=SYNTHETIC-nothing-matches")
        assert "No listings match" in p.inner_text("main")
        assert "0 listings" in p.locator('[aria-live="polite"]').inner_text()
        _check(p)
        p.goto(base + "/marketplace?industry=HVAC&revenue_min=1")
        assert "0 listings" in p.locator('[aria-live="polite"]').inner_text()  # hidden revenue is never a filter match


def test_staff_owner_approval_publication_and_withdrawal_work_in_the_browser(new_page, marketplace_site):
    site = marketplace_site
    base, w, room = site["base"], site["w"], site["room"]
    room_uid = store.client(w.conn, room)["uid"]
    staff = new_page(viewport={"width": 1440, "height": 1000})
    owner = new_page(viewport={"width": 390, "height": 900})
    visitor = new_page(viewport={"width": 390, "height": 900})
    _sign_in(staff, base, demo.DEMO_STAFF[0], PW)
    staff.goto(base + "/staff/marketplace")
    cert = staff.locator(f'form[action="/staff/marketplace/certify/{room_uid}"]')
    cert.locator('input[name="confirm"]').check()
    cert.get_by_role("button", name="Certify as SYNTHETIC", exact=True).click()
    staff.wait_for_load_state()
    assert L.active_certification(w.conn, room)
    staff.goto(f"{base}/staff/marketplace/new/{room_uid}")
    _check(staff)
    staff.fill("#headline", "Established specialist maintenance business")
    staff.fill("#summary", BODY)
    staff.fill("#industry", "Maintenance")
    staff.fill("#region", "Virginia")
    staff.fill("#established", "2004")
    staff.select_option("#revenue_mode", "range")
    staff.select_option("#revenue_source", "entry")
    staff.fill("#revenue_entry", "1700000")
    staff.fill("#revenue_year", "2025")
    staff.select_option("#revenue_band", "250000")
    staff.select_option("#sde_mode", "hidden")
    staff.get_by_role("button", name="Save draft", exact=True).click()
    staff.wait_for_load_state()
    listing = L.listing_for_client(w.conn, room)
    assert listing and listing["status"] == "draft"
    public_url = f"{base}/marketplace/{listing['public_id']}"
    assert visitor.goto(public_url).status == 404
    staff.get_by_role("button", name="Send to the seller for approval", exact=True).click()
    staff.wait_for_load_state()
    _sign_in(owner, base, "marketplace.approval@example.test", PW)
    owner.goto(base + "/portal/marketplace")
    _check(owner)
    assert owner.get_by_role("heading", name="Established specialist maintenance business", exact=True).is_visible()
    shown = owner.locator('input[name="shown_hash"]').input_value()
    assert shown == L.revision(w.conn, listing["id"])["content_hash"]
    assert "1,700,000" not in owner.locator("article").inner_text()  # only the selected range is shown
    consent = owner.locator('form[action="/portal/marketplace/approve"]')
    consent.locator('input[name="consent"]').check()
    consent.get_by_role("button", name="Approve this listing", exact=True).click()
    owner.wait_for_load_state()
    assert L.listing_by_id(w.conn, listing["id"])["status"] == "awaiting_staff"
    assert visitor.goto(public_url).status == 404

    staff.reload()
    approve = staff.locator('form[action$="/approve"]')
    approve.locator('input[name="confirm"]').check()
    approve.get_by_role("button", name="Approve as staff", exact=True).click()
    staff.wait_for_load_state()
    assert L.listing_by_id(w.conn, listing["id"])["status"] == "approved"
    assert visitor.goto(public_url).status == 404
    publish = staff.locator('form[action$="/publish"]')
    publish.locator('input[name="confirm"]').check()
    publish.get_by_role("button", name="Publish", exact=True).click()
    staff.wait_for_load_state()
    assert L.listing_by_id(w.conn, listing["id"])["status"] == "published"
    response = visitor.goto(public_url)
    assert response.status == 200 and "no-store" in response.headers["cache-control"]
    assert "SYNTHETIC" in visitor.inner_text("main")
    assert "Browser Approval Company" not in visitor.inner_text("main")
    assert "1,700,000" not in visitor.inner_text("main")
    assert "marketplace.approval@example.test" not in visitor.inner_text("main")
    _check(visitor)
    _snap(visitor, "marketplace_approved_synthetic_listing", 390)

    owner.reload()
    withdraw = owner.locator('form[action="/portal/marketplace/withdraw"]')
    withdraw.locator('input[name="confirm"]').check()
    withdraw.get_by_role("button", name="Withdraw", exact=True).click()
    owner.wait_for_load_state()
    assert L.listing_by_id(w.conn, listing["id"])["status"] == "withdrawn"
    assert visitor.goto(public_url).status == 404
    visitor.goto(base + "/marketplace?q=specialist")
    assert "0 listings" in visitor.locator('[aria-live="polite"]').inner_text()
    assert not owner.get_by_role("button", name="Approve this listing", exact=True).count()
