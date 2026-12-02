"""Owner-portal uploads run the hybrid sort (portal.py).

Owner submissions used to be rules-only (use_ai=False) on every room. They now run
the hybrid sort (open-weight model first, Claude on the hard cases), the same as
staff uploads. This drives a real owner upload through /portal/upload with the
routine model stubbed (no network) and checks the result is sorted by the model.

Run: python -m pytest tools/tests/test_owner_portal_ai.py -q
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools")]

from intake import ai_assist, auth, config, portal_db, store  # noqa: E402
from intake.classify import Classified  # noqa: E402
from intake.web import create_app  # noqa: E402

PW = "correct-horse-battery"
# Ambiguous content: the keyword rules can't place it, so the AI path runs.
AMBIGUOUS = b"SYNTHETIC miscellaneous records\nThe blue widget was delivered on time to the yard\nNote for a future buyer\n"


def _app(tmp_path):
    cfg = config.Settings(secret_key="t", demo_mode=True, demo_allow_uploads=False, data_dir=tmp_path,
                          port=0, admin_password=None, database_url=None, secure_cookies=False,
                          demo_staff_password=PW, demo_owner_password=PW)
    app = create_app(tmp_path / "intake.db", settings=cfg)
    app.config["CSRF_ENABLED"] = False
    return app


def test_owner_upload_runs_the_hybrid_sort(tmp_path, monkeypatch):
    app = _app(tmp_path)
    conn = store.connect(tmp_path / "intake.db")
    cid = store.add_client(conn, "SYNTHETIC Brightwood Test Co", "setup")
    email = f"owner-{cid}@example.com"
    portal_db.create_user(conn, email, "Owner", "owner", auth.hash_password(PW), client_id=cid)

    seen = []

    def fake_routine(name, text, routine_client=None):
        seen.append(name)
        return Classified("contract", "medium", 'Routine model: delivery note (quote: "widget")',
                          [2024], []), "ok"
    monkeypatch.setattr(ai_assist, "ask_routine", fake_routine)

    c = app.test_client()
    assert c.post("/login", data={"email": email, "password": PW}).status_code == 302
    c.post("/portal/upload",
           data={"files": [(io.BytesIO(AMBIGUOUS), "SYNTHETIC_misc_records.csv")]},
           content_type="multipart/form-data")

    docs = store.documents(conn, cid)
    conn.close()
    assert seen, "the routine model was never asked - the owner upload stayed rules-only"
    assert docs and docs[0]["sorted_by"] == "routine" and docs[0]["doc_type"] == "contract"
