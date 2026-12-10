"""The Tieout website: the public landing page (/) and the data room (/demo, hosted in DEMO_MODE).

Pages for each business (the tabs across the top), in the order the work happens:
  About          facts the owner tells us (industry, year founded, why they're selling)
  Files          upload, see what's missing, see every file
  Numbers        revenue and profit, checked against the tax return and the bank
  Add-backs      costs a buyer adds back to profit; a person accepts or rejects each one
  Issues         what a buyer will worry about, and how to fix it before listing
  Value          a realistic price range from published sale multiples
  Buyer summary  the blind 2-page briefing, downloadable as Word
"""
from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import closing
from time import monotonic

import click
import re
from datetime import date

from flask import (Flask, Response, abort, flash, g, redirect, render_template, request, session,
                   url_for)
from markupsafe import Markup, escape
from werkzeug.local import LocalProxy

from pathlib import Path

from flask_login import current_user

from . import (account_web, accounts, agent_router, agent_tools, ai_assist, ai_reconcile, staff_ops, analysis, assets, auth, briefing,
               config, demo, economics, exhibit, inquiries, notify, pipeline,
               portal, portal_db, prospects, report, requests_owner, sample, scorecard, staff_portal, store, tieout, uploads)
from .auth import access
from .classify import DOC_TYPES
from .valuation import INDUSTRY_CHOICES, TIEOUT_FEE

ISSUE_STATUSES = {"open": "Open", "fixing": "Owner fixing", "resolved": "Resolved", "accepted": "Accepted as is"}
REDACTION_WORDS = {"ssn": "SSN", "ein": "EIN", "card": "card", "routing": "routing",
                   "account": "account", "long_number": "long number"}
# How access-log actions read in the activity table on 2 Documents (client.html). Any action
# not listed falls back to its own name, capitalized. Defect 5 (build note 2026-09-30): the
# template used this table before web.py defined it, so the Documents page crashed with a 500.
ACTION_LABELS = {"upload": "Uploaded", "view list": "Opened documents", "view file": "Viewed document",
                 "relabel": "Re-filed document", "create client": "Created room",
                 "edit business facts": "Edited business overview", "edit engagement": "Edited engagement",
                 "add add-back": "Added add-back", "log time": "Logged time",
                 "export buyer summary": "Exported buyer summary", "export owner report": "Exported Sell-Ready Report",
                 "score against answer key": "Scored against answer key", "search": "Searched",
                 "export activity log": "Exported activity log", "view overview": "Opened overview",
                 "upload refused (demo)": "Upload refused (demo)", "export index": "Exported document index",
                 "run AI analysis": "Ran AI analysis", "AI analysis failed": "AI analysis failed"}
TABS = [("about", "About"), ("client_page", "Files"), ("numbers", "Numbers"), ("addbacks", "Add-backs"),
        ("issues", "Issues"), ("value", "Value"), ("summary", "Buyer summary")]

# The data-room index down the left side: (page, index number, name)
SECTIONS = [("ai_reconciliation", "AI", "AI reconciliation"), ("ai_analysis", "AI", "AI analysis"),
            ("about", "1", "Business overview"), ("client_page", "2", "Documents"),
            ("numbers", "3", "Financial tie-out"), ("addbacks", "4", "Add-backs & SDE"),
            ("issues", "5", "Diligence issues"), ("value", "6", "Valuation"), ("summary", "7", "Buyer summary"),
            ("requests", "8", "Requests to owner"), ("owner_report", "9", "Owner report")]
# Team-only pages under "Room" in the index
ROOM_PAGES = [("client_admin", "Client portal"), ("checklist_admin", "Owner checklist"), ("releases_admin", "Releases"),
              ("activity", "Activity log"), ("time", "Time & economics"), ("score", "Test scorecard")]
# Pages outside the numbered index: (endpoint, title) for breadcrumbs and headings
OTHER_PAGES = {"overview": "Overview", "search": "Search"}
# Folders under 2 Documents: (index, name, document types that go in it)
FOLDERS = [("2.1", "Financial statements", ("pnl", "balance_sheet", "debt_schedule")), ("2.2", "Tax returns", ("tax_return",)),
           ("2.3", "Bank statements", ("bank_statement",)), ("2.4", "Customers", ("customer_list",)),
           ("2.5", "Payroll & HR", ("payroll",)), ("2.6", "Real estate", ("lease",)),
           ("2.7", "Material contracts", ("contract",)), ("2.8", "Needs review", ("other",))]
# AI analysis (ai_analysis view). gunicorn ends a request at 120 s (render*.yaml). The routine model starts no
# new call after AGENT_BUDGET seconds, and every model call is cut off at AGENT_CALL_TIMEOUT seconds of wall-clock
# time (agent_router.Deadline), so the run ends by 30 + 30 (one last routine call) + 30 (Claude) = 90 s, leaving 30 s for
# the tools and the page. 45 s left only 15 s, and an over-long request takes the whole site down (Dec 3 outage).
AGENT_BUDGET, AGENT_CALL_TIMEOUT = 30, 30
RECON_TIMEOUT = 240           # seconds for the AI reconciliation's Claude call, run off the request thread

FILE_BADGES = {"pdf": "pdf", "xlsx": "xls", "xlsm": "xls", "xls": "xls", "csv": "csv", "docx": "doc", "doc": "doc",
               "txt": "txt", "md": "txt", "jpg": "img", "jpeg": "img", "png": "img", "heic": "img"}


