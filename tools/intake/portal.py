"""The client portal (/portal): what a business owner sees.

Rules this file keeps:
- The room is always the signed-in owner's own (auth.portal_room); it never comes from the URL.
- Owner pages are built ONLY from the owner_* serializers below, which pick named, owner-safe
  fields. They never call analysis.run(), so tie-outs, issues, valuations and SDE can't leak, and
  internal notes / internal messages / redaction details are never read.
- Owner templates live in templates/portal/ and never extend the staff templates.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone

from flask import Response, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from . import auth, config, nda, notify, onboarding, owner_templates, pipeline, portal_db, store, uploads
from .auth import access

FOLDER_NAMES = {"2.1": "Financial statements", "2.2": "Tax returns", "2.3": "Bank statements", "2.4": "Customers",
                "2.5": "Payroll and people", "2.6": "Your lease", "2.7": "Contracts, licenses and insurance",
                "2.8": "Other documents"}
STATUS_WORDS = {"requested": ("Please send", "todo"), "uploaded": ("Sent, we're checking it", "wait"),
                "received": ("Received", "ok"), "needs_replacement": ("Please send a new copy", "fix"),
                "accepted": ("All set", "ok")}
QUESTION_WORDS = {"sent": "Waiting for your answer", "received": "Answered, thank you", "closed": "Done",
                  "open": "Waiting for your answer"}
DEMO_FILE_CAP = 60          # most files an owner can add to a practice room on the public demo


def contact() -> dict:
    return {"name": os.environ.get("TIEOUT_CONTACT_NAME", "The Tieout team"),
            "email": os.environ.get("TIEOUT_CONTACT_EMAIL", "team@tieout.example"),
            "phone": os.environ.get("TIEOUT_CONTACT_PHONE", "")}


def _date(ts: str | None) -> str:
    if not ts:
        return ""
    return datetime.fromisoformat(ts).strftime("%B %d, %Y").replace(" 0", " ")


# ---------------------------------------------------------------- owner-safe serializers

def owner_file(f: dict) -> dict:
    return {"id": f["id"], "name": f["original_name"], "year": f["year"], "uploaded": _date(f["uploaded_at"]),
            "version": f["version"], "size_kb": round(f["bytes"] / 1024), "replace_reason": f.get("replace_reason"),
            "processing": "We couldn't read this file automatically, so a person will look at it." if f.get("processing_error")
            else "Uploaded and read. A person at Tieout checks it next."}


def owner_items(conn, cid: int) -> list[dict]:
    files = portal_db.files(conn, cid)
    fills = [(t.checklist_words, t.key) for t in owner_templates.all_templates().values() if t.checklist_words]
    out = []
    for i in portal_db.checklist(conn, cid):
        words, tone = STATUS_WORDS[i["status"]]
        out.append({"id": i["id"], "folder": i["folder"], "folder_name": FOLDER_NAMES.get(i["folder"], "Other"),
                    "label": i["label"], "help": i["help"], "status": i["status"], "status_words": words, "tone": tone,
                    "reason": i["client_reason"] if i["status"] == "needs_replacement" else None,
                    "template": next((k for w, k in fills if w in i["label"].lower()), None),
                    "files": [owner_file(f) for f in files if f["item_id"] == i["id"]]})
    return out


def owner_progress(items: list[dict]) -> dict:
    done = sum(i["status"] in ("received", "accepted") for i in items)
    sent = sum(i["status"] == "uploaded" for i in items)
    total = len(items) or 1
    return {"done": done, "sent": sent, "total": len(items), "pct": round(100 * done / total),
            "sent_pct": round(100 * sent / total)}


def owner_questions(conn, cid: int) -> list[dict]:
    out = []
    for r in portal_db.sent_requests(conn, cid):
        msgs = [m for m in portal_db.thread(conn, r["id"]) if m["visibility"] == "client"]
        out.append({"id": r["id"], "text": r["client_text"] or r["text"] or "", "asked": _date(r["sent_at"]),
                    "status": r["status"], "status_words": QUESTION_WORDS.get(r["status"], "Open"),
                    "waiting": r["status"] in ("sent", "open"),
                    "messages": [{"mine": m["author_role"] == "owner",
                                  "who": "You" if m["author_role"] == "owner" else "Tieout",
                                  "body": m["body"], "when": _date(m["created_at"]),
                                  "file": owner_file(portal_db.file(conn, m["file_id"])) if m["file_id"] and portal_db.file(conn, m["file_id"]) else None}
                                 for m in msgs]})
    return out


def owner_addbacks(conn, cid: int) -> list[dict]:
    from . import adjust
    results_out = any(r["kind"] == "addback_results" for r in portal_db.releases(conn, cid, active_only=True))
    out = []
    rows = store.adjustments(conn, cid)
    adjust.annotate(rows, store.documents(conn, cid), store.overlap_resolutions(conn, cid))
    for x in rows:
        if x["kind"] != "owner":
            continue
        if results_out and (x["counts"] or x["status"] == "rejected"):
            words = "Accepted" if x["counts"] else "Not included"
        else:
            words = "Submitted, under review"
        out.append({"label": x["label"], "year": x["year"], "amount": x["amount"],
                    "explanation": (x["source"] or "").split("\n", 1)[0].replace("Owner explanation: ", ""),
                    "status_words": words})
    return out


def owner_releases(conn, cid: int) -> list[dict]:
    return [{"id": r["id"], "title": r["title"], "kind": r["kind"], "released": _date(r["released_at"]),
             "has_file": bool(r["stored_path"])} for r in portal_db.releases(conn, cid, active_only=True)]


def owner_activity(conn, cid: int, limit: int = 8) -> list[dict]:
    mine = {o["name"] for o in portal_db.owners(conn, cid)}
    ev = [{"at": f["uploaded_at"], "text": (f"You sent “{f['original_name']}”" if f["uploaded_by"] in mine
                                            else f"Tieout added “{f['original_name']}”")}
          for f in portal_db.files(conn, cid, include_inactive=True) if not f["purged_at"]]
    ev += [{"at": r["released_at"], "text": f"Tieout released your {r['title']}"}
           for r in portal_db.releases(conn, cid, active_only=True)]
    ev.sort(key=lambda e: e["at"], reverse=True)
    return [{"when": _date(e["at"]), "text": e["text"]} for e in ev[:limit]]


# ---------------------------------------------------------------- routes

def register(app, conn, cfg):

    def room():
        return auth.portal_room(conn)

    def ctx(active: str, **extra):
        c = room()
        extra.setdefault("unread", portal_db.unread_requests(conn, current_user.id, c["id"]) if current_user.is_owner else set())
        extra.setdefault("questions_waiting", sum(r["status"] in ("sent", "open") for r in portal_db.sent_requests(conn, c["id"])))
        return dict(room={"name": c["name"], "synthetic": bool(c["is_synthetic"])}, active=active,
                    viewing_as=current_user.is_staff, contact=contact(), demo_mode=cfg.demo_mode,
                    me=current_user.name, **extra)

    def who():
        return current_user.name

    def nda_problem(c) -> str | None:
        if c["is_synthetic"]:
            return None
        if not config.real_uploads_open(cfg):
            return "This site isn't taking documents right now. Please don't send anything yet; your Tieout contact will let you know."
        if store.engagement(conn, c["id"]).get("nda_signed_on"):
            return None
        return ("Before you upload anything, please read and sign our confidentiality agreement (an NDA). "
                "It takes a minute, and this page will accept your files as soon as it's signed.")

    def needs_agreement(c) -> bool:
        return not c["is_synthetic"] and not store.engagement(conn, c["id"]).get("nda_signed_on")

    def needs_current_agreement(c) -> bool:
        if c["is_synthetic"]:
            return False
        if needs_agreement(c):
            return True
        stamp = f"; version {nda.VERSION}; text sha256 {nda.text_hash()}; ip "
        return conn.execute(
            "SELECT 1 FROM access_log WHERE client_id=? AND action='NDA e-signed' AND instr(detail, ?) > 0 LIMIT 1",
            (c["id"], stamp),
        ).fetchone() is None

    def allow_routine_model(c) -> bool:
        """Only synthetic rooms, or real rooms with approved provider disclosure and current owner consent."""
        if c["is_synthetic"]:
            return True
        if not config.routine_real_uploads_allowed(cfg):
            return False
        return not needs_current_agreement(c)

    @app.get("/portal/agreement")
    @access("owner")
    def portal_agreement():
        c = room()
        e = store.engagement(conn, c["id"])
        return render_template("portal/agreement.html", **ctx("home", clauses=nda.clauses(), title=nda.TITLE,
                               version=nda.VERSION, agreement_hash=nda.text_hash(), needed=needs_current_agreement(c),
                               synthetic=bool(c["is_synthetic"]),
                               signed_on=e.get("nda_signed_on"), signer=e.get("nda_signer")))

    @app.post("/portal/agreement")
    @access("owner")          # staff viewing as the client can't post (auth refuses any non-GET for them)
    def portal_agreement_sign():
        c = room()
        if not current_user.is_owner or not needs_current_agreement(c):
            return redirect(url_for("portal_agreement"))
        if request.form.get("agreement_hash") != nda.text_hash():
            flash("Please read the current agreement before signing.")
            return redirect(url_for("portal_agreement"))
        typed = " ".join((request.form.get("signature") or "").split())[:120]
        if request.form.get("agree") != "1" or len(typed) < 2:
            flash("To sign, type your full name and tick the box to confirm you agree.")
            return redirect(url_for("portal_agreement"))
        e = store.engagement(conn, c["id"])
        today = datetime.now(timezone.utc).date().isoformat()
        store.save_engagement(conn, c["id"], who(), today, f"{typed} (e-signed)", e.get("letter_signed_on"), e.get("fee"))
        store.log(conn, who(), "NDA e-signed", c["id"],
                  detail=(f"user {current_user.id} <{current_user.row.get('email')}>; typed name: {typed}; "
                          f"version {nda.VERSION}; text sha256 {nda.text_hash()}; ip {auth.client_ip()}; "
                          f"agent {(request.user_agent.string or '')[:160]}"))
        flash("Thank you. The confidentiality agreement is signed, and you can send your documents now.")
        return redirect(url_for("portal_upload"))

    def save_upload(c, name, data, mime, item, year, replace, action="owner upload", reason=None) -> str:
        """Keep the original, make the redacted copy, file it under its checklist item. Returns the file id."""
        import uuid as _uuid
        path = uploads.store_bytes(cfg.data_dir, c["uid"], _uuid.uuid4().hex, data)
        doc_id, unread = None, None
        try:
            doc_id = pipeline.process(conn, c["id"], name, data, who(), use_ai=True,
                                      allow_routine_model=allow_routine_model(c))
        except Exception as exc:  # noqa: BLE001  the original is safe; a file we can't read must not lose the upload
            conn.rollback()
            unread = type(exc).__name__
        if doc_id and not conn.execute("SELECT redacted_text FROM documents WHERE id=?", (doc_id,)).fetchone()[0]:
            unread = "no readable text"        # kept, and a person looks: a photo of a page, for example
        fid = portal_db.add_file(conn, client_id=c["id"], item_id=item, year=year, original_name=name,
                                 stored_path=path, sha256=uploads.sha256(data), bytes=len(data), mime=mime, document_id=doc_id,
                                 uploaded_by=who(), version=(replace["version"] + 1) if replace else 1,
                                 replaces_id=replace["id"] if replace else None)
        conn.execute("UPDATE documents SET owner_file_id=? WHERE id=?", (fid, doc_id))
        conn.execute("UPDATE owner_files SET processing_error=?, replace_reason=? WHERE id=?", (unread, reason, fid))
        conn.commit()
        if replace:
            portal_db.supersede(conn, replace["id"])
        if item:
            it = portal_db.checklist_item(conn, item)
            if it["status"] in ("requested", "needs_replacement"):
                portal_db.set_item_status(conn, item, "uploaded", who())
        store.log(conn, who(), action, c["id"], doc_id, f"{name} ({len(data):,} bytes)")
        return fid

    @app.get("/portal")
    @access("owner")
    def portal_home():
        c = room()
        items = owner_items(conn, c["id"])
        nxt = [i for i in items if i["status"] in ("needs_replacement", "requested")]
        nxt.sort(key=lambda i: i["status"] != "needs_replacement")
        qs = owner_questions(conn, c["id"])
        # View as client shows what the room's owner sees, so it reads the owner's state, never the staff member's.
        holder = portal_db.user_by_id(conn, current_user.id) if current_user.is_owner else next(iter(portal_db.owners(conn, c["id"])), {})
        onboard = onboarding.steps(conn, {"email_verified_at": holder.get("email_verified_at") or holder.get("created_at") or c["created_at"], "client_id": c["id"]})
        return render_template("portal/home.html", **ctx("home", items=items, progress=owner_progress(items),
                               onboard=onboard, stage=onboarding.stage(conn, c["id"]), agreement_needed=needs_agreement(c),
                               agreement_update_needed=not needs_agreement(c) and needs_current_agreement(c),
                               next_items=nxt[:4], n_next=len(nxt), questions_waiting=sum(q["waiting"] for q in qs),
                               reports=owner_releases(conn, c["id"]), activity=owner_activity(conn, c["id"])))

    @app.get("/portal/documents")
    @access("owner")
    def portal_documents():
        c = room()
        items = owner_items(conn, c["id"])
        folders = {}
        for i in items:
            folders.setdefault((i["folder"], i["folder_name"]), []).append(i)
        loose = [owner_file(f) for f in portal_db.files(conn, c["id"]) if not f["item_id"]]
        return render_template("portal/documents.html", **ctx("documents", folders=sorted(folders.items()), loose=loose,
                               progress=owner_progress(items)))

    @app.get("/portal/upload")
    @access("owner")
    def portal_upload():
        c = room()
        items = owner_items(conn, c["id"])
        pre = request.args.get("item", type=int)
        replace = request.args.get("replace")
        rep = portal_db.file(conn, replace) if replace else None
        if rep and rep["client_id"] != c["id"]:
            rep = None
        return render_template("portal/upload.html", **ctx("upload", items=items, pre=pre,
                               replace=owner_file(rep) if rep else None, replace_item=rep["item_id"] if rep else None,
                               blocked=nda_problem(c), sign_needed=needs_agreement(c) and config.real_uploads_open(cfg), accept=uploads.ACCEPT_ATTR,
                               max_mb=uploads.MAX_FILE_BYTES // 1048576, this_year=datetime.now().year))

    @app.post("/portal/upload/guess")
    @access("owner")
    def portal_upload_guess():
        """First guess at item and year for each file name. Returns ids and years only."""
        c = room()
        items = portal_db.checklist(conn, c["id"])
        names = (request.get_json(silent=True) or {}).get("names", [])[:50]
        return jsonify([uploads.guess(str(n), items) for n in names])

    @app.post("/portal/upload")
    @access("owner")
    def portal_upload_post():
        c = room()
        folder_batch = request.form.get("folder_batch") == "1"
        blocked = nda_problem(c)
        if blocked:
            if folder_batch:
                return jsonify({"error": blocked}), 403
            flash(blocked)
            return redirect(url_for("portal_upload"))
        files = [f for f in request.files.getlist("files") if f and f.filename]
        if not files:
            if folder_batch:
                return jsonify({"error": "Please choose at least one file."}), 400
            flash("Please choose at least one file.")
            return redirect(url_for("portal_upload"))
        checklist = portal_db.checklist(conn, c["id"])
        valid_items = {i["id"] for i in checklist}
        replace = None if folder_batch else portal_db.file(conn, request.form.get("replace") or "")
        if replace and (replace["client_id"] != c["id"] or not replace["stored_path"] or replace["withdrawn_at"]):
            replace = None
        if cfg.demo_mode and len(portal_db.files(conn, c["id"], include_inactive=True)) + len(files) > DEMO_FILE_CAP:
            if folder_batch:
                return jsonify({"error": "This practice room is full."}), 409
            flash("This practice room is full. Withdraw a few files and try again.")
            return redirect(url_for("portal_upload"))
        ok, problems = [], []
        for n, f in enumerate(files):
            data = f.read()
            try:
                name, mime = uploads.check(f.filename, data)
            except uploads.Rejected as exc:
                problems.append(str(exc))
                continue
            sha = uploads.sha256(data)
            dup = portal_db.active_duplicate(conn, c["id"], sha)
            if dup:
                problems.append(f"“{name}” is the same file you sent on {_date(dup['uploaded_at'])} "
                                f"(as “{dup['original_name']}”), so we didn't add it again.")
                continue
            item = request.form.get(f"item_{n}", type=int) or request.form.get("item", type=int)
            item = item if item in valid_items else None
            if replace:
                item = replace["item_id"]
            year = request.form.get(f"year_{n}", type=int) or request.form.get("year", type=int)
            if folder_batch:
                guess = uploads.guess(name, checklist)
                item, year = guess["item_id"], guess["year"]
            year = year if year and 1990 <= year <= 2100 else None
            save_upload(c, name, data, mime, item, year, replace, reason=(request.form.get("replace_reason") or "").strip()[:300] or None if replace else None)
            replace = None                  # only the first file replaces
            ok.append(name)
        if ok:
            notify.new_upload(conn, c, who(), ok)
        target = url_for("portal_documents")
        if folder_batch:
            return jsonify({"received": len(ok), "problems": problems})
        if ok:
            flash(f"Thank you. We received {len(ok)} file{'s' if len(ok) != 1 else ''}: " + ", ".join(ok) + ". A person at Tieout checks each one next.")
        for p in problems:
            flash(p)
        if request.headers.get("X-Upload-Progress"):      # the page's script follows this itself, so the messages above aren't used up
            return jsonify({"redirect": target})
        return redirect(target)

    def _my_file(fid):
        c = room()
        f = portal_db.file(conn, fid)
        if not f or f["client_id"] != c["id"] or f["purged_at"]:
            abort(404)
        return c, f

    @app.get("/portal/files/<fid>")
    @access("owner")
    def portal_file(fid):
        c, f = _my_file(fid)
        data = uploads.read_bytes(f["stored_path"])
        if data is None:
            abort(404)
        store.log(conn, who(), "download", c["id"], f["document_id"], f["original_name"])
        return Response(data, mimetype=f["mime"], headers={
            "Content-Disposition": f'attachment; filename="{f["original_name"]}"', "Cache-Control": "private, no-store"})

    @app.get("/portal/files/<fid>/history")
    @access("owner")
    def portal_file_history(fid):
        c, f = _my_file(fid)
        return render_template("portal/history.html", **ctx("documents", file=owner_file(f),
                               versions=[dict(owner_file(v), current=not v["superseded_at"] and not v["withdrawn_at"],
                                              available=bool(v["stored_path"]))
                                         for v in portal_db.versions(conn, fid)]))

    @app.post("/portal/files/<fid>/withdraw")
    @access("owner")
    def portal_withdraw(fid):
        c, f = _my_file(fid)
        portal_db.withdraw(conn, fid)
        if f["item_id"] and not [x for x in portal_db.files(conn, c["id"]) if x["item_id"] == f["item_id"]]:
            it = portal_db.checklist_item(conn, f["item_id"])
            if it and it["status"] == "uploaded":
                portal_db.set_item_status(conn, f["item_id"], "requested", who())
        store.log(conn, who(), "owner withdraw", c["id"], f["document_id"], f["original_name"])
        flash(f"“{f['original_name']}” was withdrawn. We won't use it.")
        return redirect(url_for("portal_documents"))

    # -------- questions
    @app.get("/portal/questions")
    @access("owner")
    def portal_questions():
        c = room()
        return render_template("portal/questions.html", **ctx("questions", questions=owner_questions(conn, c["id"])))

    @app.get("/portal/questions/<int:rid>")
    @access("owner")
    def portal_question(rid):
        c = room()
        q = next((q for q in owner_questions(conn, c["id"]) if q["id"] == rid), None)
        if not q:
            abort(404)
        if current_user.is_owner:                   # a staff member viewing as the client must not change anything
            portal_db.mark_read(conn, current_user.id, rid)
        return render_template("portal/question.html", **ctx("questions", q=q, accept=uploads.ACCEPT_ATTR))

    @app.post("/portal/questions/<int:rid>")
    @access("owner")
    def portal_answer(rid):
        c = room()
        r = portal_db.request_by_id(conn, rid)
        if not r or r["client_id"] != c["id"] or not r["sent_at"]:
            abort(404)
        body = (request.form.get("body") or "").strip()[:5000]
        att = request.files.get("file")
        fid = None
        if att and att.filename:
            data = att.read()
            try:
                name, mime = uploads.check(att.filename, data)
            except uploads.Rejected as exc:
                flash(str(exc))
                return redirect(url_for("portal_question", rid=rid))
            if nda_problem(c):
                flash(nda_problem(c))
                return redirect(url_for("portal_question", rid=rid))
            import uuid as _uuid
            path = uploads.store_bytes(cfg.data_dir, c["uid"], _uuid.uuid4().hex, data)
            doc_id = pipeline.process(conn, c["id"], name, data, who(), use_ai=True,
                                      allow_routine_model=allow_routine_model(c))
            fid = portal_db.add_file(conn, client_id=c["id"], original_name=name, stored_path=path,
                                     sha256=uploads.sha256(data), bytes=len(data), mime=mime, document_id=doc_id,
                                     uploaded_by=who())
            store.log(conn, who(), "owner upload", c["id"], doc_id, name)
        if not body and not fid:
            flash("Type an answer or attach a file.")
            return redirect(url_for("portal_question", rid=rid))
        portal_db.add_message(conn, c["id"], rid, who(), "owner", body or "(file attached)", "client", fid)
        conn.execute("UPDATE requests SET status='received', who=?, at=? WHERE id=?", (who(), portal_db.now(), rid))
        conn.commit()
        store.log(conn, who(), "owner answer", c["id"], detail=f"question {rid}")
        notify.new_answer(conn, c)
        flash("Thank you. Your answer was sent to Tieout.")
        return redirect(url_for("portal_question", rid=rid))

    # -------- questionnaire
    @app.get("/portal/about")
    @access("owner")
    def portal_about():
        c = room()
        saved = portal_db.questionnaire(conn, c["id"])
        fields = [{"key": k, "q": q, "hint": h, "value": (saved.get(k) or {}).get("value") or "",
                   "saved": _date((saved.get(k) or {}).get("updated_at"))} for k, q, h in portal_db.QUESTIONNAIRE_FIELDS]
        return render_template("portal/about.html", **ctx("about", fields=fields))

    @app.post("/portal/about")
    @access("owner")
    def portal_about_save():
        c = room()
        keys = {k for k, _, _ in portal_db.QUESTIONNAIRE_FIELDS}
        if request.is_json:                       # autosave: one field at a time
            data = request.get_json(silent=True) or {}
            if data.get("field") not in keys:
                abort(400)
            portal_db.save_answer(conn, c["id"], data["field"], str(data.get("value") or ""), who())
            return jsonify({"saved": True})
        for k in keys:
            if k in request.form:
                portal_db.save_answer(conn, c["id"], k, request.form[k], who())
        store.log(conn, who(), "owner questionnaire", c["id"])
        flash("Saved. Thank you.")
        return redirect(url_for("portal_about"))

    # -------- add-back proposals
    @app.get("/portal/expenses")
    @access("owner")
    def portal_addbacks():
        c = room()
        return render_template("portal/addbacks.html", **ctx("addbacks", proposals=owner_addbacks(conn, c["id"]),
                               accept=uploads.ACCEPT_ATTR, this_year=datetime.now().year))

    @app.post("/portal/expenses")
    @access("owner")
    def portal_addback_post():
        c = room()
        f = request.form
        label = (f.get("label") or "").strip()[:200]
        explanation = (f.get("explanation") or "").strip()[:2000]
        raw = (f.get("amount") or "").replace(",", "").replace("$", "").strip()
        year = f.get("year", type=int)
        try:
            amount = float(raw)
        except ValueError:
            amount = None
        if not label or amount is None or amount <= 0 or not year or not (1990 <= year <= 2100):
            flash("Please fill in what the expense was, the year, and the amount.")
            return redirect(url_for("portal_addbacks"))
        evidence, evidence_doc = "", None
        att = request.files.get("evidence")
        if att and att.filename:
            data = att.read()
            try:
                name, mime = uploads.check(att.filename, data)
            except uploads.Rejected as exc:
                flash(str(exc))
                return redirect(url_for("portal_addbacks"))
            if not nda_problem(c):
                import uuid as _uuid
                path = uploads.store_bytes(cfg.data_dir, c["uid"], _uuid.uuid4().hex, data)
                doc_id = evidence_doc = pipeline.process(conn, c["id"], name, data, who(), use_ai=True,
                                                         allow_routine_model=allow_routine_model(c))
                portal_db.add_file(conn, client_id=c["id"], year=year, original_name=name, stored_path=path,
                                   sha256=uploads.sha256(data), bytes=len(data), mime=mime, document_id=doc_id,
                                   uploaded_by=who())
                evidence = f"\nEvidence: {name}"
        added = store.add_adjustment(conn, c["id"], year, label, amount,
                                     "Owner-proposed. Needs supporting documents and a decision.",
                                     f"Owner explanation: {explanation or '(none given)'}{evidence}\nProposed by {who()}",
                                     "owner", who(), evidence_doc_id=evidence_doc)
        flash("Thank you. We'll review it." if added else "You already proposed an expense with that name for that year.")
        return redirect(url_for("portal_addbacks"))

    # -------- templates: a simple table (or the same thing in Excel) for records owners keep in scattered places
    def template_or_404(kind):
        """The template, with the year columns of this room's saved draft (issue #16): a draft started for
        2023-2025 keeps those columns after New Year instead of silently dropping 2023's values."""
        if not owner_templates.get(kind):
            abort(404)
        d = portal_db.template_draft(conn, room()["id"], kind)
        sent_unchanged = bool(d and d["sent_at"] and d["sent_at"] >= d["updated_at"])
        return owner_templates.for_draft(kind, d["data"] if d else None, sent_unchanged=sent_unchanged)

    def template_item(c, t):
        """The checklist item this template fills, if the room's checklist still has one."""
        if not t.checklist_words:
            return None
        return next((i for i in portal_db.checklist(conn, c["id"]) if t.checklist_words in i["label"].lower()), None)

    def template_blocked(c, t):
        # Templates that become documents wait for the NDA, like uploads. Personal expenses don't, like
        # the Personal expenses form.
        return nda_problem(c) if t.doc_type else None

    def form_rows(t) -> dict:
        """The table's inputs are named section.row.column; rows come back in order, blank ones dropped."""
        by = {}
        for k, v in request.form.items():
            m = re.fullmatch(r"([a-z_]+)\.(\d{1,3})\.([a-z_0-9]+)", k)
            if m:
                by.setdefault(m.group(1), {}).setdefault(int(m.group(2)), {})[m.group(3)] = v
        return owner_templates.tidy(t, {sec: [r for _, r in sorted(rows.items())] for sec, rows in by.items()})

    def template_page(c, t, data, problems=(), status=200):
        draft = portal_db.template_draft(conn, c["id"], t.key)
        sent = portal_db.file(conn, draft["sent_file_id"]) if draft and draft["sent_file_id"] else None
        secs = {s.key: s for s in t.sections}
        listed = []
        for p in problems:
            s = secs[p.section]
            where = f"{s.title}, row {p.row + 1}" if len(t.sections) > 1 else f"Row {p.row + 1}"
            label = next(col.label for col in s.cols if col.key == p.col)
            listed.append(f"{where}, {label}: {p.message}.")
        return render_template("portal/template.html", **ctx(
            "template", t=t, data=data, bad={(p.section, p.row, p.col): p.message for p in problems}, problems=listed,
            totals=owner_templates.totals(t, data), show=owner_templates.show, blocked=template_blocked(c, t),
            saved_on=_date(draft["updated_at"]) if draft and owner_templates.row_count(draft["data"]) else "",
            sent_on=_date(draft["sent_at"]) if draft and draft["sent_at"] else "",
            sent_file=owner_file(sent) if sent and not (sent["withdrawn_at"] or sent["purged_at"]) else None)), status

    @app.get("/portal/templates")
    @access("owner")
    def portal_templates():
        c = room()
        drafts = portal_db.template_drafts(conn, c["id"])
        cards = []
        for t in owner_templates.all_templates().values():
            d = drafts.get(t.key)
            n = owner_templates.row_count(d["data"]) if d else 0
            if d and d["sent_at"] and d["sent_at"] >= d["updated_at"]:
                state = (f"Sent {_date(d['sent_at'])}", "ok")
            elif n and d["sent_at"]:
                state = (f"Changed since you sent it on {_date(d['sent_at'])}", "wait")
            elif n:
                state = (f"Started: {n} row{'s' if n != 1 else ''} saved", "wait")
            else:
                state = ("Not started", "todo")
            cards.append({"key": t.key, "title": t.title, "short": t.short, "state": state[0], "tone": state[1]})
        return render_template("portal/templates.html", **ctx("templates", cards=cards))

    @app.get("/portal/templates/<kind>")
    @access("owner")
    def portal_template(kind):
        c = room()
        t = template_or_404(kind)
        d = portal_db.template_draft(conn, c["id"], t.key)
        return template_page(c, t, owner_templates.tidy(t, d["data"] if d else None))

    @app.post("/portal/templates/<kind>")
    @access("owner")
    def portal_template_post(kind):
        c = room()
        t = template_or_404(kind)
        action = request.form.get("action", "save")
        blocked = template_blocked(c, t)
        if blocked:
            if action == "autosave":
                return jsonify({"saved": False}), 403
            flash(blocked)
            return redirect(url_for("portal_template", kind=t.key))
        data = form_rows(t)
        portal_db.save_template_draft(conn, c["id"], t.key, owner_templates.with_years(t, data), who())
        if action == "autosave":
            return jsonify({"saved": True})
        if action != "send":
            flash("Saved. You can come back and finish it any time.")
            return redirect(url_for("portal_template", kind=t.key))
        if not owner_templates.row_count(data):
            flash("Add at least one row before sending.")
            return redirect(url_for("portal_template", kind=t.key))
        problems = owner_templates.check(t, data)
        if problems:
            return template_page(c, t, data, problems, status=422)
        if t.doc_type is None:
            return send_expenses(c, t, data)
        return send_template_document(c, t, data)

    def send_expenses(c, t, data):
        """Each row becomes an owner-proposed add-back, exactly as if sent from the Personal expenses form."""
        sec = t.sections[0]
        cols = {col.key: col for col in sec.cols}
        added = repeated = 0
        for r in data[sec.key]:
            new = store.add_adjustment(conn, c["id"], owner_templates.value(cols["year"], r["year"]), r["label"],
                                       owner_templates.value(cols["amount"], r["amount"]),
                                       "Owner-proposed. Needs supporting documents and a decision.",
                                       f"Owner explanation: {r['why'] or '(none given)'}\nFrom the personal expenses table\n"
                                       f"Proposed by {who()}", "owner", who())
            added += new
            repeated += not new
        # Sent rows now live in `adjustments`; keeping them in the draft too would be a second copy.
        portal_db.save_template_draft(conn, c["id"], t.key, owner_templates.blank_data(t), who())
        portal_db.mark_template_sent(conn, c["id"], t.key, None)
        store.log(conn, who(), "owner template", c["id"], detail=f"{t.title}: {added} sent, {repeated} already proposed")
        msg = f"Thank you. We received {added} expense{'s' if added != 1 else ''}; they're listed below." if added else ""
        if repeated:
            msg += (f" {repeated} {'was' if repeated == 1 else 'were'} already on your list for the same year, "
                    f"so we didn't add {'it' if repeated == 1 else 'them'} again.")
        flash(msg.strip())
        return redirect(url_for("portal_addbacks"))

    def send_template_document(c, t, data):
        """The rows become a CSV document, sent through the same steps as an upload."""
        if cfg.demo_mode and len(portal_db.files(conn, c["id"], include_inactive=True)) + 1 > DEMO_FILE_CAP:
            flash("This practice room is full. Withdraw a few files and try again.")
            return redirect(url_for("portal_template", kind=t.key))
        body = owner_templates.to_csv(t, data, c["name"], who(), bool(c["is_synthetic"]))
        name, mime = uploads.check(t.filename, body)
        if portal_db.active_duplicate(conn, c["id"], uploads.sha256(body)):
            flash("Nothing has changed since you sent this today, so we didn't send it again.")
            return redirect(url_for("portal_template", kind=t.key))
        draft = portal_db.template_draft(conn, c["id"], t.key)
        prev = portal_db.file(conn, draft["sent_file_id"]) if draft and draft["sent_file_id"] else None
        if prev and (prev["client_id"] != c["id"] or not prev["stored_path"] or prev["withdrawn_at"] or prev["superseded_at"]):
            prev = None
        item = prev["item_id"] if prev else (template_item(c, t) or {}).get("id")
        fid = save_upload(c, name, body, mime, item, t.years[0] if len(t.years) == 1 else None, prev, "owner template")
        portal_db.mark_template_sent(conn, c["id"], t.key, fid)
        notify.new_upload(conn, c, who(), [name])
        flash(f"Thank you. We received your {t.title.lower()}"
              + (", and it replaces the one you sent before." if prev else ".")
              + " You can still change it here and send it again.")
        return redirect(url_for("portal_template", kind=t.key))

    @app.get("/portal/templates/<kind>/blank.xlsx")
    @access("owner")
    def portal_template_xlsx(kind):
        t = template_or_404(kind)
        return Response(owner_templates.to_xlsx(t), mimetype=uploads.ALLOWED[".xlsx"],
                        headers={"Content-Disposition": f'attachment; filename="{t.title} (Tieout template).xlsx"'})

    @app.post("/portal/templates/<kind>/import")
    @access("owner")
    def portal_template_import(kind):
        """Read a filled-in Excel template into the table. Nothing is sent: the owner checks it first."""
        c = room()
        t = template_or_404(kind)
        blocked = template_blocked(c, t)
        if blocked:
            flash(blocked)
            return redirect(url_for("portal_template", kind=t.key))
        f = request.files.get("file")
        if not f or not f.filename:
            flash("Please choose your filled-in Excel file.")
            return redirect(url_for("portal_template", kind=t.key))
        data = f.read()
        try:
            name, _ = uploads.check(f.filename, data)
            if not name.lower().endswith(".xlsx"):
                raise owner_templates.Bad(f"“{name}” isn't an Excel (.xlsx) file. Download the blank template from this "
                                          "page, fill it in, and upload that.")
            rows = owner_templates.from_xlsx(t, data)
        except uploads.Rejected as exc:
            flash(str(exc))
            return redirect(url_for("portal_template", kind=t.key))
        except owner_templates.Bad as exc:
            msg = str(exc)
            flash(msg if msg.startswith("“") else "Sorry, " + msg)
            return redirect(url_for("portal_template", kind=t.key))
        n = owner_templates.row_count(rows)
        if not n:
            flash("We didn't find any rows in that file. Type your rows under the grey example row, save the file, "
                  "and upload it again.")
            return redirect(url_for("portal_template", kind=t.key))
        portal_db.save_template_draft(conn, c["id"], t.key, owner_templates.with_years(t, rows), who())
        store.log(conn, who(), "owner template import", c["id"], detail=f"{t.title}: {n} rows from {name}")
        flash(f"We read {n} row{'s' if n != 1 else ''} from “{name}”. Check them below, then press Send to Tieout.")
        return redirect(url_for("portal_template", kind=t.key))

    # -------- released deliverables
    @app.get("/portal/reports")
    @access("owner")
    def portal_reports():
        c = room()
        return render_template("portal/reports.html", **ctx("reports", reports=owner_releases(conn, c["id"])))

    @app.get("/portal/reports/<int:rid>")
    @access("owner")
    def portal_report_file(rid):
        c = room()
        r = portal_db.release(conn, rid)
        if not r or r["client_id"] != c["id"] or r["unreleased_at"] or not r["stored_path"]:
            abort(404)
        data = uploads.read_bytes(r["stored_path"])
        if data is None:
            abort(404)
        store.log(conn, who(), "download release", c["id"], detail=r["title"])
        safe = "".join(ch if ch.isalnum() else "_" for ch in r["title"]).strip("_")
        return Response(data, mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": f'attachment; filename="{safe}.docx"',
                                 "Cache-Control": "private, no-store"})
