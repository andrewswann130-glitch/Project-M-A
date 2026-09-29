"""The intake website. Runs only on your own computer (http://127.0.0.1:5050).

Pages
  /                       pick or start a business, say who you are
  /c/<id>                 upload files, see what's missing, see every file we got
  /c/<id>/doc/<doc_id>    read one file's cleaned-up text, fix its label
"""
from __future__ import annotations

import os
import re
from datetime import date

from markupsafe import Markup, escape
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

from . import ai_assist, checklist, pipeline, store
from .classify import DOC_TYPES

REDACTION_WORDS = {"ssn": "SSN", "ein": "EIN", "card": "card", "routing": "routing",
                   "account": "account", "long_number": "long number"}


def create_app(db_path=None) -> Flask:
    app = Flask(__name__)
    app.secret_key = os.urandom(24)
    app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024   # 60 MB per upload batch
    conn = store.connect(db_path)

    @app.template_filter("hidden")
    def hidden(counts: dict) -> str:
        if not counts:
            return "-"
        return ", ".join(f"{n} {REDACTION_WORDS[k]}{'s' if n > 1 else ''}" for k, n in counts.items())

    @app.template_filter("marked")
    def marked(text: str):
        """Escape the text, then highlight the [SSN HIDDEN]-style markers."""
        safe = str(escape(text))
        return Markup(re.sub(r"\[(?:SSN|EIN|CARD|ROUTING|ACCOUNT|NUMBER)[^\]]*\]", lambda m: f"<mark>{m.group(0)}</mark>", safe))

    @app.template_filter("period")
    def period(d: dict) -> str:
        if d["months"]:
            return ", ".join(date(int(m[:4]), int(m[5:]), 1).strftime("%b %Y") for m in d["months"])
        if d["years"]:
            return ", ".join(str(y) for y in d["years"])
        if d.get("lease_end"):
            return "ends " + date.fromisoformat(d["lease_end"]).strftime("%b %Y")
        return "-"

    def who() -> str | None:
        return session.get("who")

    @app.context_processor
    def globals_():
        return {"who": who(), "doc_types": DOC_TYPES, "ai_on": ai_assist.available()}

    @app.route("/", methods=["GET"])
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
        if not who():
            flash("Type your name first so we know who's doing what.")
            return redirect(url_for("home"))
        name = request.form.get("name", "").strip()
        if not name:
            flash("Give the business a name.")
            return redirect(url_for("home"))
        cid = store.add_client(conn, name, who())
        return redirect(url_for("client_page", cid=cid))

    def as_of_date() -> date:
        raw = request.args.get("as_of", "")
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return date.today()

    @app.get("/c/<int:cid>")
    def client_page(cid):
        c = store.client(conn, cid) or abort(404)
        if not who():
            return redirect(url_for("home"))
        docs = store.documents(conn, cid)
        as_of = as_of_date()
        items, warnings = checklist.build(docs, as_of)
        store.log(conn, who(), "view list", cid)
        total_hidden = sum(sum(d["redactions"].values()) for d in docs)
        return render_template("client.html", c=c, docs=docs, items=items, warnings=warnings,
                               as_of=as_of, total_hidden=total_hidden,
                               log=store.access_log(conn, cid),
                               n_missing=sum(not i.have for i in items))

    @app.post("/c/<int:cid>/upload")
    def upload(cid):
        store.client(conn, cid) or abort(404)
        if not who():
            return redirect(url_for("home"))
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
        c = store.client(conn, cid) or abort(404)
        d = store.document(conn, doc_id)
        if not d or d["client_id"] != cid:
            abort(404)
        if not who():
            return redirect(url_for("home"))
        store.log(conn, who(), "view file", cid, doc_id)
        return render_template("doc.html", c=c, d=d)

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

    @app.errorhandler(413)
    def too_big(_):
        flash("That upload was too big (60 MB max at once). Try fewer files at a time.")
        return redirect(request.referrer or url_for("home"))

    return app