def create_app(db_path=None, settings: config.Settings | None = None) -> Flask:
    """db_path / settings are for tests; normally everything comes from env vars (config.py)."""
    cfg = settings or config.load()
    # static_folder=None: nothing on disk is ever served directly. Uploaded originals are only
    # readable through the auth-checked download routes.
    app = Flask(__name__, static_folder=None)
    app.secret_key = cfg.secret_key
    app.wsgi_app = auth.one_request_at_a_time(app.wsgi_app)
    app.config.update(
        MAX_CONTENT_LENGTH=60 * 1024 * 1024,           # 60 MB per upload batch (25 MB per file, uploads.py)
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=cfg.secure_cookies, REMEMBER_COOKIE_SECURE=cfg.secure_cookies,
        REMEMBER_COOKIE_HTTPONLY=True, CSRF_ENABLED=True)
    db_path = Path(db_path or os.environ.get("INTAKE_DB") or cfg.data_dir / "intake.db")
    with closing(store.connect(db_path)) as initial:
        if cfg.demo_mode:
            demo.seed_portal(initial, cfg.data_dir, cfg.demo_staff_password, cfg.demo_owner_password)

    def request_connection():
        if "room_db" not in g:
            # Keep a contended write below the host's five-second health-check deadline.
            db = sqlite3.connect(db_path, timeout=2)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            g.room_db = db
        return g.room_db

    conn = LocalProxy(request_connection)
    notify.configure(cfg)
    app.url_map.converters["room"] = auth.room_converter(conn)
    auth.init_login(app, conn)
    limiter = auth.RateLimiter(conn)
    app.before_request(auth.check_csrf)
    app.before_request(auth.expire_sessions)
    app.before_request(lambda: auth.enforce(conn))
    app.after_request(auth.inject_csrf)

    @app.teardown_appcontext
    def close_room_db(exc):
        db = g.pop("room_db", None)
        if db is not None:
            if isinstance(exc, sqlite3.OperationalError):
                app.logger.error("sqlite request failed: %s", getattr(exc, "sqlite_errorname", "unknown"))
            db.close()  # SQLite rolls back unfinished work and releases open cursors.

    @app.after_request
    def security_headers(response):
        # Secure links carry a token in the URL: it must not reach another site through the Referer header.
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response
    leads = inquiries.Store(cfg.database_url, db_path.parent)
    app.config["TIEOUT"] = cfg
    app.config["DB_PATH"] = str(db_path)

    # ---------- little display helpers used by the templates ----------
    @app.template_filter("hidden")
    def hidden(counts: dict) -> str:
        if not counts:
            return "-"
        return ", ".join(f"{n} {REDACTION_WORDS[k]}{'s' if n > 1 else ''}" for k, n in counts.items())

    @app.template_filter("marked")
    def marked(text: str):
        """Escape the text, then highlight the [SSN HIDDEN]-style markers."""
        safe = str(escape(text))
        return Markup(re.sub(r"\[(?:SSN|EIN|CARD|ROUTING|ACCOUNT|NUMBER)[^\]]*\]",
                             lambda m: f"<mark>{m.group(0)}</mark>", safe))

    @app.template_filter("hl")
    def hl(text: str, q: str):
        """Escape a search snippet, then highlight every case-insensitive match of q."""
        safe = str(escape(text))
        if not q:
            return Markup(safe)
        return Markup(re.sub(re.escape(str(escape(q))), lambda m: f"<mark>{m.group(0)}</mark>", safe, flags=re.I))

    @app.template_filter("ago")
    def ago(ts: str) -> str:
        """'2026-10-01T14:03:00+00:00' -> '3 min ago' / '2 h ago' / 'Sep 29'."""
        from datetime import datetime, timezone
        try:
            t = datetime.fromisoformat(ts)
        except (TypeError, ValueError):
            return ts or ""
        secs = (datetime.now(timezone.utc) - t).total_seconds()
        if secs < 60:
            return "just now"
        if secs < 3600:
            return f"{int(secs // 60)} min ago"
        if secs < 86400:
            return f"{int(secs // 3600)} h ago"
        return t.strftime("%b %d").replace(" 0", " ")

    @app.template_filter("initials")
    def initials(name: str) -> str:
        return "".join(w[0] for w in (name or "?").split()[:2]).upper()

    @app.template_filter("period")
    def period(d: dict) -> str:
        if d["months"]:
            return ", ".join(date(int(m[:4]), int(m[5:]), 1).strftime("%b %Y") for m in d["months"])
        if d["years"]:
            return ", ".join(str(y) for y in d["years"])
        if d.get("lease_end"):
            return "ends " + date.fromisoformat(d["lease_end"]).strftime("%b %Y")
        return "-"

    @app.template_filter("ft")
    def ft(name: str):
        """Little coloured file-type badge (PDF / XLS / DOC ...) like a data-room index."""
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        kind = FILE_BADGES.get(ext, "other")
        return Markup(f'<span class="ft {kind}">{escape((ext or "file")[:4].upper())}</span>')

    @app.template_filter("watermark")
    def watermark(who: str):
        """Diagonal 'CONFIDENTIAL - name - time' watermark for the document viewer, as an SVG background."""
        from datetime import datetime
        from urllib.parse import quote
        text = escape(f"CONFIDENTIAL · {who} · {datetime.now():%Y-%m-%d %H:%M}")
        svg = ("<svg xmlns='http://www.w3.org/2000/svg' width='420' height='260'>"
               "<text x='20' y='170' transform='rotate(-28 210 130)' font-family='Segoe UI, Arial' font-size='15' "
               f"fill='#1d5fae' fill-opacity='0.10'>{text}</text></svg>")
        return Markup(f"background-image:url('data:image/svg+xml;utf8,{quote(svg)}')")

    @app.template_filter("money")
    def money(v) -> str:
        if v is None:
            return "-"
        return f"-${-v:,.0f}" if v < 0 else f"${v:,.0f}"

    @app.template_filter("pct")
    def pct(v, signed=False) -> str:
        return "-" if v is None else (f"{v:+.0%}" if signed else f"{v:.0%}")

    def who() -> str | None:
        # The signed-in person: stamped on every log entry and watermark.
        return auth.display_name()

    @app.context_processor
    def globals_():
        routine_provider = config.routine_disclosure_provider(cfg)
        return {"who": who(), "accounts_open": config.accounts_open(cfg), "doc_types": DOC_TYPES, "ai_on": ai_assist.available(), "tabs": TABS,
                "sections": SECTIONS, "folders": FOLDERS, "folder": request.args.get("folder"),
                "room_pages": ROOM_PAGES, "tasks": economics.TASKS, "issue_statuses": ISSUE_STATUSES,
                "request_statuses": requests_owner.STATUSES,
                "section_of": lambda ep: next((x for x in SECTIONS if x[0] == ep), None)
                or next(((e, "", l) for e, l in ROOM_PAGES if e == ep), None)
                or ((ep, "", OTHER_PAGES[ep]) if ep in OTHER_PAGES else SECTIONS[1]),
                "rooms": store.clients(conn) if current_user.is_authenticated and current_user.is_staff else [],
                "industries": INDUSTRY_CHOICES, "fee_pct": TIEOUT_FEE, "action_labels": ACTION_LABELS,
                "demo_mode": cfg.demo_mode, "is_practice_room": store.is_practice_room,
                "uploads_on": not cfg.demo_mode or cfg.demo_allow_uploads,
                "routine_provider": routine_provider,
                "routine_real_uploads_enabled": bool(routine_provider),
                "csrf_token": auth.csrf_token, "me": current_user}

    def as_of_date() -> date:
        raw = request.args.get("as_of", "")
        try:
            d = date.fromisoformat(raw)
            session["as_of"] = raw
            return d
        except ValueError:
            try:
                return date.fromisoformat(session.get("as_of", ""))
            except ValueError:
                # The demo company's answer key is written for one date; keep the checklist
                # from drifting as real months pass.
                return demo.as_of() if cfg.demo_mode else date.today()

    def load(cid: int):
        """Common start for every business page: check it exists and someone's signed in."""
        c = store.client(conn, cid) or abort(404)
        return c

    def page(template: str, cid: int, active: str, **extra):
        c = load(cid)
        a = extra.pop("a", None) or analysis.run(conn, cid, as_of_date())
        return render_template(template, c=c, a=a, active=active, as_of=a["as_of"], **extra)

    def need_name():
        # Kept so the room views read the same; signing in is now enforced by @access before any view runs.
        return None

    # ---------- home ----------
    @app.get("/demo")
    @access("staff")
    def home():
        return render_template("home.html", clients=store.clients(conn))

    @app.post("/demo/clients")
    @access("staff")
    def new_client():
        if (r := need_name()):
            return r
        name = request.form.get("name", "").strip()
        if not name:
            flash("Give the business a name.")
            return redirect(url_for("home"))
        if cfg.demo_mode and "synthetic" not in name.lower():
            flash("This is the public demo: only practice rooms with SYNTHETIC in the name can be created. "
                  "Real owner rooms run on our own computers, after an NDA.")
            return redirect(url_for("home"))
        if cfg.deployment == "staging" and "synthetic" not in name.lower():
            flash("This is the staging server: only rooms with SYNTHETIC in the name can be created.")
            return redirect(url_for("home"))
        cid = store.add_client(conn, name, who())
        return redirect(url_for("about", cid=cid))

    # ---------- About ----------
    @app.route("/demo/c/<room:cid>/about", methods=["GET", "POST"])
    @access("staff")
    def about(cid):
        load(cid)
        if (r := need_name()):
            return r
        if request.method == "POST":
            if request.form.get("form") == "rename":
                try:
                    store.rename_practice_room(conn, cid, request.form.get("name", "").strip(), who())
                except ValueError as exc:
                    flash(str(exc))
                return redirect(url_for("about", cid=cid))
            if request.form.get("form") == "engagement":
                raw = request.form.get("fee", "").replace(",", "").replace("$", "").strip()
                store.save_engagement(conn, cid, who(), request.form.get("nda_signed_on"),
                                      request.form.get("nda_signer", "").strip(), request.form.get("letter_signed_on"),
                                      float(raw) if re.fullmatch(r"\d+(?:\.\d+)?", raw) else None)
                flash("Saved the engagement details.")
            else:
                store.save_profile(conn, cid, who(), **request.form)
                flash("Saved the business facts.")
            return redirect(url_for("about", cid=cid))
        return page("about.html", cid, "about")

    # ---------- Overview (room dashboard) ----------
    @app.get("/demo/c/<room:cid>/overview")
    @access("staff")
    def overview(cid):
        load(cid)
        if (r := need_name()):
            return r
        a = analysis.run(conn, cid, as_of_date())
        waiting, unanswered = staff_portal.owner_threads(conn, cid)
        return page("overview.html", cid, "overview", log=store.access_log(conn, cid, limit=8),
                    a=a, attention=needs_attention(cid, a, unanswered), waiting=waiting)

    def needs_attention(cid: int, a: dict, unanswered: list[dict]) -> list[dict]:
        """What a staff member should do next in this room, derived from records that already exist
        (owner messages, checklist statuses, documents, issues, requests, add-backs). Nothing is stored."""
        out = []

        def add(tone, title, why, href, action):
            out.append({"tone": tone, "title": title, "why": why, "href": href, "action": action})

        for r in unanswered:
            add("warn", f"The owner replied: {r.get('client_text') or r.get('text') or r['key']}",
                f"{r['last']['author']} wrote on {r['last']['created_at'][:10]}; nobody has answered them yet.",
                url_for("requests", cid=cid), "Reply in Requests")
        uploaded = [i for i in portal_db.checklist(conn, cid) if i["status"] == "uploaded"]
        if uploaded:
            add("warn", f"{len(uploaded)} checklist item{'s' if len(uploaded) != 1 else ''} with new owner uploads",
                "Check each file, then mark the item received or ask for a replacement: "
                + ", ".join(i["label"] for i in uploaded[:3]) + ("…" if len(uploaded) > 3 else "."),
                url_for("checklist_admin", cid=cid), "Open checklist")
        for i in [i for i in a["issues"] if i.severity == "high" and i.status not in ("resolved", "accepted")]:
            add("bad", i.title, i.detail, url_for("issues", cid=cid), "Open issue")
        review = [d for d in a["docs"] if d["needs_human"]]
        if review:
            reasons = sorted({(d["human_reason"] or "unclear").rstrip(".") for d in review})
            add("warn", f"{len(review)} document{'s need' if len(review) != 1 else ' needs'} review",
                "Filed automatically but flagged: " + "; ".join(reasons[:2]) + ".",
                url_for("client_page", cid=cid, status="review"), "Review documents")
        missing = [i for i in a["items"] if not i.have]
        if missing:
            add("warn", f"{len(missing)} required document{'s' if len(missing) != 1 else ''} not received",
                ", ".join(i.label for i in missing[:3]) + ("…" if len(missing) > 3 else "."),
                url_for("client_page", cid=cid, checklist=1) + "#required", "See checklist")
        unsent = [r for r in a["requests"] if r["status"] == "open" and not r.get("sent_at")]
        if unsent:
            add("info", f"{len(unsent)} request{'s' if len(unsent) != 1 else ''} not yet sent to the owner",
                "Drafted from missing documents, flagged files and open issues.",
                url_for("requests", cid=cid), "Open requests")
        if a["unresolved_overlaps"]:
            n = len(a["unresolved_overlaps"])
            add("bad", f"{n} possible add-back overlap{'s' if n != 1 else ''} to resolve",
                "Two records may be one expense. Both can't count until someone decides.",
                url_for("addbacks", cid=cid) + "#overlaps", "Resolve overlaps")
        if a["held"]:
            n = len(a["held"])
            add("bad", f"{n} accepted add-back{'s' if n != 1 else ''} left out of earnings",
                "Accepted earlier, but missing a supporting document, a basis or an overlap decision.",
                url_for("addbacks", cid=cid), "Check add-backs")
        if a["pending"]:
            add("info", f"{a['pending']} add-back{'s' if a['pending'] != 1 else ''} waiting for a decision",
                "Accept or reject each one before SDE is final.", url_for("addbacks", cid=cid), "Decide add-backs")
        return out

    # ---------- Activity log (audit trail) ----------
    def _activity(cid):
        rows = store.access_log(conn, cid, limit=2000)
        f_who, f_act, f_q = request.args.get("who", ""), request.args.get("action", ""), request.args.get("q", "").strip().lower()
        shown = [x for x in rows if (not f_who or x["who"] == f_who) and (not f_act or x["action"] == f_act)
                 and (not f_q or f_q in " ".join(str(x.get(k) or "") for k in ("detail", "original_name", "who", "action")).lower())]
        return rows, shown, dict(who=f_who, action=f_act, q=request.args.get("q", ""))

    @app.get("/demo/c/<room:cid>/activity")
    @access("staff")
    def activity(cid):
        load(cid)
        if (r := need_name()):
            return r
        rows, shown, filters = _activity(cid)
        return page("activity.html", cid, "activity", rows=shown, total=len(rows), filters=filters,
                    people=sorted({x["who"] for x in rows}), actions=sorted({x["action"] for x in rows}))

    @app.get("/demo/c/<room:cid>/activity.csv")
    @access("staff")
    def activity_csv(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        import csv
        import io
        _, shown, _ = _activity(cid)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["time_utc", "user", "action", "document", "detail"])
        for x in shown:
            w.writerow([x["at"], x["who"], x["action"], x.get("original_name") or "", x["detail"] or ""])
        store.log(conn, who(), "export activity log", cid, detail=f"{len(shown)} events")
        slug = re.sub(r"[^A-Za-z0-9]+", "_", c["name"]).strip("_")
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="Activity_{slug}.csv"'})

    # ---------- Search (document names and redacted text) ----------
    @app.get("/demo/c/<room:cid>/search")
    @access("staff")
    def search(cid):
        load(cid)
        if (r := need_name()):
            return r
        q = request.args.get("q", "").strip()[:100]
        hits = []
        if q:
            store.log(conn, who(), "search", cid, detail=q)
            needle = q.lower()
            for d in store.documents(conn, cid):
                text = d["redacted_text"] or ""
                in_name = needle in d["original_name"].lower()
                spots = [m.start() for m in re.finditer(re.escape(needle), text.lower())]
                if not (in_name or spots):
                    continue
                snippets = []
                for at in spots[:3]:
                    lo, hi = max(0, at - 70), min(len(text), at + len(q) + 70)
                    snippets.append(("…" if lo else "") + text[lo:hi].replace("\n", " ") + ("…" if hi < len(text) else ""))
                hits.append(dict(doc=d, in_name=in_name, count=len(spots), snippets=snippets))
            hits.sort(key=lambda h: (not h["in_name"], -h["count"]))
        return page("search.html", cid, "search", q=q, hits=hits)

    # ---------- Files ----------
    @app.get("/demo/c/<room:cid>")
    @access("staff")
    def client_page(cid):
        load(cid)
        if (r := need_name()):
            return r
        store.log(conn, who(), "view list", cid)
        return page("client.html", cid, "client_page", log=store.access_log(conn, cid))

    @app.post("/demo/c/<room:cid>/upload")
    @access("staff")
    def upload(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        # Public demo: never accept a real owner's documents. Uploads are off entirely unless
        # DEMO_ALLOW_UPLOADS is set, and even then only into SYNTHETIC rooms.
        if cfg.demo_mode and (not c["is_synthetic"] or not cfg.demo_allow_uploads):
            store.log(conn, who(), "upload refused (demo)", cid)
            flash("Uploads are switched off on the public demo. Its documents are a made-up company's; "
                  "real owner files are only handled on our own computers, after an NDA.")
            return redirect(url_for("client_page", cid=cid))
        if not c["is_synthetic"] and not config.real_uploads_open(cfg):
            store.log(conn, who(), "upload refused (not open for real records)", cid)
            flash("This server isn't open for real records yet, so only SYNTHETIC rooms take uploads.")
            return redirect(url_for("client_page", cid=cid))
        # Open risk #3: no real owner data before a signed NDA. Practice rooms are exempt.
        if not c["is_synthetic"] and not store.engagement(conn, cid).get("nda_signed_on"):
            flash("Record the signed NDA on 1 Business overview before uploading a real owner's documents.")
            return redirect(url_for("about", cid=cid))
        files = [f for f in request.files.getlist("files") if f and f.filename]
        if not files:
            flash("No files were picked.")
            return redirect(url_for("client_page", cid=cid))
        hidden_total, unsure = 0, 0
        for f in files:
            name = os.path.basename(f.filename.replace("\\", "/"))
            doc_id = pipeline.process(conn, cid, name, f.read(), who())
            d = store.document(conn, doc_id)
            hidden_total += sum(d["redactions"].values())
            unsure += d["needs_human"]
        msg = f"Read {len(files)} file{'s' if len(files) > 1 else ''}. Hid {hidden_total} sensitive number{'s' if hidden_total != 1 else ''}."
        if unsure:
            msg += f" {unsure} need{'s' if unsure == 1 else ''} a person to look at."
        flash(msg)
        return redirect(url_for("client_page", cid=cid))

    @app.get("/demo/c/<room:cid>/doc/<int:doc_id>")
    @access("staff")
    def doc_page(cid, doc_id):
        c = load(cid)
        d = store.document(conn, doc_id)
        if not d or d["client_id"] != cid:
            abort(404)
        if (r := need_name()):
            return r
        store.log(conn, who(), "view file", cid, doc_id)
        a = analysis.run(conn, cid, as_of_date())
        fx = next((f for f in FOLDERS if d["doc_type"] in f[2]), FOLDERS[-1])
        live = [x for x in a["docs"] if x["doc_type"] in fx[2]]
        pos = next((i for i, x in enumerate(live, 1) if x["id"] == d["id"]), 0)
        prev_doc = live[pos - 2] if pos > 1 else None
        next_doc = live[pos] if 0 < pos < len(live) else None
        doc_log = [x for x in store.access_log(conn, cid, limit=1000) if x["document_id"] == doc_id][:25]
        # Is an original file kept for this document? Only owner uploads keep one, and only until purged.
        of = portal_db.file(conn, d["owner_file_id"]) if d.get("owner_file_id") else None
        original = {"kept": bool(of and of["stored_path"]), "owner_upload": bool(of),
                    "fid": of["id"] if of else None}
        # Keep the document register's place using a small, local-only parameter contract.
        # Folder classification and previous/next still come from this room's actual records.
        index = request.args.get("index", fx[0])
        if index not in {"all", *(f[0] for f in FOLDERS)}:
            index = fx[0]
        viewer_params = {"index": index}
        if q := request.args.get("q", "").strip():
            viewer_params["q"] = q
        if request.args.get("status") in ("filed", "review", "duplicate"):
            viewer_params["status"] = request.args["status"]
        index_url = url_for("client_page", cid=cid, folder=index if index != "all" else None,
                            **{k: v for k, v in viewer_params.items() if k != "index"})
        return render_template("doc.html", c=c, d=d, a=a, active="client_page", as_of=a["as_of"],
                               fx=fx, index=f"{fx[0]}.{pos}", pos=pos, total=len(live),
                               prev_doc=prev_doc, next_doc=next_doc, doc_log=doc_log, original=original,
                               index_url=index_url, viewer_params=viewer_params)

    @app.post("/demo/c/<room:cid>/doc/<int:doc_id>/label")
    @access("staff")
    def relabel(cid, doc_id):
        d = store.document(conn, doc_id)
        if not d or d["client_id"] != cid or not who():
            abort(404)
        doc_type = request.form.get("doc_type")
        if doc_type not in DOC_TYPES:
            abort(400)
        years = [int(y) for y in re.findall(r"20\d{2}", request.form.get("years", ""))]
        months = re.findall(r"20\d{2}-\d{2}", request.form.get("months", ""))
        store.relabel(conn, doc_id, doc_type, years, months, who())
        flash(f"Saved: {d['original_name']} is now marked as {DOC_TYPES[doc_type].lower()}.")
        return redirect(request.form.get("next") or url_for("client_page", cid=cid))

    # ---------- AI reconciliation ----------
    # The Claude call can take minutes. Run inside the request, it held the server's only worker past gunicorn's
    # 120 s timeout, the worker was killed and the whole site answered 502 (Render logs, Dec 3: WORKER TIMEOUT).
    # So it runs in a background thread on documents already read from the database, and the page polls.
    recon_jobs: dict = {}
    recon_lock = threading.Lock()

    @app.route("/demo/c/<room:cid>/ai", methods=["GET", "POST"])
    @access("staff")
    def ai_reconciliation(cid):
        """Claude reads the room's documents and ties them out, with a citation on every figure."""
        if request.method == "POST" and ai_assist.available():
            docs = store.documents(conn, cid)        # read here, on the request's connection; the thread touches no database
            with recon_lock:
                job = recon_jobs.get(cid)
                if not (job and job["state"] == "running"):
                    job = recon_jobs[cid] = {"state": "running", "recon": None, "started": monotonic()}

                    def work(job=job, docs=docs):
                        try:
                            result = ai_reconcile.reconcile(docs, client=ai_reconcile.client(timeout=RECON_TIMEOUT))
                        except Exception as exc:      # noqa: BLE001  shown on the page, never fatal to the site
                            result = {"rows": [], "bank": [], "issues": [], "note": f"Claude call failed ({type(exc).__name__})"}
                        with recon_lock:
                            job.update(state="done", recon=result)
                    threading.Thread(target=work, name="ai-reconcile", daemon=True).start()
            return redirect(url_for("ai_reconciliation", cid=cid))
        with recon_lock:
            job = dict(recon_jobs.get(cid) or {})
        if job.get("state") == "running" and monotonic() - job["started"] > RECON_TIMEOUT + 30:
            job = {"state": "done", "recon": {"rows": [], "bank": [], "issues": [], "note": "Claude took too long to answer. Try again."}}
        return page("ai_reconcile.html", cid, "ai_reconciliation", recon=job.get("recon"),
                    running=job.get("state") == "running")

    # ---------- AI analysis: the hybrid agent on this room's records ----------
    @app.route("/demo/c/<room:cid>/ai-analysis", methods=["GET", "POST"])
    @access("staff")
    def ai_analysis(cid):
        """Run the hybrid agent on this room: the open-weight model calls the tie-out tools
        over the room's own records, Claude writes the synthesis, and the page shows every
        step. Practice rooms only (store.is_practice_room): the privacy page and engagement
        terms don't yet cover sending a real seller's figures to the open-weight model's host."""
        c = load(cid)
        if not store.is_practice_room(c):
            if request.method == "POST":
                abort(403)          # the real gate: refused before any model client is built
            return page("ai_analysis.html", cid, "ai_analysis", models=None, gap=None)
        try:
            routine, strong = agent_router.from_env(timeout=AGENT_CALL_TIMEOUT)
            gap = None
        except RuntimeError as exc:
            routine, strong, gap = None, None, str(exc)
        models = {"routine": agent_router.describe_model(routine) if routine else None,
                  "strong": agent_router.describe_model(strong) if strong else None}
        if request.method == "GET" or gap:      # a gap shows on the page; no status above 499 (test_portal matrix)
            return page("ai_analysis.html", cid, "ai_analysis", models=models, gap=gap)

        mode = "baseline" if request.form.get("mode") == "baseline" or strong is None else "hybrid"
        sess = agent_tools.Session(conn, cid, as_of_date())
        try:
            result = agent_router.AgentRouter(
                sess, agent_router.Deadline(routine, AGENT_CALL_TIMEOUT),
                strong_model=agent_router.Deadline(strong, AGENT_CALL_TIMEOUT) if mode == "hybrid" else None,
                max_steps=8,
            ).run(agent_router.DEFAULT_SELFTEST_TASK, time_budget=AGENT_BUDGET)
        except Exception as exc:          # a bad key, a timeout, an out-of-credit host: say so, keep the page
            app.logger.exception("AI analysis failed")
            error = {"type": type(exc).__name__, "message": str(exc)[:300]}
            store.log(conn, who(), "AI analysis failed", cid, detail=f"{mode}: {error['type']}: {error['message'][:160]}")
            return page("ai_analysis.html", cid, "ai_analysis", models=models, gap=None, mode=mode, error=error)

        a = sess.bundle()
        figures = agent_router.check_figures(result)
        names = briefing.names_in_text(result.final_text or "", a, c)
        tools_used = result.tool_calls_made()
        store.log(conn, who(), "run AI analysis", cid, detail=(
            f"{mode} ({models['routine']}" + (f" + {models['strong']}" if mode == "hybrid" else "") + "); "
            f"stopped: {result.stopped}; {len(result.steps)} steps in {result.elapsed:.0f}s; "
            f"tools: {', '.join(tools_used) or 'none'}; "
            f"dollar figures matched {figures['matched']}/{figures['checked']}; names flagged: {len(names)}"))
        return page("ai_analysis.html", cid, "ai_analysis", a=a, models=models, gap=None, mode=mode,
                    run=result, figures=figures, names=names, tools_used=tools_used)

    # ---------- Numbers ----------
    @app.get("/demo/c/<room:cid>/numbers")
    @access("staff")
    def numbers(cid):
        load(cid)
        if (r := need_name()):
            return r
        return page("numbers.html", cid, "numbers",
                    tol={"dollars": tieout.TIE_DOLLARS, "pct": tieout.TIE_PCT, "bank": tieout.BANK_OK_PCT})

    # ---------- Add-backs ----------
    @app.get("/demo/c/<room:cid>/addbacks")
    @access("staff")
    def addbacks(cid):
        load(cid)
        if (r := need_name()):
            return r
        return page("addbacks.html", cid, "addbacks")

    @app.post("/demo/c/<room:cid>/addbacks/<int:aid>")
    @access("staff")
    def decide(cid, aid):
        load(cid)
        if (r := need_name()):
            return r
        status = request.form.get("status")
        if status not in ("accepted", "rejected", "proposed"):
            abort(400)
        raw = request.form.get("amount", "").replace(",", "").replace("$", "").strip()
        amount = float(raw) if re.fullmatch(r"-?\d+(?:\.\d+)?", raw) else None
        next((x for x in store.adjustments(conn, cid) if x["id"] == aid), None) or abort(404)
        raw_doc = (request.form.get("evidence_doc_id") or "").strip()
        try:
            store.decide_adjustment(conn, aid, status, who(), amount, request.form.get("note") or None,
                                    evidence_doc_id=int(raw_doc) if raw_doc.isdigit() else None,
                                    evidence_excerpt=(request.form.get("evidence_excerpt") or "").strip()[:500] or None,
                                    basis=(request.form.get("basis") or "").strip()[:500] or None)
        except store.AdjustmentBlocked as exc:
            flash("Not accepted. " + " ".join(exc.problems))
        return redirect(url_for("addbacks", cid=cid) + f"#a{aid}")

    @app.post("/demo/c/<room:cid>/addbacks/overlaps")
    @access("staff")
    def resolve_overlap(cid):
        load(cid)
        f = request.form
        choice = f.get("resolution") or ""
        kept = int(choice[5:]) if re.fullmatch(r"keep:\d+", choice) else None
        try:
            store.resolve_overlap(conn, cid, f.get("a", type=int) or 0, f.get("b", type=int) or 0,
                                  "duplicate" if kept else choice, kept, f.get("note"), who())
        except store.AdjustmentBlocked as exc:
            flash(" ".join(exc.problems))
        return redirect(url_for("addbacks", cid=cid) + "#overlaps")

    @app.post("/demo/c/<room:cid>/addbacks/overlaps/<int:rid>/reverse")
    @access("staff")
    def reverse_overlap(cid, rid):
        load(cid)
        if not store.reverse_overlap(conn, cid, rid, who()):
            abort(404)
        return redirect(url_for("addbacks", cid=cid) + "#overlaps")

    @app.post("/demo/c/<room:cid>/addbacks/new")
    @access("staff")
    def new_addback(cid):
        load(cid)
        if (r := need_name()):
            return r
        f = request.form
        raw = f.get("amount", "").replace(",", "").replace("$", "").strip()
        if not (f.get("label") and re.fullmatch(r"\d+(?:\.\d+)?", raw) and re.fullmatch(r"20\d{2}", f.get("year", ""))):
            flash("Add-backs need a year, a description and an amount.")
            return redirect(url_for("addbacks", cid=cid))
        raw_doc = (f.get("evidence_doc_id") or "").strip()
        docs = {d["id"] for d in store.documents(conn, cid)}
        added = store.add_adjustment(conn, cid, int(f["year"]), f["label"].strip(), float(raw),
                                     f.get("reason") or "Added by hand.", f"Typed in by {who()}: {f.get('evidence') or 'no document yet'}",
                                     "manual", who(), evidence_doc_id=int(raw_doc) if raw_doc.isdigit() and int(raw_doc) in docs else None)
        if not added:
            flash("That description is already listed for that year.")
        return redirect(url_for("addbacks", cid=cid))

    # ---------- Issues / Value ----------
    @app.get("/demo/c/<room:cid>/issues")
    @access("staff")
    def issues(cid):
        load(cid)
        if (r := need_name()):
            return r
        return page("issues.html", cid, "issues")

    @app.get("/demo/c/<room:cid>/value")
    @access("staff")
    def value(cid):
        load(cid)
        if (r := need_name()):
            return r
        return page("value.html", cid, "value")

    # ---------- Buyer summary ----------
    def summary_opts():
        return dict(show_issues=request.args.get("issues", "1") == "1",
                    show_price=request.args.get("price", "0") == "1")

    @app.get("/demo/c/<room:cid>/summary")
    @access("staff")
    def summary(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        a = analysis.run(conn, cid, as_of_date())
        opts = summary_opts()
        content = briefing.build(a, c, **opts)
        return render_template("summary.html", c=c, a=a, active="summary", as_of=a["as_of"],
                               s=content, opts=opts)

    @app.get("/demo/c/<room:cid>/summary.docx")
    @access("staff")
    def summary_docx(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        a = analysis.run(conn, cid, as_of_date())
        content = briefing.build(a, c, **summary_opts())
        if content["leaks"] and request.args.get("force") != "1":
            flash("The summary still contains names (" + ", ".join(content["leaks"]) + "). Fix the overview first.")
            return redirect(url_for("summary", cid=cid))
        store.log(conn, who(), "export buyer summary", cid)
        slug = re.sub(r"[^A-Za-z0-9]+", "_", content["title"]).strip("_")
        return Response(briefing.to_docx(content),
                        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": f'attachment; filename="Buyer_Summary_{slug}.docx"'})

    @app.post("/demo/c/<room:cid>/summary/draft")
    @access("staff")
    def draft(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        a = analysis.run(conn, cid, as_of_date())
        s = briefing.build(a, c)
        facts = "\n".join([s["title"]] + s["customers"] + s["ops"] +
                          [f"{r['year']} revenue ${r['revenue']:,.0f}" for r in s["fin"]] +
                          ([f"Revenue mix: " + ", ".join(f"{l} {p:.0%}" for l, p in s["mix"])] if s["mix"] else []))
        text, note = ai_assist.draft_overview(facts)
        if text:
            keep = {k: a["profile"].get(k) for k in store.PROFILE_FIELDS}
            store.save_profile(conn, cid, who(), **{**keep, "description": text})
            flash("Claude drafted the overview. Read it and edit it on the About tab before sending anything.")
        else:
            flash(f"Couldn't draft with Claude: {note}.")
        return redirect(url_for("summary", cid=cid))

    # ---------- Issues: status ----------
    @app.post("/demo/c/<room:cid>/issues/status")
    @access("staff")
    def issue_status(cid):
        load(cid)
        if (r := need_name()):
            return r
        st = request.form.get("status")
        if st not in ISSUE_STATUSES:
            abort(400)
        store.set_issue_status(conn, cid, request.form["kind"], st, request.form.get("note") or None, who())
        return redirect(url_for("issues", cid=cid))

    # ---------- Requests to owner ----------
    @app.get("/demo/c/<room:cid>/requests")
    @access("staff")
    def requests(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        a = analysis.run(conn, cid, as_of_date())
        threads = {q["id"]: portal_db.thread(conn, q["id"]) for q in a["requests"] if q.get("id")}
        return render_template("requests.html", c=c, a=a, active="requests", as_of=a["as_of"], threads=threads,
                               email=requests_owner.email(c["name"], a["requests"], who()))

    @app.post("/demo/c/<room:cid>/requests/status")
    @access("staff")
    def request_status(cid):
        load(cid)
        if (r := need_name()):
            return r
        st = request.form.get("status")
        if st not in requests_owner.STATUSES:
            abort(400)
        store.set_request(conn, cid, request.form["key"], st, who(), request.form.get("text"),
                          request.form.get("source", "auto"))
        return redirect(url_for("requests", cid=cid))

    @app.post("/demo/c/<room:cid>/requests/new")
    @access("staff")
    def new_request(cid):
        load(cid)
        if (r := need_name()):
            return r
        text = request.form.get("text", "").strip()
        if text:
            import hashlib
            key = "manual:" + hashlib.sha1(text.encode()).hexdigest()[:10]
            store.set_request(conn, cid, key, "open", who(), text, "manual")
        return redirect(url_for("requests", cid=cid))

    # ---------- Owner report ----------
    @app.get("/demo/c/<room:cid>/report")
    @access("staff")
    def owner_report(cid):
        load(cid)
        if (r := need_name()):
            return r
        return page("report.html", cid, "owner_report")

    @app.get("/demo/c/<room:cid>/report.docx")
    @access("staff")
    def owner_report_docx(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        a = analysis.run(conn, cid, as_of_date())
        store.log(conn, who(), "export owner report", cid)
        slug = re.sub(r"[^A-Za-z0-9]+", "_", c["name"]).strip("_")
        return Response(report.to_docx(a, c, who()),
                        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": f'attachment; filename="Sell_Ready_Report_{slug}.docx"'})

    # ---------- Time & economics ----------
    @app.route("/demo/c/<room:cid>/time", methods=["GET", "POST"])
    @access("staff")
    def time(cid):
        load(cid)
        if (r := need_name()):
            return r
        if request.method == "POST":
            f = request.form
            try:
                minutes = round(float(f.get("hours", "0") or 0) * 60) + int(f.get("minutes", "0") or 0)
            except ValueError:
                minutes = 0
            if minutes <= 0 or f.get("task") not in economics.TASKS:
                flash("Pick a task and enter the time spent.")
            else:
                store.add_time(conn, cid, who(), f["task"], minutes, f.get("note") or None,
                               f.get("worked_on") or date.today().isoformat())
            return redirect(url_for("time", cid=cid))
        return page("time.html", cid, "time", entries=store.time_entries(conn, cid), today=date.today())

    @app.get("/demo/c/<room:cid>/time.csv")
    @access("staff")
    def time_csv(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        import csv
        import io
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["business", "date", "person", "task", "minutes", "note"])
        for e in store.time_entries(conn, cid):
            w.writerow([c["name"], e["worked_on"], e["who"], e["task"], e["minutes"], e["note"] or ""])
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="time_{cid}.csv"'})

    # ---------- Test scorecard (practice rooms) ----------
    @app.route("/demo/c/<room:cid>/score", methods=["GET", "POST"])
    @access("staff")
    def score(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        result, key_name = None, None
        if request.method == "POST":
            f = request.files.get("key")
            try:
                import json
                key = json.loads(f.read().decode("utf-8-sig"))
                key_name = f.filename
                a = analysis.run(conn, cid, as_of_date())
                result = scorecard.score(a, key)
                store.log(conn, who(), "score against answer key", cid, detail=key_name)
            except Exception as exc:
                flash(f"Couldn't read that answer key ({type(exc).__name__}). It must be a JSON file.")
        return page("score.html", cid, "score", result=result, key_name=key_name)

    # ---------- public front door ----------
    @app.get("/healthz")
    @access("public")
    def healthz():
        """Render's health check: the app is up and its database answers."""
        conn.execute("SELECT 1").fetchone()
        return {"status": "ok", "demo_mode": cfg.demo_mode, "commit": (os.environ.get("RENDER_GIT_COMMIT") or "unknown")[:7],
                "schema": store.SCHEMA_VERSION, "journal": conn.execute("PRAGMA journal_mode").fetchone()[0],
                "in_transaction": conn.in_transaction}, 200

    # Exhibit A is computed from the isolated public practice sample, then kept for five
    # minutes: the free server has a tenth of a CPU and the landing page is the busiest page.
    exhibit_cache = {"at": None, "ex": None}      # at None: never built (a monotonic clock has no meaningful zero)

    def landing_exhibit():
        import time as _t
        if exhibit_cache["at"] is None or _t.monotonic() - exhibit_cache["at"] > 300:
            try:
                exhibit_cache["ex"] = exhibit.build()
            except Exception:          # never let the exhibit take the front page down
                app.logger.exception("Exhibit A could not be built")
                exhibit_cache["ex"] = None
            exhibit_cache["at"] = _t.monotonic()
        return exhibit_cache["ex"]

    def render_landing(form, error, status=200):
        m, _ = economics.model_inputs()
        # No dollar fee on the public page (Oct 1 decision); the share of the sale comes from the model.
        return render_template("landing.html", pct=m["pct"], roles=inquiries.ROLES, bands=inquiries.REVENUE_BANDS,
                               form=form, error=error, ex=landing_exhibit()), status

    @app.get("/")
    @access("public")
    def landing():
        # A broker arriving from "Refer a client" lands with their role already chosen.
        role = request.args.get("role")
        form = {"role": role} if role in inquiries.ROLES else {}
        return render_landing(form, None)

    # The public sample report. No parameters: it can only ever be the synthetic practice company (sample.py).
    def sample_or_404():
        try:
            return sample.get()
        except Exception:
            app.logger.exception("Sample report could not be built")
            abort(404)

    @app.get("/sample-report")
    @access("public")
    def sample_report():
        return render_template("sample_report.html", s=sample_or_404())

    @app.get("/sample-report.docx")
    @access("public")
    def sample_report_docx():
        return Response(sample_or_404()["docx"],
                        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": 'attachment; filename="SYNTHETIC_Sample_Sell_Ready_Report.docx"'})

    # The marketing pages. Facts come from the model (pct), the sample exhibit and the repo docs; nothing else.
    def render_page(name, **extra):
        m, _ = economics.model_inputs()
        return render_template(name, pct=m["pct"], ex=landing_exhibit(), contact=portal.contact(), **extra)

    @app.get("/services")
    @access("public")
    def services():
        return render_page("services.html")

    @app.get("/how-it-works")
    @access("public")
    def how_it_works():
        return render_page("how_it_works.html")

    @app.get("/brokers")
    @access("public")
    def brokers():
        return render_page("brokers.html")

    @app.get("/pricing")
    @access("public")
    def pricing():
        return render_page("pricing.html")

    def render_contact(form, error, status=200):
        return render_page("contact.html", roles=inquiries.ROLES, bands=inquiries.REVENUE_BANDS, form=form, error=error), status

    @app.get("/contact")
    @access("public")
    def contact():
        role = request.args.get("role")
        return render_contact({"role": role} if role in inquiries.ROLES else {}, None)

    @app.post("/request")
    @access("public")
    def request_check():
        try:
            leads.add(request.form)
        except inquiries.InvalidInquiry as exc:
            # The error goes back to the page the form was on, with the answers kept.
            back = render_contact if request.form.get("origin") == "contact" else render_landing
            return back(request.form, str(exc), 400)
        return redirect(url_for("thanks"))

    # Square serif "T" in a frame: the same mark as the top bar.
    FAVICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect width="24" height="24" rx="4" fill="#fff"/>'
               '<rect x="1" y="6" width="15" height="3.4" rx="1" fill="#171b22"/><rect x="8" y="14.6" width="15" height="3.4" rx="1" fill="#171b22"/>'
               '<rect x="10.6" y="2" width="2.8" height="20" rx="1" fill="#1f4fd8"/></svg>')

    assets.register(app)        # the allow-listed CSS, JS and image files (assets.py); nothing else on disk is served

    @app.get("/favicon.svg")
    @access("public")
    def favicon():
        return Response(FAVICON, mimetype="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/favicon.ico")
    @access("public")
    def favicon_ico():
        return redirect(url_for("favicon"), 301)

    @app.get("/thanks")
    @access("public")
    def thanks():
        return render_template("thanks.html")

    def admin_ok() -> bool:
        import hmac
        auth = request.authorization
        # A strict server refuses to start with ADMIN_PASSWORD set; this makes the same rule hold if that check is ever skipped.
        return bool(cfg.admin_password and not config.must_be_strict(cfg) and auth and auth.password is not None
                    and hmac.compare_digest(auth.password.encode(), cfg.admin_password.encode()))

    prospects.register(app, conn, cfg, leads, admin_ok)
    app.leads = leads

    @app.get("/admin/inquiries")
    @access("public")
    def admin_inquiries():
        if not cfg.admin_password or config.must_be_strict(cfg):
            abort(404)   # no shared password here: the queue is /pipeline, through a named staff account
        if not admin_ok():
            return Response("Sign in to see inquiries.", 401,
                            {"WWW-Authenticate": 'Basic realm="Tieout admin", charset="UTF-8"'})
        return render_template("admin_inquiries.html", real=leads.list(is_test=False),
                               test=leads.list(is_test=True), roles=inquiries.ROLES,
                               bands=inquiries.REVENUE_BANDS, backend=leads.backend)

    @app.get("/healthz/agent")
    @access("public")
    def healthz_agent():
        """Self-test for the hybrid agent. Runs the router on the SYNTHETIC practice
        company in a throwaway database and reports what it did - proof that the
        configured keys work in this deployment and the DeepSeek/Claude loop runs.

        Same auth as /admin/inquiries (ADMIN_PASSWORD, demo servers only): it makes
        real model calls, so it stays behind a password. It never touches a real
        room - only the synthetic sample - so no seller data reaches a model."""
        if not cfg.admin_password or config.must_be_strict(cfg):
            abort(404)
        if not admin_ok():
            return Response("Sign in to run the agent self-test.", 401,
                            {"WWW-Authenticate": 'Basic realm="Tieout admin", charset="UTF-8"'})
        from . import agent_router, agent_tools
        try:
            routine, strong = agent_router.from_env()
        except RuntimeError as exc:
            # Keys not set (or only partly). Not an error in the code - a config gap.
            return {"status": "not_configured", "detail": str(exc)}, 503
        import tempfile
        test_conn = store.connect(Path(tempfile.mkdtemp(prefix="agent_selftest_")) / "selftest.db")
        cid = demo.seed(test_conn)
        sess = agent_tools.Session(test_conn, cid, demo.as_of())
        try:
            result = agent_router.AgentRouter(sess, routine, strong_model=strong, max_steps=8).run(
                "Tie out revenue, summarise earnings and the main diligence issues for this "
                "business, and give the readiness score.")
        except Exception as exc:
            app.logger.exception("agent self-test failed")
            return {"status": "error", "error": type(exc).__name__, "message": str(exc)[:400]}, 502
        return {"status": "ok", "synthetic": True, "stopped": result.stopped,
                "steps": len(result.steps), "tools_called": result.tool_calls_made(),
                "final_synthesis": result.final_text}, 200

    # ---------- document index export (every VDR has one) ----------
    @app.get("/demo/c/<room:cid>/index.csv")
    @access("staff")
    def index_csv(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        import csv
        import io
        a = analysis.run(conn, cid, as_of_date())
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["index", "folder", "document", "type", "period", "status", "redactions", "size_kb",
                    "added_utc", "added_by"])
        for fx, fname, types in FOLDERS:
            for n, d in enumerate([x for x in a["docs"] if x["doc_type"] in types], 1):
                status = "Needs review" if d["needs_human"] else ("Duplicate" if d["duplicate_of"] else "Filed")
                period = ", ".join(d["months"]) or ", ".join(map(str, d["years"])) or (d.get("lease_end") or "")
                w.writerow([f"{fx}.{n}", f"{fx} {fname}", d["original_name"], DOC_TYPES[d["doc_type"]], period,
                            status, sum(d["redactions"].values()), round(d["bytes"] / 1024, 1),
                            d["uploaded_at"], d["uploaded_by"]])
        store.log(conn, who(), "export index", cid, detail=f"{len(a['docs'])} documents")
        slug = re.sub(r"[^A-Za-z0-9]+", "_", c["name"]).strip("_")
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="Index_{slug}.csv"'})

    @app.errorhandler(404)
    def not_found(_):
        return render_template("error.html", code=404, title="Page not found",
                               text="That page isn't here. It may have moved when the data room was reorganized."), 404

    @app.errorhandler(500)
    def server_error(_):
        return render_template("error.html", code=500, title="Something went wrong on our side",
                               text="The error has been logged. Try again in a minute."), 500

    # ---------- client portal (owner side) and its staff pages ----------
    account_web.register(app, conn, cfg, limiter)
    staff_ops.register(app, conn, cfg, leads)

    @app.get("/help")
    @access("public")
    def help_page():
        return render_template("help.html", contact=portal.contact())

    @app.get("/privacy")
    @access("public")
    def privacy():
        return render_template("privacy.html", contact=portal.contact())
    portal.register(app, conn, cfg)
    staff_portal.register(app, conn, cfg, {"load": load, "as_of_date": as_of_date})
    from . import listings_web
    listings_web.register(app, conn, cfg, {"as_of_date": as_of_date})

    @app.cli.command("create-staff")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt=True)
    @click.password_option()
    def create_staff(email, name, password):
        """Create a Tieout staff account (there is no public sign-up)."""
        bad = auth.password_problem(password)
        if bad:
            raise click.ClickException(bad)
        if portal_db.user_by_email(conn, email):
            raise click.ClickException("That email already has an account.")
        portal_db.create_user(conn, email, name, "staff", auth.hash_password(password))
        store.log(conn, name, "staff account created", detail=email)
        click.echo(f"Staff account created for {name} <{email}>.")

    @app.cli.command("delete-room")
    @click.argument("uid")
    @click.option("--name", "confirm_name", required=True, help="The room's exact name, as a check.")
    @click.option("--disable-owners", is_flag=True, help="Disable and unlink the room's owner accounts instead of refusing.")
    def delete_room_command(uid, confirm_name, disable_owners):
        """Permanently delete a data room and its uploaded files. There is no undo. The access log is kept."""
        import shutil
        try:
            out = store.delete_room(conn, uid, confirm_name, disable_owners)
        except store.RoomNotDeleted as exc:
            raise click.ClickException(str(exc))
        for path in out["stored_paths"]:
            uploads.delete_bytes(path)
        shutil.rmtree(Path(cfg.data_dir) / "uploads" / uid, ignore_errors=True)
        click.echo(f"Deleted room {out['name']}: {out['rows']} records and {len(out['stored_paths'])} stored files.")
        if out["owners"]:
            click.echo(f"Disabled and unlinked owner accounts: {', '.join(out['owners'])}")

    @app.cli.command("reset-mfa")
    @click.argument("email")
    @click.option("--reason", required=True, help="How you confirmed this person's identity. Goes in the activity log.")
    def reset_mfa(email, reason):
        """Remove someone's authenticator app when no other staff member can. Needs a shell on the server; always logged."""
        u = portal_db.user_by_email(conn, email)
        if not u:
            raise click.ClickException("No account with that email.")
        accounts.remove_mfa(conn, u["id"], "server shell", reason)
        click.echo(f"MFA removed for {u['email']}, and every session ended. They'll be asked to set it up again.")

    @app.cli.command("send-mail")
    def send_mail():
        """Deliver what's due in the mail queue once, and say what happened."""
        click.echo(notify.deliver_due(conn, cfg))

    @app.cli.command("mail-event")
    @click.argument("row_id", type=int)
    @click.argument("event", type=click.Choice(["delivered", "failed"]))
    def mail_event(row_id, event):
        """Record what the mail provider reported about an accepted message."""
        click.echo("Recorded." if notify.mark_event(conn, row_id, event) else "No accepted message with that number.")

    @app.errorhandler(403)
    def forbidden(_):
        return render_template("error.html", code=403, title="Not available",
                               text="This page isn't part of your access. If you think that's a mistake, ask the Tieout team."), 403

    @app.errorhandler(413)
    def too_big(_):
        flash("That upload was too big (60 MB max at once). Try fewer files at a time.")
        return redirect(request.referrer or url_for("home"))

    return app
