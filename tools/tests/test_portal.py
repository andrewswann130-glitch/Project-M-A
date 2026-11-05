"""Tests for the client portal: who can reach what, what owners can never see, releases,
uploads and invites.

Run:  .venv\\Scripts\\python.exe tools\\tests\\test_portal.py      (or python -m pytest tools/tests -q)

The world every test runs in (built once, see world()):
  room A  SYNTHETIC Hollins Creek Lawn (the demo room), owner A = the demo owner login
  room B  SYNTHETIC Other Co, with its own owner B and one uploaded file
  room C  a real (non-SYNTHETIC) room with owner C, no NDA recorded yet
  staff   the demo staff login
Internal data in room A is seeded with unique LEAK-MARK strings so the leak test can't pass by luck.
"""
from __future__ import annotations

import io
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

from intake import analysis, auth, config, demo, portal_db, store   # noqa: E402

failures, passed = [], []


def check(name, cond, detail=""):
    if cond:
        print(f"PASS  {name}")
        passed.append(name)
    else:
        print(f"FAIL  {name}  {detail}")
        failures.append(name)
    assert cond, f"{name}  {detail}"


PW = "correct-horse-battery"
MARKS = {
    "item_note": "LEAK-MARK-INTERNAL-NOTE-7f3",
    "message": "LEAK-MARK-INTERNAL-MSG-9a1",
    "issue_note": "LEAK-MARK-ISSUE-NOTE-2c4",
    "addback_reason": "LEAK-MARK-ADDBACK-REASON-5d8",
    "time_note": "LEAK-MARK-TIME-6e2",
}
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n" + b"Profit and loss statement 2025 " * 20

_W: dict = {}


def _settings(d: Path, demo_mode=True):
    return config.Settings(secret_key="test-secret", demo_mode=demo_mode, demo_allow_uploads=False, data_dir=d, port=0,
                           admin_password=None, database_url=None, secure_cookies=False,
                           demo_staff_password=PW, demo_owner_password=PW)


def _client(app, email, pw=PW):
    c = app.test_client()
    r = c.post("/login", data={"email": email, "password": pw})
    assert r.status_code == 302, (email, r.status_code)
    return c


def world():
    if _W:
        return _W
    from intake.web import create_app
    d = Path(tempfile.mkdtemp(prefix="portal_"))
    app = create_app(d / "intake.db", settings=_settings(d))
    app.config["CSRF_ENABLED"] = False          # enabled and tested on its own in test_8
    conn = store.connect(d / "intake.db")
    a = next(c for c in store.clients(conn) if c["name"] == demo.ROOM_NAME)
    b = store.add_client(conn, "SYNTHETIC Other Co", "setup")
    cc = store.add_client(conn, "Acme Plumbing LLC", "setup")
    portal_db.create_user(conn, "ownerb@example.com", "Owner B", "owner", auth.hash_password(PW), client_id=b)
    portal_db.create_user(conn, "ownerc@example.com", "Owner C", "owner", auth.hash_password(PW), client_id=cc)
    # internal data in room A, each carrying a unique marker
    item = portal_db.checklist(conn, a["id"])[0]
    portal_db.save_item(conn, a["id"], "setup", item_id=item["id"], internal_note=MARKS["item_note"], help=item["help"])
    rid = portal_db.sent_requests(conn, a["id"])[0]["id"]
    portal_db.add_message(conn, a["id"], rid, "setup", "staff", MARKS["message"], "internal")
    an = analysis.run(conn, a["id"], demo.as_of())
    store.set_issue_status(conn, a["id"], an["issues"][0].kind, "fixing", MARKS["issue_note"], "setup")
    owner_prop = next(x for x in store.adjustments(conn, a["id"]) if x["kind"] == "owner")
    store.decide_adjustment(conn, owner_prop["id"], "accepted", "setup", None, MARKS["addback_reason"],
                            evidence_doc_id=store.documents(conn, a["id"])[0]["id"], basis="SYNTHETIC test setup")
    store.add_time(conn, a["id"], "setup", "Add-back review", 30, MARKS["time_note"], "2026-09-30")
    an = analysis.run(conn, a["id"], demo.as_of())
    staff = _client(app, demo.DEMO_STAFF[0])
    owner_a = _client(app, demo.DEMO_OWNER[0])
    owner_b = _client(app, "ownerb@example.com")
    owner_c = _client(app, "ownerc@example.com")
    owner_b.post("/portal/upload", data={"files": [(io.BytesIO(PDF), "b_pl_2025.pdf")]}, content_type="multipart/form-data")
    fb = portal_db.files(conn, b)[0]
    fa = portal_db.files(conn, a["id"])[0]
    _W.update(app=app, d=d, conn=conn, a=a, b=store.client(conn, b), c=store.client(conn, cc), an=an, rid=rid,
              staff=staff, owner_a=owner_a, owner_b=owner_b, owner_c=owner_c, fa=fa, fb=fb)
    return _W


def _url(rule, w, room_key="a"):
    """Fill in a rule's parameters with real ids from room A (or room_key)."""
    room = w[room_key]
    vals = {"cid": room["uid"], "fid": w["fa"]["id"], "token": "not-a-real-token", "rid": w["rid"],
            "doc_id": store.documents(w["conn"], w["a"]["id"])[0]["id"], "aid": 1, "iid": 1}
    url = rule.rule
    for arg in rule.arguments:
        url = re.sub(r"<(?:[a-z]+:)?" + arg + ">", str(vals.get(arg, 1)), url)
    return url


# ---------------------------------------------------------------------------
# 1. permission matrix: every route x every role
# ---------------------------------------------------------------------------

