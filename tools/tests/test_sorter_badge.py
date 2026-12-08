"""The Files register shows which tier sorted each document (client.html).

A staff member scanning a room should see, per document and at a glance for the
room, whether the rules, the open-weight model, or Claude placed each file. This
renders the real register over HTTP (signed-in staff) against the SYNTHETIC demo
room, with one routine-sorted and one Claude-sorted document inserted.

Run: python -m pytest tools/tests/test_sorter_badge.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import demo, store  # noqa: E402
from test_listings import World  # noqa: E402
from test_marketplace_assurance import _login  # noqa: E402


def _add(conn, room, name, sorted_by, doc_type="pnl"):
    return store.add_document(
        conn, client_id=room, original_name=name, sha256=f"{name}-sha", bytes=100,
        doc_type=doc_type, confidence="medium", reason=f"{sorted_by}: looks like a {doc_type}",
        sorted_by=sorted_by, years=[2024], months=[], lease_end=None,
        needs_human=0, human_reason=None, redacted_text="SYNTHETIC profit and loss 2024",
        redactions={}, duplicate_of=None, uploaded_by="test-runner")


def test_register_shows_sorter_badges_and_room_mix(tmp_path):
    w = World(tmp_path)
    _add(w.conn, w.room, "SYNTHETIC_routine_pnl.csv", "routine")
    _add(w.conn, w.room, "SYNTHETIC_claude_pnl.csv", "claude")
    room_path = f"/demo/c/{store.client(w.conn, w.room)['uid']}"
    staff = _login(w, demo.DEMO_STAFF[0])
    html = staff.get(room_path).get_data(as_text=True)
    w.conn.close()

    # Per-row badges on the two AI-sorted documents.
    assert "Classified by the open-weight model" in html
    assert ">Open-weight<" in html
    assert "Escalated to Claude" in html

    # Room-level mix line counts rules (the seeded docs) plus our two.
    assert "Sorted by" in html and "open-weight model" in html
