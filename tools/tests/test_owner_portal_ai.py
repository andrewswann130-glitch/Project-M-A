"""Owner-portal uploads and routine-model consent gates.

All tests run offline with stubs. They pin three behaviors:
  * synthetic rooms still use the hybrid routine-first path
  * real rooms skip routine-model calls until routine provider disclosure + current owner consent are in place
  * once approved and re-signed on the current NDA text/hash, real rooms may use routine-model sorting

Run: python -m pytest tools/tests/test_owner_portal_ai.py -q
"""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools")]

from intake import ai_assist, auth, config, nda, portal_db, store  # noqa: E402
from intake.classify import Classified  # noqa: E402
from intake.web import create_app  # noqa: E402

PW = "correct-horse-battery"
AMBIGUOUS = (b"SYNTHETIC miscellaneous records\nOwner SSN 123-45-6789\n"
             b"The blue widget was delivered on time to the yard\n")


def _app(tmp_path, *, demo_mode, routine_enabled=False, routine_provider=None):
    cfg = config.Settings(secret_key="test-secret", demo_mode=demo_mode, demo_allow_uploads=False, data_dir=tmp_path,
                          port=0, admin_password=None, database_url=None, secure_cookies=False,
                          demo_staff_password=PW, demo_owner_password=PW, routine_real_uploads_enabled=routine_enabled,
                          routine_provider=routine_provider)
    app = create_app(tmp_path / "intake.db", settings=cfg)
    app.config["CSRF_ENABLED"] = False
    return app


def _login_owner(app, conn, client_name):
    cid = store.add_client(conn, client_name, "setup")
    email = f"owner-{cid}@example.com"
    portal_db.create_user(conn, email, "Owner", "owner", auth.hash_password(PW), client_id=cid)
    c = app.test_client()
    assert c.post("/login", data={"email": email, "password": PW}).status_code == 302
    return c, cid


def _stub_claude(monkeypatch, seen):
    def fake_claude(name, text, client=None):
        seen.append(text)
        return Classified("contract", "medium", 'Claude: delivery note (quote: "widget")',
                          [2024], []), "ok"

    monkeypatch.setattr(ai_assist, "ask", fake_claude)


def _stub_routine(monkeypatch, seen):
    def fake_routine(name, text, routine_client=None):
        seen.append(text)
        return Classified("contract", "medium", 'Routine model: delivery note (quote: "widget")',
                          [2024], []), "ok"

    monkeypatch.setattr(ai_assist, "ask_routine", fake_routine)


def test_synthetic_owner_upload_runs_routine_sort(monkeypatch, tmp_path):
    app = _app(tmp_path, demo_mode=True)
    conn = store.connect(tmp_path / "intake.db")
    c, cid = _login_owner(app, conn, "SYNTHETIC Brightwood Test Co")
    routine_seen, claude_seen = [], []
    _stub_routine(monkeypatch, routine_seen)
    _stub_claude(monkeypatch, claude_seen)

    c.post("/portal/upload",
           data={"files": [(io.BytesIO(AMBIGUOUS), "SYNTHETIC_misc_records.csv")]},
           content_type="multipart/form-data")

    docs = store.documents(conn, cid)
    conn.close()
    assert routine_seen and "123-45-6789" not in routine_seen[0]
    assert claude_seen == []
    assert docs and docs[0]["sorted_by"] == "routine" and docs[0]["doc_type"] == "contract"


def test_real_room_upload_skips_routine_without_provider_consent(monkeypatch, tmp_path):
    app = _app(tmp_path, demo_mode=False, routine_enabled=False, routine_provider=None)
    conn = store.connect(tmp_path / "intake.db")
    c, cid = _login_owner(app, conn, "Acme Plumbing LLC")
    store.save_engagement(conn, cid, "setup", "2026-12-03", "Owner (e-signed)", None, None)
    routine_seen, claude_seen = [], []
    _stub_routine(monkeypatch, routine_seen)
    _stub_claude(monkeypatch, claude_seen)

    c.post("/portal/upload",
           data={"files": [(io.BytesIO(AMBIGUOUS), "acme_misc_records.csv")]},
           content_type="multipart/form-data")

    docs = store.documents(conn, cid)
    conn.close()
    assert routine_seen == []
    assert claude_seen and "123-45-6789" not in claude_seen[0]
    assert docs and docs[0]["sorted_by"] == "claude" and docs[0]["doc_type"] == "contract"


def test_real_room_upload_allows_routine_after_disclosure_and_current_agreement(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENWEIGHT_BASE_URL", "https://routine.example.test/v1")
    monkeypatch.setenv("OPENWEIGHT_API_KEY", "sk-test")
    monkeypatch.setenv("OPENWEIGHT_MODEL", "routine-model")
    app = _app(tmp_path, demo_mode=False, routine_enabled=True, routine_provider="RoutineHost")
    conn = store.connect(tmp_path / "intake.db")
    c, cid = _login_owner(app, conn, "Acme Plumbing LLC")

    form = {"signature": "Pat Owner", "agree": "1", "agreement_hash": nda.text_hash()}
    assert c.post("/portal/agreement", data=form).status_code == 302

    routine_seen, claude_seen = [], []
    _stub_routine(monkeypatch, routine_seen)
    _stub_claude(monkeypatch, claude_seen)
    c.post("/portal/upload",
           data={"files": [(io.BytesIO(AMBIGUOUS), "acme_misc_records.csv")]},
           content_type="multipart/form-data")

    docs = store.documents(conn, cid)
    conn.close()
    assert routine_seen and "123-45-6789" not in routine_seen[0]
    assert claude_seen == []
    assert docs and docs[0]["sorted_by"] == "routine" and docs[0]["doc_type"] == "contract"
    assert os.environ["OPENWEIGHT_BASE_URL"].startswith("https://")