def test_1_permission_matrix():
    w = world()
    app = w["app"]
    undeclared = [r.rule for r in app.url_map.iter_rules()
                  if getattr(app.view_functions[r.endpoint], "_access", None) is None]
    check("1a. every registered route declares who may use it (public / staff / owner)", not undeclared, f"{undeclared}")
    anon = app.test_client()
    bad = []
    rules = sorted(app.url_map.iter_rules(), key=lambda r: (r.rule == "/logout", r.rule))
    for rule in rules:
        level = getattr(app.view_functions[rule.endpoint], "_access")
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            url = _url(rule, w)
            for who, client in (("anon", anon), ("owner_a", w["owner_a"]), ("owner_b", w["owner_b"]), ("staff", w["staff"])):
                if rule.rule == "/logout" and who != "anon":
                    continue                       # signing out would end the test clients' sessions
                r = getattr(client, method.lower())(url)
                code, loc = r.status_code, r.headers.get("Location", "")
                to_login = code == 302 and "/login" in loc
                if code >= 500:
                    bad.append((method, rule.rule, who, code, "server error"))
                elif level == "staff_or_admin":
                    if who.startswith("owner") and code != 403:
                        bad.append((method, rule.rule, who, code, "owner reached the inquiry queue"))
                    if who == "anon" and not (to_login or code == 401):
                        bad.append((method, rule.rule, who, code, "anonymous reached the inquiry queue"))
                    if who == "staff" and (code in (401, 403) or to_login):
                        bad.append((method, rule.rule, who, code, "staff refused"))
                elif level == "public":
                    # By design: signing out lands on sign-in; the MFA step needs a password first; this demo refuses registrations.
                    if rule.rule in ("/logout", "/login/mfa") or (rule.rule == "/register" and method == "POST"):
                        continue
                    if code == 403 or to_login:
                        bad.append((method, rule.rule, who, code, "public route refused"))
                elif who == "anon":
                    if not to_login:
                        bad.append((method, rule.rule, who, code, "anonymous not sent to sign-in"))
                elif level == "signed_in":
                    if code == 403 or to_login:
                        bad.append((method, rule.rule, who, code, "account holder refused their own account page"))
                elif level == "staff":
                    if who.startswith("owner") and code not in (403, 404):
                        bad.append((method, rule.rule, who, code, "owner reached a staff route"))
                    if who == "staff" and (code == 403 or to_login):
                        bad.append((method, rule.rule, who, code, "staff refused"))
                elif level == "owner":
                    if who == "staff" and code != 403:
                        bad.append((method, rule.rule, who, code, "staff reached the portal without View as client"))
                    if who == "owner_a" and (code == 403 or to_login):
                        bad.append((method, rule.rule, who, code, "owner refused own portal"))
                    if who == "owner_b" and any(a in rule.arguments for a in ("fid", "rid")) and code != 404:
                        bad.append((method, rule.rule, who, code, "owner B reached room A's file/question/report"))
    check("1b. matrix: anonymous -> sign-in, owners -> 403/404 on staff routes and on room A's items, staff -> allowed, no 500s",
          not bad, "\n      " + "\n      ".join(map(str, bad[:20])))
    # room B's staff URLs for owner A
    rb = [r for r in app.url_map.iter_rules() if "cid" in r.arguments and "GET" in r.methods]
    leaks = [r.rule for r in rb if w["owner_a"].get(_url(r, w, "b")).status_code not in (403, 404)]
    check("1c. owner A gets 403/404 on every room-B URL", not leaks, f"{leaks}")


def test_1d_a_pending_account_reaches_only_its_own_account_pages():
    w = world()
    app, conn = w["app"], w["conn"]
    from intake import accounts
    accounts.create_pending(conn, "pending.matrix@example.test", "Pending", auth.hash_password(PW))
    c = _client(app, "pending.matrix@example.test")
    bad = []
    for rule in app.url_map.iter_rules():
        level = getattr(app.view_functions[rule.endpoint], "_access")
        if level in ("public", "signed_in") or "GET" not in rule.methods:
            continue
        r = c.get(_url(rule, w))
        reaches = r.status_code < 300 or (r.status_code == 302 and "/account/status" not in r.headers["Location"])
        if reaches:
            bad.append((rule.rule, r.status_code))
    check("1d. pending: every staff, owner and inquiry page is refused or goes to the status page", not bad, f"{bad[:15]}")
    posts = [r for r in app.url_map.iter_rules() if getattr(app.view_functions[r.endpoint], "_access") in ("staff", "owner", "staff_or_admin") and "POST" in r.methods]
    wrong = [(r.rule, code) for r in posts if (code := c.post(_url(r, w)).status_code) != 403]
    check("1e. pending: every staff, owner and inquiry action is refused", not wrong, f"{wrong[:15]}")


def test_2_a_route_without_a_declaration_is_refused_and_caught():
    from intake.web import create_app
    d = Path(tempfile.mkdtemp(prefix="portal_undeclared_"))
    app = create_app(d / "intake.db", settings=_settings(d, demo_mode=False))

    @app.get("/forgot-to-declare")
    def forgot():
        return "secret"
    r = app.test_client().get("/forgot-to-declare")
    found = [r2.rule for r2 in app.url_map.iter_rules() if getattr(app.view_functions[r2.endpoint], "_access", None) is None]
    check("2a. a new route with no @access is refused (default deny)", r.status_code == 403 and b"secret" not in r.data, r.status_code)
    check("2b. the declaration scan used by test 1 catches it", found == ["/forgot-to-declare"], f"{found}")


# ---------------------------------------------------------------------------
# 3. leak test: owner pages contain no internal data
# ---------------------------------------------------------------------------

def _owner_pages(w, client):
    pages = ["/portal", "/portal/documents", "/portal/upload", "/portal/questions", "/portal/about", "/portal/expenses",
             "/portal/reports", "/portal/templates", "/portal/templates/customer_revenue", "/portal/templates/payroll",
             "/portal/templates/personal_expenses", "/portal/templates/debt_equipment"]
    pages += [f"/portal/questions/{r['id']}" for r in portal_db.sent_requests(w["conn"], w["a"]["id"])]
    pages += [f"/portal/files/{f['id']}/history" for f in portal_db.files(w["conn"], w["a"]["id"])[:5]]
    out = {p: client.get(p) for p in pages}
    out["/portal/upload/guess (json)"] = client.post("/portal/upload/guess", json={"names": ["taxes 2024 final.pdf"]})
    return out


def _forbidden_strings(w):
    an = w["an"]
    s = list(MARKS.values())
    s += [i.title for i in an["issues"]]
    for k in ("likely_low", "likely_high", "point", "market_low", "market_high"):
        if an["value"] and an["value"].get(k):
            s.append(f"{an['value'][k]:,.0f}")
    s += [f"{y['sde']:,.0f}" for y in an["sde"].values() if y.get("sde")]
    s += ["HIDDEN]", "[ACCOUNT", "sensitive number", "redaction", "Redaction", "Owner-proposed. Needs supporting",
          "Internal:", "landlord consent is a likely buyer condition"]
    return s


