"""SYNTHETIC marketplace practice listings for several invented businesses. Nothing here describes a real company.

Each room is named SYNTHETIC, certified by the staff user passed in, approved by its own owner account (created with a
random password nobody knows, so the account cannot be signed in to) and by staff, then published. Figures typed in
below are invented; Hollins Creek's come from its own tie-out. Idempotent: a room that already has a listing is skipped."""
from __future__ import annotations

import secrets

from . import auth, demo, listings as L, portal_db, store

BLIND = {
    "Lawn": ("Established regional landscaping company",
             "A residential and HOA maintenance business with recurring seasonal contracts. The owner plans to retire."),
}
ROOMS = [
    ("SYNTHETIC Riverbend Dental Studio", "synthetic.riverbend@example.test", "Established single-location dental practice",
     "A general dental practice with a long-standing patient base and a stable hygiene schedule. The founder is retiring.",
     "Dental", "Ohio", "1998", {"revenue": ("range", 1_450_000, 250_000), "sde": ("exact", 410_000, None)}),
    ("SYNTHETIC Lakeshore HVAC Services", "synthetic.lakeshore@example.test", "Residential heating and cooling contractor",
     "A residential HVAC installer and service provider with maintenance agreements and a small crew.",
     "HVAC", "Michigan", "2009", {"revenue": ("hidden", None, None), "sde": ("range", 280_000, 100_000)}),
    ("SYNTHETIC Ninth Street Bakery", "synthetic.ninth@example.test", "Neighborhood bakery and wholesale supplier",
     "A bakery with retail counter sales and several wholesale accounts, run by its founder for many years.",
     "Food service", "Pennsylvania", "2011", {"revenue": ("exact", 640_000, None), "sde": ("hidden", None, None)}),
]


def _publish(conn, cid, staff, owner, fields, specs, asof):
    if not L.active_certification(conn, cid):
        L.certify_synthetic(conn, cid, staff)
    lst = L.create_listing(conn, cid, staff, fields, specs, asof)
    L.submit_for_seller(conn, lst["id"], staff)
    L.seller_approve(conn, cid, owner, L.revision(conn, lst["id"])["content_hash"])
    L.staff_approve(conn, lst["id"], staff)
    L.publish(conn, lst["id"], staff, asof)
    return lst


def seed(conn) -> int:
    """Create the practice listings. Needs the demo staff and owner users (demo.seed_portal). Returns how many were added."""
    asof = demo.as_of()
    staff = portal_db.user_by_email(conn, demo.DEMO_STAFF[0])["id"]
    added = 0
    hollins = next(c for c in store.clients(conn) if c["name"] == demo.ROOM_NAME)["id"]
    if not L.listing_for_client(conn, hollins):
        owner = portal_db.user_by_email(conn, demo.DEMO_OWNER[0])["id"]
        _publish(conn, hollins, staff, owner,
                 dict(headline=BLIND["Lawn"][0], summary=BLIND["Lawn"][1], industry="Landscaping", region="Virginia",
                      established="2004"),
                 {"revenue": {"mode": "range", "source": "derived", "band": 250_000},
                  "sde": {"mode": "exact", "source": "derived"}}, asof)
        added += 1
    for name, email, headline, summary, industry, region, year, figs in ROOMS:
        existing = next((c for c in store.clients(conn) if c["name"] == name), None)
        if existing and L.listing_for_client(conn, existing["id"]):
            continue
        cid = existing["id"] if existing else store.add_client(conn, name, "setup")
        owner = portal_db.user_by_email(conn, email)
        owner_id = owner["id"] if owner else portal_db.create_user(
            conn, email, "Synthetic Owner", "owner", auth.hash_password(secrets.token_urlsafe(24)), client_id=cid)
        specs = {}
        for metric, (mode, amount, band) in figs.items():
            specs[metric] = {"mode": mode, "source": "entry", "entry": amount, "year": "2025", "band": band}
        _publish(conn, cid, staff, owner_id,
                 dict(headline=headline, summary=summary, industry=industry, region=region, established=year), specs, asof)
        added += 1
    return added
