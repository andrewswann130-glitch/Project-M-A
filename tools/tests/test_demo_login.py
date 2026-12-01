"""The one-click demo sign-in buttons: a real sign-in with the shared demo credentials, demo servers only."""
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools")]

from intake import config, store  # noqa: E402
from intake.web import create_app  # noqa: E402


def _app(demo=True):
    d = Path(tempfile.mkdtemp(prefix="demologin_"))
    cfg = config.Settings(secret_key="test-only", demo_mode=demo, demo_allow_uploads=False, data_dir=d, port=0,
                          admin_password=None, database_url=None, secure_cookies=False,
                          demo_staff_password="demo-staff-pw-123", demo_owner_password="demo-owner-pw-123")
    app = create_app(d / "intake.db", settings=cfg)
    app.config["CSRF_ENABLED"] = False
    return app


def test_the_buttons_sign_in_as_the_demo_staff_and_owner():
    app = _app()
    assert "Enter as demo staff" in app.test_client().get("/login").get_data(as_text=True)
    staff = app.test_client()
    r = staff.post("/login/demo", data={"role": "staff"})
    assert r.status_code == 302 and "/login" not in r.headers["Location"]
    assert staff.get("/demo").status_code == 200                      # the staff data-room list
    owner = app.test_client()
    assert owner.post("/login/demo", data={"role": "owner"}).status_code == 302
    assert owner.get("/portal").status_code == 200                    # the owner's own portal


def test_a_missing_or_unknown_role_signs_nobody_in():
    """Repro 2026-12-01, CI permission matrix: a bare POST to /login/demo signed the client in as demo staff,
    so every later request in that session (anonymous or owner) reached staff routes."""
    app = _app()
    for data in ({}, {"role": "whatever"}):
        c = app.test_client()
        assert c.post("/login/demo", data=data).status_code == 400
        r = c.get("/demo")
        assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_a_real_server_has_no_such_button_or_route():
    app = _app(demo=False)
    assert "Enter as demo staff" not in app.test_client().get("/login").get_data(as_text=True)
    assert app.test_client().post("/login/demo", data={"role": "staff"}).status_code == 404