def test_3_owner_pages_leak_nothing_internal():
    w = world()
    pages = _owner_pages(w, w["owner_a"])
    bad_status = {p: r.status_code for p, r in pages.items() if r.status_code != 200}
    check("3a. every owner page renders for the owner", not bad_status, f"{bad_status}")
    forbidden = _forbidden_strings(w)
    hits = [(p, s) for p, r in pages.items() for s in forbidden if s in r.get_data(as_text=True)]
    check(f"3b. no internal string ({len(forbidden)} checked: markers, issue titles, value and SDE figures, redaction details) "
          "appears in any owner page, comment, hidden field or JSON", not hits, f"{hits[:10]}")
    lease_q = next(r["id"] for r in portal_db.sent_requests(w["conn"], w["a"]["id"]) if r["key"] == "lease")
    q = w["owner_a"].get(f"/portal/questions/{lease_q}").get_data(as_text=True)
    check("3c. the owner sees the staff reply marked client-visible, and not the internal note on the same thread",
          "This is the one open question on it." in q and "likely buyer condition" not in q)
    exp = w["owner_a"].get("/portal/expenses").get_data(as_text=True)
    check("3d. an add-back we already decided still reads 'under review' until results are released",
          "Submitted, under review" in exp and "Accepted" not in exp)


# ---------------------------------------------------------------------------
# 4. releases
# ---------------------------------------------------------------------------

def test_4_release_unrelease():
    w = world()
    staff, owner, uid = w["staff"], w["owner_a"], w["a"]["uid"]
    before = owner.get("/portal/reports").get_data(as_text=True)
    check("4a. before release the owner's Reports page is empty", "Sell-Ready Report" not in before and "No reports yet" in before)
    staff.post(f"/demo/c/{uid}/releases", data={"kind": "sell_ready_report"})
    rel = portal_db.releases(w["conn"], w["a"]["id"], active_only=True)[0]
    page = owner.get("/portal/reports").get_data(as_text=True)
    dl = owner.get(f"/portal/reports/{rel['id']}")
    check("4b. released: the owner sees it with its release date and can download that exact file",
          "Sell-Ready Report (version 1)" in page and "Ready " in page and dl.status_code == 200 and dl.data[:2] == b"PK")
    check("4c. other owners can't download it", w["owner_b"].get(f"/portal/reports/{rel['id']}").status_code == 404)
    staff.post(f"/demo/c/{uid}/releases/{rel['id']}/unrelease")
    check("4d. un-released: gone from the page and the download",
          "Sell-Ready Report" not in owner.get("/portal/reports").get_data(as_text=True)
          and owner.get(f"/portal/reports/{rel['id']}").status_code == 404)
    staff.post(f"/demo/c/{uid}/releases", data={"kind": "addback_results"})
    exp = owner.get("/portal/expenses").get_data(as_text=True)
    check("4e. releasing expense results shows Accepted, still without our reasoning",
          "Accepted" in exp and MARKS["addback_reason"] not in exp)
    outbox = [r["kind"] for r in w["conn"].execute("SELECT kind FROM outbox")]
    check("4f. releases write an owner notification to the outbox", "released" in outbox)


# ---------------------------------------------------------------------------
# 5. uploads
# ---------------------------------------------------------------------------

def _up(client, files, **form):
    return client.post("/portal/upload", data={"files": files, **form}, content_type="multipart/form-data",
                       follow_redirects=True)


def test_5_uploads():
    w = world()
    ob, conn, b = w["owner_b"], w["conn"], w["b"]["id"]
    n0 = len(portal_db.files(conn, b))
    r = _up(ob, [(io.BytesIO(b"MZ\x90\x00 not a pdf"), "invoice.pdf"), (io.BytesIO(b"MZ\x90"), "setup.exe")])
    t = r.get_data(as_text=True)
    check("5a. blocked: a program renamed .pdf, and an .exe", len(portal_db.files(conn, b)) == n0
          and "doesn&#39;t look like a real PDF" in t and "isn&#39;t a type we can take" in t, t[-400:])
    ok = [(io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * 200), "receipt photo.png"),
          (io.BytesIO(b"PK\x03\x04" + b"0" * 300), "payroll 2025.xlsx"), (io.BytesIO(b"Customer,Revenue\nA,100\n"), "customers.csv")]
    _up(ob, ok)
    check("5b. allowed: PNG, XLSX and CSV", len(portal_db.files(conn, b)) == n0 + 3)
    big = io.BytesIO(b"%PDF-1.4\n" + b"0" * (25 * 1024 * 1024 + 10))
    t = _up(ob, [(big, "huge.pdf")]).get_data(as_text=True)
    check("5c. over 25 MB is refused with a plain explanation", "The limit is 25 MB" in t and len(portal_db.files(conn, b)) == n0 + 3)
    t = _up(ob, [(io.BytesIO(PDF), "same file renamed.pdf")]).get_data(as_text=True)
    check("5d. duplicate detected by content, whatever the name", "is the same file you sent" in t
          and len(portal_db.files(conn, b)) == n0 + 3)
    old = w["fb"]
    _up(ob, [(io.BytesIO(PDF + b" corrected"), "b_pl_2025 corrected.pdf")], replace=old["id"])
    new = next(f for f in portal_db.files(conn, b) if f["original_name"] == "b_pl_2025 corrected.pdf")
    hist = ob.get(f"/portal/files/{new['id']}/history").get_data(as_text=True)
    check("5e. replacing keeps version history (v2 current, v1 still downloadable)",
          new["version"] == 2 and new["replaces_id"] == old["id"] and "b_pl_2025.pdf" in hist
          and ob.get(f"/portal/files/{old['id']}").status_code == 200)
    ob.post(f"/portal/files/{new['id']}/withdraw")
    row = portal_db.file(conn, new["id"])
    check("5f. owners withdraw (soft delete): file kept, out of the analysis",
          row["withdrawn_at"] and row["stored_path"] and store.document(conn, row["document_id"])["withdrawn_at"])
    check("5g. owner A can't download owner B's file by changing the id",
          w["owner_a"].get(f"/portal/files/{old['id']}").status_code == 404
          and w["owner_a"].get(f"/portal/files/{old['id']}/history").status_code == 404)
    w["staff"].post(f"/demo/c/{w['b']['uid']}/files/{old['id']}/purge", data={"confirm": "PURGE"})
    gone = portal_db.file(conn, old["id"])
    check("5h. only staff purge: original deleted from disk, record kept",
          gone["purged_at"] and not gone["stored_path"] and ob.get(f"/portal/files/{old['id']}").status_code == 404)
    oc, cc = w["owner_c"], w["c"]
    t = _up(oc, [(io.BytesIO(PDF), "pl.pdf")]).get_data(as_text=True)
    check("5i-0. this demo refuses a real room's upload, whatever the NDA says",
          not portal_db.files(conn, cc["id"]) and "taking documents" in t)
    closed = config.real_uploads_open
    config.real_uploads_open = lambda _cfg: True      # the same rules on a server that is open for real records
    try:
        t = _up(oc, [(io.BytesIO(PDF), "pl.pdf")]).get_data(as_text=True)
        check("5i. NDA gate: a real room refuses uploads until an NDA is recorded, and says why",
              not portal_db.files(conn, cc["id"]) and "confidentiality agreement" in t)
        store.save_engagement(conn, cc["id"], "setup", "2026-09-30", "Owner C", None, None)
        _up(oc, [(io.BytesIO(PDF), "pl.pdf")])
        check("5j. after the NDA date is recorded the same upload goes through", len(portal_db.files(conn, cc["id"])) == 1)
    finally:
        config.real_uploads_open = closed
    check("5k. uploads are never served as static files", w["app"].test_client().get(
        f"/uploads/{w['b']['uid']}/{new['id']}").status_code == 404 and "static" not in w["app"].view_functions)


