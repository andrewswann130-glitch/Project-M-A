"""The Tieout website. Runs only on your own computer (http://127.0.0.1:5050).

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
import re
from datetime import date

from flask import (Flask, Response, abort, flash, redirect, render_template, request, session,
                   url_for)
from markupsafe import Markup, escape

from . import ai_assist, analysis, briefing, economics, pipeline, report, requests_owner, scorecard, store
from .classify import DOC_TYPES
from .valuation import INDUSTRY_CHOICES, TIEOUT_FEE

ISSUE_STATUSES = {"open": "Open", "fixing": "Owner fixing", "resolved": "Resolved", "accepted": "Accepted as is"}
REDACTION_WORDS = {"ssn": "SSN", "ein": "EIN", "card": "card", "routing": "routing",
                   "account": "account", "long_number": "long number"}
TABS = [("about", "About"), ("client_page", "Files"), ("numbers", "Numbers"), ("addbacks", "Add-backs"),
        ("issues", "Issues"), ("value", "Value"), ("summary", "Buyer summary")]

# The data-room index down the left side: (page, index number, name)
SECTIONS = [("about", "1", "Business overview"), ("client_page", "2", "Documents"),
            ("numbers", "3", "Financial tie-out"), ("addbacks", "4", "Add-backs & SDE"),
            ("issues", "5", "Diligence issues"), ("value", "6", "Valuation"), ("summary", "7", "Buyer summary"),
            ("requests", "8", "Requests to owner"), ("owner_report", "9", "Owner report")]
# Team-only pages under "Room" in the index
ROOM_PAGES = [("time", "Time & economics"), ("score", "Test scorecard")]
# Folders under 2 Documents: (index, name, document types that go in it)
FOLDERS = [("2.1", "Financial statements", ("pnl", "balance_sheet")), ("2.2", "Tax returns", ("tax_return",)),
           ("2.3", "Bank statements", ("bank_statement",)), ("2.4", "Customers", ("customer_list",)),
           ("2.5", "Payroll & HR", ("payroll",)), ("2.6", "Real estate", ("lease",)),
           ("2.7", "Material contracts", ("contract",)), ("2.8", "Needs review", ("other",))]
FILE_BADGES = {"pdf": "pdf", "xlsx": "xls", "xlsm": "xls", "xls": "xls", "csv": "csv", "docx": "doc", "doc": "doc",
               "txt": "txt", "md": "txt", "jpg": "img", "jpeg": "img", "png": "img", "heic": "img"}


def create_app(db_path=None) -> Flask:
    app = Flask(__name__)
    ai_assist._load_env()   # .env -> os.environ (ANTHROPIC_API_KEY, FLASK_SECRET_KEY, ...)
    # Signs the session cookie. Set FLASK_SECRET_KEY in .env to keep people signed in across
    # restarts; without it a random key is made at each start (fine for one local laptop).
    app.secret_key = os.environ.get("FLASK_SECRET_KEY") or os.urandom(24)
    app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024   # 60 MB per upload batch
    conn = store.connect(db_path)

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
        return session.get("who")

    @app.context_processor
    def globals_():
        return {"who": who(), "doc_types": DOC_TYPES, "ai_on": ai_assist.available(), "tabs": TABS,
                "sections": SECTIONS, "folders": FOLDERS, "folder": request.args.get("folder"),
                "room_pages": ROOM_PAGES, "tasks": economics.TASKS, "issue_statuses": ISSUE_STATUSES,
                "request_statuses": requests_owner.STATUSES,
                "section_of": lambda ep: next((x for x in SECTIONS if x[0] == ep), None)
                or next(((e, "", l) for e, l in ROOM_PAGES if e == ep), SECTIONS[1]),
                "industries": INDUSTRY_CHOICES, "fee_pct": TIEOUT_FEE}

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
                return date.today()

    def load(cid: int):
        """Common start for every business page: check it exists and someone's signed in."""
        c = store.client(conn, cid) or abort(404)
        return c

    def page(template: str, cid: int, active: str, **extra):
        c = load(cid)
        a = analysis.run(conn, cid, as_of_date())
        return render_template(template, c=c, a=a, active=active, as_of=a["as_of"], **extra)

    def need_name():
        if not who():
            flash("Type your name first so we know who's doing what.")
            return redirect(url_for("home"))
        return None

    # ---------- home ----------
    @app.get("/")
    def home():
        return render_template("home.html", clients=store.clients(conn))

    @app.post("/me")
    def set_me():
        name = request.form.get("who", "").strip()
        if name:
            session["who"] = name[:60]
        return redirect(request.form.get("next") or url_for("home"))

    @app.post("/clients")
    def new_client():
        if (r := need_name()):
            return r
        name = request.form.get("name", "").strip()
        if not name:
            flash("Give the business a name.")
            return redirect(url_for("home"))
        cid = store.add_client(conn, name, who())
        return redirect(url_for("about", cid=cid))

    # ---------- About ----------
    @app.route("/c/<int:cid>/about", methods=["GET", "POST"])
    def about(cid):
        load(cid)
        if (r := need_name()):
            return r
        if request.method == "POST":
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

    # ---------- Files ----------
    @app.get("/c/<int:cid>")
    def client_page(cid):
        load(cid)
        if (r := need_name()):
            return r
        store.log(conn, who(), "view list", cid)
        return page("client.html", cid, "client_page", log=store.access_log(conn, cid))

    @app.post("/c/<int:cid>/upload")
    def upload(cid):
        c = load(cid)
        if (r := need_name()):
            return r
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

    @app.get("/c/<int:cid>/doc/<int:doc_id>")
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
        return render_template("doc.html", c=c, d=d, a=a, active="client_page", as_of=a["as_of"],
                               fx=fx, index=f"{fx[0]}.{pos}")

    @app.post("/c/<int:cid>/doc/<int:doc_id>/label")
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

    # ---------- Numbers ----------
    @app.get("/c/<int:cid>/numbers")
    def numbers(cid):
        load(cid)
        if (r := need_name()):
            return r
        return page("numbers.html", cid, "numbers")

    # ---------- Add-backs ----------
    @app.get("/c/<int:cid>/addbacks")
    def addbacks(cid):
        load(cid)
        if (r := need_name()):
            return r
        return page("addbacks.html", cid, "addbacks")

    @app.post("/c/<int:cid>/addbacks/<int:aid>")
    def decide(cid, aid):
        load(cid)
        if (r := need_name()):
            return r
        status = request.form.get("status")
        if status not in ("accepted", "rejected", "proposed"):
            abort(400)
        raw = request.form.get("amount", "").replace(",", "").replace("$", "").strip()
        amount = float(raw) if re.fullmatch(r"-?\d+(?:\.\d+)?", raw) else None
        row = next((x for x in store.adjustments(conn, cid) if x["id"] == aid), None) or abort(404)
        if status == "accepted" and amount is None and row["amount"] is None:
            flash("Type an amount before accepting it. We don't count add-backs without a number.")
            return redirect(url_for("addbacks", cid=cid))
        store.decide_adjustment(conn, aid, status, who(), amount, request.form.get("note") or None)
        return redirect(url_for("addbacks", cid=cid) + f"#a{aid}")

    @app.post("/c/<int:cid>/addbacks/new")
    def new_addback(cid):
        load(cid)
        if (r := need_name()):
            return r
        f = request.form
        raw = f.get("amount", "").replace(",", "").replace("$", "").strip()
        if not (f.get("label") and re.fullmatch(r"\d+(?:\.\d+)?", raw) and re.fullmatch(r"20\d{2}", f.get("year", ""))):
            flash("Add-backs need a year, a description and an amount.")
            return redirect(url_for("addbacks", cid=cid))
        store.add_adjustment(conn, cid, int(f["year"]), f["label"].strip(), float(raw),
                             f.get("reason") or "Added by hand.", f"Typed in by {who()}: {f.get('evidence') or 'no document yet'}",
                             "manual", who())
        return redirect(url_for("addbacks", cid=cid))

    # ---------- Issues / Value ----------
    @app.get("/c/<int:cid>/issues")
    def issues(cid):
        load(cid)
        if (r := need_name()):
            return r
        return page("issues.html", cid, "issues")

    @app.get("/c/<int:cid>/value")
    def value(cid):
        load(cid)
        if (r := need_name()):
            return r
        return page("value.html", cid, "value")

    # ---------- Buyer summary ----------
    def summary_opts():
        return dict(show_issues=request.args.get("issues", "1") == "1",
                    show_price=request.args.get("price", "0") == "1")

    @app.get("/c/<int:cid>/summary")
    def summary(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        a = analysis.run(conn, cid, as_of_date())
        opts = summary_opts()
        content = briefing.build(a, c, **opts)
        return render_template("summary.html", c=c, a=a, active="summary", as_of=a["as_of"],
                               s=content, opts=opts)

    @app.get("/c/<int:cid>/summary.docx")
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

    @app.post("/c/<int:cid>/summary/draft")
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
    @app.post("/c/<int:cid>/issues/status")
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
    @app.get("/c/<int:cid>/requests")
    def requests(cid):
        c = load(cid)
        if (r := need_name()):
            return r
        a = analysis.run(conn, cid, as_of_date())
        return render_template("requests.html", c=c, a=a, active="requests", as_of=a["as_of"],
                               email=requests_owner.email(c["name"], a["requests"], who()))

    @app.post("/c/<int:cid>/requests/status")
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

    @app.post("/c/<int:cid>/requests/new")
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
    @app.get("/c/<int:cid>/report")
    def owner_report(cid):
        load(cid)
        if (r := need_name()):
            return r
        return page("report.html", cid, "owner_report")

    @app.get("/c/<int:cid>/report.docx")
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
    @app.route("/c/<int:cid>/time", methods=["GET", "POST"])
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

    @app.get("/c/<int:cid>/time.csv")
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
    @app.route("/c/<int:cid>/score", methods=["GET", "POST"])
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

    @app.errorhandler(413)
    def too_big(_):
        flash("That upload was too big (60 MB max at once). Try fewer files at a time.")
        return redirect(request.referrer or url_for("home"))

    return app