# ---------------------------------------------------------------------------
# 6. invites
# ---------------------------------------------------------------------------

def test_6_invites():
    w = world()
    app, conn, uid = w["app"], w["conn"], w["b"]["uid"]
    w["staff"].post(f"/demo/c/{uid}/invite", data={"name": "New Owner", "email": "new.owner@example.com"})
    with w["staff"].session_transaction() as s:
        link = s.get("invite_link") or ""
    page = w["staff"].get(f"/demo/c/{uid}/client").get_data(as_text=True)
    token = re.search(r"/invite/([A-Za-z0-9_-]+)", page)
    token = token.group(1) if token else link.rsplit("/", 1)[-1]
    stored = [r[0] for r in conn.execute("SELECT token_hash FROM invites")]
    check("6a. only a hash of the token is stored", token and token not in stored and len(stored[-1]) == 64)
    c1 = app.test_client()
    short = c1.post(f"/invite/{token}", data={"password": "short", "confirm": "short"})
    check("6b. a weak password is refused", short.status_code == 400)
    r = c1.post(f"/invite/{token}", data={"password": PW, "confirm": PW})
    check("6c. the invite sets a password and signs the owner in to their own room",
          r.status_code == 302 and c1.get("/portal").status_code == 200
          and portal_db.user_by_email(conn, "new.owner@example.com")["client_id"] == w["b"]["id"])
    r2 = app.test_client().post(f"/invite/{token}", data={"password": PW + "x", "confirm": PW + "x"})
    check("6d. one-time: the same link can't be used again", r2.status_code == 410)
    w["staff"].post(f"/demo/c/{uid}/invite", data={"name": "Late Owner", "email": "late@example.com"})
    late = portal_db.invites(conn, w["b"]["id"])[0]
    conn.execute("UPDATE invites SET expires_at=? WHERE id=?",
                 ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(), late["id"]))
    conn.commit()
    tok_late = portal_db.create_invite(conn, w["b"]["id"], "later@example.com", "Later", "setup", days=-1)
    check("6e. an expired link is refused", app.test_client().get(f"/invite/{tok_late}").status_code == 410)
    before = portal_db.user_by_email(conn, demo.DEMO_STAFF[0])["password_hash"]
    w["staff"].post(f"/demo/c/{uid}/invite", data={"name": "Takeover", "email": demo.DEMO_STAFF[0]})
    tok = portal_db.create_invite(conn, w["b"]["id"], demo.DEMO_STAFF[0], "Takeover", "setup")
    r = app.test_client().post(f"/invite/{tok}", data={"password": "attacker-password-1", "confirm": "attacker-password-1"})
    after = portal_db.user_by_email(conn, demo.DEMO_STAFF[0])
    check("6f. no account takeover: an invite for an existing email can't change that account",
          r.status_code == 409 and after["password_hash"] == before and after["role"] == "staff")
    before_n = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    r = app.test_client().post("/register", data={"name": "X", "email": "x@example.test", "password": PW, "confirm": PW, "ack_scope": "1", "ack_privacy": "1"})
    check("6g. the demo takes no registrations", r.status_code == 403 and conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == before_n)


# ---------------------------------------------------------------------------
# 7-9. sessions, CSRF, rate limiting, view-as
# ---------------------------------------------------------------------------

def test_7_login_rate_limit_and_cookie_flags():
    from intake.web import create_app
    d = Path(tempfile.mkdtemp(prefix="portal_rl_"))
    app = create_app(d / "intake.db", settings=_settings(d))
    app.config["CSRF_ENABLED"] = False
    c = app.test_client()
    codes = [c.post("/login", data={"email": demo.DEMO_OWNER[0], "password": "wrong"}).status_code for _ in range(5)]
    sixth = c.post("/login", data={"email": demo.DEMO_OWNER[0], "password": PW})
    check("7a. after 5 failed sign-ins, even the right password is refused for a while", codes == [401] * 5 and sixth.status_code == 429)
    ok = app.test_client().post("/login", data={"email": demo.DEMO_STAFF[0], "password": PW})
    cookie = ok.headers.get("Set-Cookie", "")
    check("7b. session cookie is HttpOnly and SameSite", "HttpOnly" in cookie and "SameSite=Lax" in cookie, cookie)
    d2 = Path(tempfile.mkdtemp(prefix="portal_sec_"))
    s2 = _settings(d2)
    s2 = config.Settings(**{**s2.__dict__, "secure_cookies": True})
    app2 = create_app(d2 / "intake.db", settings=s2)
    app2.config["CSRF_ENABLED"] = False
    cookie2 = app2.test_client().post("/login", data={"email": demo.DEMO_STAFF[0], "password": PW}).headers.get("Set-Cookie", "")
    check("7c. in production (SECURE_COOKIES / demo mode) the cookie is Secure", "Secure" in cookie2, cookie2)
    lo = _client(app, demo.DEMO_STAFF[0])
    lo.post("/logout")
    check("7d. sign out ends the session", lo.get("/demo").status_code == 302)


def test_8_csrf_required_on_every_form():
    from intake.web import create_app
    d = Path(tempfile.mkdtemp(prefix="portal_csrf_"))
    app = create_app(d / "intake.db", settings=_settings(d))        # CSRF on (the default)
    c = app.test_client()
    no_token = c.post("/login", data={"email": demo.DEMO_STAFF[0], "password": PW})
    page = c.get("/login").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page)
    with_token = c.post("/login", data={"email": demo.DEMO_STAFF[0], "password": PW, "csrf_token": token.group(1)})
    home = c.get("/demo").get_data(as_text=True)
    forms = re.findall(r"<form\b[^>]*method=\"post\"[^>]*>", home, re.I)
    tokens = re.findall(r'name="csrf_token"', home)
    check("8a. a form posted without its token is refused", no_token.status_code == 400)
    check("8b. with the token from the page it works", with_token.status_code == 302)
    check("8c. every POST form on a page carries the token", forms and len(tokens) >= len(forms), f"{len(forms)} forms, {len(tokens)} tokens")


def test_9_view_as_client():
    w = world()
    staff, uid = w["staff"], w["a"]["uid"]
    staff.post(f"/demo/c/{uid}/view-as-client")
    page = staff.get("/portal")
    blocked = staff.post("/portal/expenses", data={"label": "x", "amount": "1", "year": "2025"})
    owner_page = w["owner_a"].get("/portal").get_data(as_text=True)
    body = page.get_data(as_text=True)
    same = re.sub(r'(?s)<div class="viewas".*?</div>|<form method="post" action="/logout">.*?</form>|<script>.*?</script>|'
                  r'value="[^"]*"', "", body)
    same_o = re.sub(r'(?s)<form method="post" action="/logout">.*?</form>|<script>.*?</script>|value="[^"]*"', "", owner_page)
    check("9a. staff 'View as client' shows the owner's portal, marked as such", page.status_code == 200 and "seeing exactly what the owner sees" in body)
    check("9b. while viewing as the client, staff can't act as the owner", blocked.status_code == 403)
    check("9c. it's the same page the owner gets (apart from the greeting and banner)",
          same.replace("Welcome.", "").count("<div class=\"card") == same_o.count("<div class=\"card"))
    staff.post("/demo/view-as/exit")
    check("9d. leaving view-as returns staff to the data room, and /portal is staff-only again", staff.get("/portal").status_code == 403)


def test_10_create_staff_command():
    from intake.web import create_app
    d = Path(tempfile.mkdtemp(prefix="portal_cli_"))
    app = create_app(d / "intake.db", settings=_settings(d, demo_mode=False))
    run = app.test_cli_runner()
    ok = run.invoke(args=["create-staff", "--email", "cli@tieout.example", "--name", "CLI Staff", "--password", PW])
    dup = run.invoke(args=["create-staff", "--email", "cli@tieout.example", "--name", "Dup", "--password", PW])
    weak = run.invoke(args=["create-staff", "--email", "weak@tieout.example", "--name", "Weak", "--password", "short"])
    u = portal_db.user_by_email(store.connect(d / "intake.db"), "cli@tieout.example")
    check("10a. flask create-staff makes a staff account with a hashed password",
          ok.exit_code == 0 and u and u["role"] == "staff" and u["password_hash"].startswith("scrypt:"), ok.output)
    check("10b. it refuses a duplicate email and a short password", dup.exit_code == 1 and weak.exit_code == 1)


def test_11_sign_out_is_visible_everywhere_you_are_signed_in():
    w = world()
    pages = {"data room": w["staff"].get("/demo"), "room page": w["staff"].get(f"/demo/c/{w['a']['uid']}/overview"),
             "landing (staff)": w["staff"].get("/"), "sign-in page (staff)": w["staff"].get("/login"),
             "portal": w["owner_a"].get("/portal"), "landing (owner)": w["owner_a"].get("/")}
    missing = [k for k, r in pages.items() if 'action="/logout"' not in r.get_data(as_text=True)]
    check("11a. a Sign out button is on every page type while signed in, so accounts can be switched", not missing, f"{missing}")
    check("11b. the sign-in page says who is already signed in",
          "signed in as <b>Demo Staff</b>" in pages["sign-in page (staff)"].get_data(as_text=True))


# ---------------------------------------------------------------------------
# 12-18. Templates tab: on-page tables and their Excel versions (owner_templates.py)
# ---------------------------------------------------------------------------

def _xlsx(client, kind):
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(client.get(f"/portal/templates/{kind}/blank.xlsx").data))


def _saved(wb) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _sent(conn, cid, name):
    return [f for f in portal_db.files(conn, cid, include_inactive=True) if f["original_name"] == name]


def test_12_templates_tab_and_blank_excel():
    from intake import owner_templates, uploads
    w = world()
    o = w["owner_a"]
    ts = owner_templates.all_templates()
    check("12a. the portal has a Templates tab", 'href="/portal/templates"' in o.get("/portal").get_data(as_text=True))
    lst = o.get("/portal/templates").get_data(as_text=True)
    check("12b. it lists the four templates, none started yet",
          all(t.title in lst for t in ts.values()) and lst.count("Not started") == 4)
    bad = []
    for k in ts:
        r = o.get(f"/portal/templates/{k}")
        page = r.get_data(as_text=True)
        if not (r.status_code == 200 and 'class="sheet"' in page and f"/portal/templates/{k}/blank.xlsx" in page
                and f"/portal/templates/{k}/import" in page and "Send to Tieout" in page):
            bad.append(k)
    check("12c. each template page has its table, Send, and both Excel buttons", not bad, f"{bad}")
    page = o.get("/portal/templates/payroll").get_data(as_text=True)
    check("12c2. autosave posts to the form's address (found live: with buttons named 'action', form.action is the buttons, "
          "so autosave went to /portal/templates/[object RadioNodeList])",
          'name="action"' in page and "fetch(form.getAttribute('action')" in page and "fetch(form.action" not in page)
    check("12d. an unknown template is a 404", o.get("/portal/templates/nope").status_code == 404)
    r = o.get("/portal/templates/customer_revenue/blank.xlsx")
    wb = _xlsx(o, "customer_revenue")
    ws = wb["Customers"]
    choices = [dv.formula1 for dv in ws.data_validations.dataValidation]
    check("12e. the blank Excel has a start-here sheet, headings, a grey example row, drop-down choices and a hidden marker",
          r.status_code == 200 and r.mimetype == uploads.ALLOWED[".xlsx"] and "attachment" in r.headers["Content-Disposition"]
          and wb.sheetnames == ["Start here", "Customers", "tieout"] and ws["A1"].value == "Customer"
          and ws["A2"].value.startswith("Example: ") and any("Repeat or contract" in (f or "") for f in choices)
          and wb["tieout"].sheet_state == "hidden" and wb["tieout"]["A1"].value.startswith("TIEOUT TEMPLATE customer_revenue v1"),
          f"{wb.sheetnames}")
    debts = _xlsx(o, "debt_equipment")
    check("12f. a template with two tables gets one sheet for each", debts.sheetnames == ["Start here", "Loans and credit", "Equipment", "tieout"])


def test_13_excel_round_trip_fills_the_table_without_sending():
    from intake import owner_templates
    w = world()
    o, conn, b = w["owner_b"], w["conn"], w["b"]
    y = owner_templates.get("customer_revenue").years
    wb = _xlsx(o, "customer_revenue")
    ws = wb["Customers"]
    ws.append(["SYNTHETIC Riverside HOA", "Repeat or contract", 78000, 81500, 84000])
    ws.append(["SYNTHETIC Smith residence", "one-time", None, "12k", "$9,500"])
    files_before = len(portal_db.files(conn, b["id"], include_inactive=True))
    r = o.post("/portal/templates/customer_revenue/import", data={"file": (io.BytesIO(_saved(wb)), "my customers.xlsx")},
               content_type="multipart/form-data", follow_redirects=True)
    rows = portal_db.template_draft(conn, b["id"], "customer_revenue")["data"]["customers"]
    check("13a. importing skips the example row and keeps both rows as typed, including '12k' and '$9,500'",
          [x["customer"] for x in rows] == ["SYNTHETIC Riverside HOA", "SYNTHETIC Smith residence"]
          and rows[1][f"rev_{y[1]}"] == "12k" and rows[1][f"rev_{y[2]}"] == "$9,500", f"{rows}")
    page = r.get_data(as_text=True)
    check("13b. the rows show in the on-page table with totals ('12k' counts as 12,000), and nothing was sent yet",
          "We read 2 rows" in page and 'value="SYNTHETIC Riverside HOA"' in page and "$93,500" in page
          and len(portal_db.files(conn, b["id"], include_inactive=True)) == files_before)
    wrong = o.post("/portal/templates/customer_revenue/import",
                   data={"file": (io.BytesIO(_saved(_xlsx(o, "payroll"))), "payroll.xlsx")},
                   content_type="multipart/form-data", follow_redirects=True).get_data(as_text=True)
    from openpyxl import Workbook
    other = Workbook()
    other.active.append(["Customer", "Revenue"])
    plain = o.post("/portal/templates/customer_revenue/import", data={"file": (io.BytesIO(_saved(other)), "mine.xlsx")},
                   content_type="multipart/form-data", follow_redirects=True).get_data(as_text=True)
    still = portal_db.template_draft(conn, b["id"], "customer_revenue")["data"]["customers"]
    check("13c. another template's file, or any other spreadsheet, is refused with a plain reason, and the table is kept",
          "“Payroll by role” template" in wrong and "one of our templates" in plain and len(still) == 2)


def test_14_sending_a_template_makes_a_classified_document_on_the_checklist():
    from intake import owner_templates, uploads
    w = world()
    o, conn, b = w["owner_b"], w["conn"], w["b"]
    t = owner_templates.get("customer_revenue")
    y = t.years
    form = {"customers.0.customer": "SYNTHETIC Riverside HOA", "customers.0.kind": "Repeat or contract",
            f"customers.0.rev_{y[2]}": "84,000", "customers.1.customer": '=HYPERLINK("http://x")', f"customers.1.rev_{y[2]}": "1k",
            "customers.7.customer": "", "action": "send"}
    o.post("/portal/templates/customer_revenue", data=form)
    sent = _sent(conn, b["id"], t.filename)
    f = sent[0] if sent else {}
    doc = store.document(conn, f.get("document_id") or 0) or {}
    item = portal_db.checklist_item(conn, f.get("item_id") or 0) or {}
    check("14a. sending makes one document, read with certainty as revenue by customer for the three years",
          len(sent) == 1 and doc.get("doc_type") == "customer_list" and doc.get("confidence") == "high"
          and doc.get("years") == list(y) and not doc.get("needs_human"), f"{doc.get('doc_type')} {doc.get('years')}")
    check("14b. it's filed under the checklist's customer list item, which now reads 'Sent, we're checking it'",
          "customer list" in item.get("label", "").lower() and item.get("status") == "uploaded", f"{item}")
    body = (uploads.read_bytes(f.get("stored_path")) or b"").decode("utf-8")
    check("14c. the file is labeled SYNTHETIC in a synthetic room, starts with the marker, and text that looks like a "
          "formula is kept as plain text", body.startswith("SYNTHETIC") and f"TIEOUT TEMPLATE customer_revenue v1 years {y[0]}" in body
          and "'=HYPERLINK" in body and "Total,,0,0,85000" in body, body[:400])
    again = o.post("/portal/templates/customer_revenue", data=form, follow_redirects=True).get_data(as_text=True)
    check("14d. sending the same rows again the same day doesn't add a second copy",
          "Nothing has changed" in again and len(_sent(conn, b["id"], t.filename)) == 1)
    o.post("/portal/templates/customer_revenue", data=dict(form, **{f"customers.0.rev_{y[2]}": "85,000"}))
    versions = _sent(conn, b["id"], t.filename)
    live = [x for x in versions if not x["superseded_at"]]
    check("14e. sending a changed table replaces the earlier file as version 2, and the first is kept as an earlier version",
          len(versions) == 2 and len(live) == 1 and live[0]["version"] == 2 and live[0]["replaces_id"] == f.get("id"))
    check("14f. the Templates list shows it as sent", "Sent " in o.get("/portal/templates").get_data(as_text=True))
    docs = o.get("/portal/documents").get_data(as_text=True)
    check("14g. the Documents tab offers the table for items it can fill", "/portal/templates/payroll" in docs)


def test_15_payroll_and_debts_are_recognized_and_filed():
    from intake import classify, owner_templates, uploads
    from intake.web import FOLDERS
    w = world()
    o, conn, b = w["owner_b"], w["conn"], w["b"]
    pay, debt = owner_templates.get("payroll"), owner_templates.get("debt_equipment")
    o.post("/portal/templates/payroll", data={"people.0.role": "Crew lead", "people.0.status": "full-time",
                                              "people.0.pay_rate": "24.50", "people.0.hours": "2,210",
                                              "people.0.gross": "54145", "action": "send"})
    o.post("/portal/templates/debt_equipment", data={"loans.0.lender": "Example Community Bank", "loans.0.balance": "48,200",
                                                     "loans.0.ends": "June 2028", "equipment.0.item": "2022 Ford F-250",
                                                     "equipment.0.value": "38k", "action": "send"})
    p = (_sent(conn, b["id"], pay.filename) or [{}])[0]
    d = (_sent(conn, b["id"], debt.filename) or [{}])[0]
    pdoc, ddoc = store.document(conn, p.get("document_id") or 0) or {}, store.document(conn, d.get("document_id") or 0) or {}
    check("15a. payroll is read as payroll for last year and filed under the payroll item",
          pdoc.get("doc_type") == "payroll" and pdoc.get("years") == list(pay.years)
          and "payroll" in (portal_db.checklist_item(conn, p.get("item_id") or 0) or {}).get("label", "").lower())
    body = (uploads.read_bytes(d.get("stored_path")) or b"").decode("utf-8")
    check("15b. debts and equipment is read as a debt schedule, filed with the financial statements, with both tables "
          "and the month written as 2028-06", ddoc.get("doc_type") == "debt_schedule" and "debt_schedule" in FOLDERS[0][2]
          and "Loans and credit" in body and "Equipment" in body and "2028-06" in body and "38000" in body
          and (portal_db.checklist_item(conn, d.get("item_id") or 0) or {}).get("label") == "Debt schedule", body[:300])
    fake = classify.classify("notes.csv", "TIEOUT TEMPLATE something_else v1\nhello there, nothing to see")
    loose = classify.classify("notes.txt", "We talked about TIEOUT TEMPLATE payroll v1 on the phone.")
    check("15c. only a real marker line for a known template counts; anything else is classified the usual way",
          fake.doc_type == "other" and not (loose.doc_type == "payroll" and loose.confidence == "high"))


def test_16_personal_expenses_table_becomes_add_backs():
    from intake import owner_templates
    w = world()
    o, conn, b = w["owner_b"], w["conn"], w["b"]
    y = owner_templates.last_full_year()
    form = {"expenses.0.label": "Owner's truck, personal use", "expenses.0.year": str(y), "expenses.0.amount": "$6,400",
            "expenses.0.why": "Family trips", "expenses.1.label": "Phone for spouse", "expenses.1.year": str(y),
            "expenses.1.amount": "1.2k", "action": "send"}
    r = o.post("/portal/templates/personal_expenses", data=form, follow_redirects=True)
    adj = [x for x in store.adjustments(conn, b["id"]) if x["kind"] == "owner"]
    check("16a. each row becomes an owner-proposed add-back, with '$6,400' and '1.2k' read as 6,400 and 1,200",
          {("Owner's truck, personal use", 6400.0), ("Phone for spouse", 1200.0)} <= {(x["label"], x["amount"]) for x in adj},
          f"{[(x['label'], x['amount']) for x in adj]}")
    page = r.get_data(as_text=True)
    check("16b. the owner lands on Personal expenses and sees them under review, with their explanation",
          "Phone for spouse" in page and "Family trips" in page and "Submitted, under review" in page)
    check("16c. the table is emptied once sent, so each add-back has one home",
          owner_templates.row_count(portal_db.template_draft(conn, b["id"], "personal_expenses")["data"]) == 0)
    again = o.post("/portal/templates/personal_expenses", data=form, follow_redirects=True).get_data(as_text=True)
    check("16d. sending the same expense for the same year again doesn't add it twice",
          len([x for x in store.adjustments(conn, b["id"]) if x["kind"] == "owner"]) == len(adj) and "already on your list" in again)


def test_17_problems_are_shown_and_nothing_is_sent():
    w = world()
    o, conn, b = w["owner_b"], w["conn"], w["b"]
    n_adj = len(store.adjustments(conn, b["id"]))
    r = o.post("/portal/templates/personal_expenses", data={"expenses.0.label": "", "expenses.0.year": "last year",
                                                            "expenses.0.amount": "lots", "action": "send"})
    page = r.get_data(as_text=True)
    check("17a. a row with problems isn't sent: each problem is named in plain words, in a list and next to its cell",
          r.status_code == 422 and "Please fix 3 things" in page and "type a four-digit year" in page
          and "Type a dollar amount" in page and 'aria-invalid="true"' in page and len(store.adjustments(conn, b["id"])) == n_adj)
    from intake import owner_templates
    kept = portal_db.template_draft(conn, b["id"], "personal_expenses")["data"]
    check("17b. what they typed is kept, so nothing is lost", owner_templates.row_count(kept) == 1 and kept["expenses"][0]["amount"] == "lots")
    empty = o.post("/portal/templates/payroll", data={"people.0.role": "", "action": "send"}, follow_redirects=True)
    check("17c. sending an empty table asks for a row", "Add at least one row" in empty.get_data(as_text=True))
    # A real room of its own: room C gets its NDA in test 5.
    d = store.add_client(conn, "Brightline Plumbing LLC", "setup")
    portal_db.create_user(conn, "ownerd@example.com", "Owner D", "owner", auth.hash_password(PW), client_id=d)
    od = _client(w["app"], "ownerd@example.com")
    c_page = od.get("/portal/templates/customer_revenue").get_data(as_text=True)
    od.post("/portal/templates/customer_revenue", data={"customers.0.customer": "Acme", "action": "send"})
    check("17d. before the NDA, a template that becomes a document can't be filled in or sent (the blank Excel can still "
          "be downloaded); personal expenses can, like the Personal expenses form",
          "Not quite yet" in c_page and 'id="sheet"' not in c_page and not portal_db.files(conn, d, include_inactive=True)
          and not portal_db.template_draft(conn, d, "customer_revenue")
          and od.get("/portal/templates/customer_revenue/blank.xlsx").status_code == 200
          and 'id="sheet"' in od.get("/portal/templates/personal_expenses").get_data(as_text=True))
    staff, uid = w["staff"], w["a"]["uid"]
    staff.post(f"/demo/c/{uid}/view-as-client")
    seen = staff.get("/portal/templates/payroll").status_code
    blocked = staff.post("/portal/templates/payroll", data={"people.0.role": "x", "action": "save"}).status_code
    staff.post("/demo/view-as/exit")
    check("17e. staff viewing as the client can see a template but not save or send it", seen == 200 and blocked == 403)


def test_19_template_rows_reach_the_analysis_and_the_buyer_summary():
    # Found in review, Nov 4: the customer template read every amount as $0, which hid the concentration
    # issue and crashed the buyer summary; the payroll template wasn't read at all.
    from datetime import date
    from intake import analysis, owner_templates
    w = world()
    o, staff, conn, b = w["owner_b"], w["staff"], w["conn"], w["b"]
    room = f"/demo/c/{b['uid']}"
    y = owner_templates.get("customer_revenue").years
    o.post("/portal/templates/customer_revenue", data={
        "customers.0.customer": "SYNTHETIC Big Client", "customers.0.kind": "Repeat or contract", f"customers.0.rev_{y[2]}": "900,000",
        "customers.1.customer": "SYNTHETIC Small Client", "customers.1.kind": "One-time", f"customers.1.rev_{y[2]}": "100,000",
        "action": "send"})
    a = analysis.run(conn, b["id"], date.today())
    named = (a["customers"] or {}).get("named", [])
    check("19a. the latest year's revenue is read for each customer, with its share",
          [(n["name"], n["amount"], n["pct"]) for n in named] == [("SYNTHETIC Big Client", 900000, 90.0), ("SYNTHETIC Small Client", 100000, 10.0)], f"{named}")
    check("19b. one customer at 90% raises the concentration issue",
          any("concentration" in i.title.lower() for i in a["issues"]), f"{[i.title for i in a['issues']]}")
    r = staff.get(room + "/summary")
    page = r.get_data(as_text=True)
    check("19c. the buyer summary still loads, with the share and without the name",
          r.status_code == 200 and "90%" in page and "Big Client" not in page, f"{r.status_code}")
    check("19d. so does its Word export", staff.get(room + "/summary.docx").status_code == 200)
    o.post("/portal/templates/payroll", data={
        "people.0.role": "Owner", "people.0.gross": "95,000", "people.1.role": "Crew lead", "people.1.status": "Full-time",
        "people.1.gross": "54,000", "people.2.role": "Mower", "people.2.status": "Seasonal", "people.2.gross": "9,000", "action": "send"})
    a = analysis.run(conn, b["id"], date.today())
    pay = a["payroll"] or {}
    check("19e. payroll: the owner's pay and headcount are read, and the Total row isn't a person",
          (pay.get("owner") or {}).get("pay") == 95000 and pay.get("staff") == 1 and pay.get("seasonal") == 1,
          f"{pay}")


def test_20_a_customer_template_with_only_an_older_year_still_loads_the_summary():
    from datetime import date
    from intake import analysis, owner_templates
    w = world()
    o, staff, conn, b = w["owner_b"], w["staff"], w["conn"], w["b"]
    y = owner_templates.get("customer_revenue").years
    o.post("/portal/templates/customer_revenue", data={"customers.0.customer": "SYNTHETIC Old Client", f"customers.0.rev_{y[0]}": "50,000",
                                                       "action": "send"})
    named = analysis.run(conn, b["id"], date.today())["customers"].get("named", [])
    check("20a. the most recent year with figures is used", [n["amount"] for n in named] == [50000], f"{named}")
    o.post("/portal/templates/customer_revenue", data={"customers.0.customer": "SYNTHETIC Old Client", "action": "send"})
    check("20b. a customer list with no amounts doesn't crash the buyer summary",
          staff.get(f"/demo/c/{b['uid']}/summary").status_code == 200)


def test_21_purge_removes_the_template_rows_too():
    from intake import owner_templates
    w = world()
    o, staff, conn, b = w["owner_b"], w["staff"], w["conn"], w["b"]
    y = owner_templates.get("customer_revenue").years
    o.post("/portal/templates/customer_revenue", data={"customers.0.customer": "SYNTHETIC Purged Client", f"customers.0.rev_{y[2]}": "1,000",
                                                       "action": "send"})
    fid = portal_db.template_draft(conn, b["id"], "customer_revenue")["sent_file_id"]
    staff.post(f"/demo/c/{b['uid']}/files/{fid}/purge", data={"confirm": "PURGE"})
    check("21. purging the file a template made also deletes the rows it came from",
          "Purged Client" not in o.get("/portal/templates/customer_revenue").get_data(as_text=True)
          and "Purged Client" not in str(portal_db.template_draft(conn, b["id"], "customer_revenue")["data"]))


def test_22_money_that_is_not_a_finite_number_is_refused():
    from intake import owner_templates
    w = world()
    o, conn, b = w["owner_b"], w["conn"], w["b"]
    bad = []
    for v in ("nan", "inf", "-inf", "1e400"):
        try:
            owner_templates.parse_money(v)
            bad.append(v)
        except owner_templates.Bad:
            pass
        try:
            owner_templates.parse_number(v)
            bad.append(v)
        except owner_templates.Bad:
            pass
    check("22a. nan and inf aren't dollar amounts or numbers", not bad, f"{bad}")
    r = o.post("/portal/templates/personal_expenses", data={"expenses.0.label": "SYNTHETIC nan", "expenses.0.year": "2025",
                                                            "expenses.0.amount": "inf", "action": "send"})
    check("22b. sending one shows the problem and adds nothing",
          r.status_code == 422 and not [x for x in store.adjustments(conn, b["id"]) if x["label"] == "SYNTHETIC nan"], f"{r.status_code}")


def test_18_values_owners_type_are_read_forgivingly():
    from intake.owner_templates import Bad, parse_money, parse_month, parse_year
    money = {"$84,000": 84000, "84000": 84000, "84k": 84000, "1.2M": 1200000, "(500)": -500, "24.50": 24.5}
    months = {"2028-06": "2028-06", "6/2028": "2028-06", "06/28": "2028-06", "June 2028": "2028-06", "jun '28": "2028-06"}
    wrong = []
    for s, v in money.items():
        if parse_money(s) != v:
            wrong.append(s)
    for s, v in months.items():
        if parse_month(s) != v:
            wrong.append(s)
    refused = 0
    for f, s in ((parse_money, "lots"), (parse_month, "13/2028"), (parse_month, "soon"), (parse_year, "24"), (parse_year, "last year")):
        try:
            f(s)
        except Bad:
            refused += 1
    check("18a. money and months are read the many ways people type them", not wrong, f"{wrong}")
    check("18b. things that can't be read are refused, not guessed", refused == 5, refused)


ALL = [test_1_permission_matrix, test_2_a_route_without_a_declaration_is_refused_and_caught,
       test_3_owner_pages_leak_nothing_internal, test_4_release_unrelease, test_5_uploads, test_6_invites,
       test_7_login_rate_limit_and_cookie_flags, test_8_csrf_required_on_every_form, test_9_view_as_client,
       test_10_create_staff_command, test_11_sign_out_is_visible_everywhere_you_are_signed_in,
       test_12_templates_tab_and_blank_excel, test_13_excel_round_trip_fills_the_table_without_sending,
       test_14_sending_a_template_makes_a_classified_document_on_the_checklist,
       test_15_payroll_and_debts_are_recognized_and_filed, test_16_personal_expenses_table_becomes_add_backs,
       test_17_problems_are_shown_and_nothing_is_sent, test_18_values_owners_type_are_read_forgivingly,
       test_19_template_rows_reach_the_analysis_and_the_buyer_summary,
       test_20_a_customer_template_with_only_an_older_year_still_loads_the_summary,
       test_21_purge_removes_the_template_rows_too, test_22_money_that_is_not_a_finite_number_is_refused]

if __name__ == "__main__":
    print("Client portal - tests\n")
    for fn in ALL:
        try:
            fn()
        except AssertionError:
            pass
        except unittest.SkipTest as e:
            print(f"SKIP  {fn.__name__}: {e}")
    total = len(passed) + len(failures)
    print(f"\n{len(passed)} of {total} passed" + ("" if not failures else "\nFAILED: " + "; ".join(failures)))
    raise SystemExit(1 if failures else 0)
