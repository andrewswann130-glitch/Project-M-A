"""Staff pages for running a room's client portal. Every route here is @access("staff").

  /demo/c/<room>/client      dashboard: new uploads since you last looked, questions waiting, owner
                             replies, owner-proposed add-backs; owner accounts and invites; outbox
  /demo/c/<room>/checklist   the owner's document checklist: add, edit, set status and reasons
  /demo/c/<room>/releases    release / un-release deliverables to the owner
  requests (section 8)       "Send to owner" and message threads with an internal / client toggle
"""
from __future__ import annotations

from datetime import datetime, timezone

from flask import Response, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user

from . import analysis, briefing, notify, portal_db, report, store, uploads
from .auth import access
from .portal import FOLDER_NAMES

RELEASE_KINDS = {"sell_ready_report": "Sell-Ready Report", "buyer_summary": "Buyer summary draft (for your review)",
                 "addback_results": "Expense review results"}


def _days(ts: str | None) -> int | None:
    if not ts:
        return None
    return (datetime.now(timezone.utc) - datetime.fromisoformat(ts)).days


def owner_threads(conn, cid: int) -> tuple[list[dict], list[dict]]:
    """Requests sent to the owner, split into (waiting for the owner, owner replied and nobody has answered)."""
    waiting, unanswered = [], []
    for r in portal_db.sent_requests(conn, cid):
        msgs = portal_db.thread(conn, r["id"])
        owner_msgs = [m for m in msgs if m["author_role"] == "owner"]
        staff_after = owner_msgs and any(m["author_role"] == "staff" and m["visibility"] == "client"
                                         and m["id"] > owner_msgs[-1]["id"] for m in msgs)
        if r["status"] in ("sent", "open") and not owner_msgs:
            waiting.append(dict(r, days=_days(r["sent_at"])))
        elif owner_msgs and not staff_after and r["status"] != "closed":
            unanswered.append(dict(r, last=owner_msgs[-1]))
    return waiting, unanswered


def register(app, conn, cfg, helpers):
    load, as_of_date = helpers["load"], helpers["as_of_date"]

    def who():
        return current_user.name

    # ---------------------------------------------------------------- dashboard
    @app.get("/demo/c/<room:cid>/client")
    @access("staff")
    def client_admin(cid):
        c = load(cid)
        last = portal_db.seen_at(conn, current_user.id, cid)
        files = portal_db.files(conn, cid)
        new_files = [f for f in files if not last or f["uploaded_at"] > last]
        waiting, unanswered = owner_threads(conn, cid)
        proposed = [x for x in store.adjustments(conn, cid) if x["kind"] == "owner" and x["status"] == "proposed"]
        page = render_template("client_admin.html", c=c, a=analysis.run(conn, cid, as_of_date()), active="client_admin",
                               as_of=as_of_date(), new_files=new_files, last_seen=last, files=files,
                               all_files=portal_db.files(conn, cid, include_inactive=True), waiting=waiting,
                               unanswered=unanswered, proposed=proposed, owners=portal_db.owners(conn, cid),
                               invites=portal_db.invites(conn, cid), outbox=notify.outbox(conn, cid, 20),
                               items={i["id"]: i for i in portal_db.checklist(conn, cid)}, days=_days,
                               invite_link=session.pop("invite_link", None))
        portal_db.mark_seen(conn, current_user.id, cid)
        return page

    @app.post("/demo/c/<room:cid>/invite")
    @access("staff")
    def invite(cid):
        c = load(cid)
        email, name = (request.form.get("email") or "").strip().lower(), (request.form.get("name") or "").strip()
        if "@" not in email or not name:
            flash("An invite needs the owner's name and email.")
            return redirect(url_for("client_admin", cid=cid))
        if portal_db.user_by_email(conn, email):
            flash("That email already has an account. Invites can't be used to take over an existing login.")
            return redirect(url_for("client_admin", cid=cid))
        token = portal_db.create_invite(conn, cid, email, name, who())
        link = url_for("accept_invite", token=token, _external=True)
        session["invite_link"] = link          # shown once, on the next page; only its hash is stored
        notify.send(conn, "invite", email, "Your Tieout portal invitation",
                    f"Hello {name},\n\nTieout has set up a private portal for {c['name']}. Use this link within 7 days "
                    f"to choose your password:\n\n{link}\n\nThe Tieout team", cid)
        store.log(conn, who(), "invite created", cid, detail=f"{name} <{email}>")
        return redirect(url_for("client_admin", cid=cid))

    @app.post("/demo/c/<room:cid>/invites/<int:iid>/revoke")
    @access("staff")
    def revoke_invite(cid, iid):
        load(cid)
        conn.execute("UPDATE invites SET revoked_at=? WHERE id=? AND client_id=? AND used_at IS NULL",
                     (portal_db.now(), iid, cid))
        conn.commit()
        store.log(conn, who(), "invite revoked", cid, detail=str(iid))
        return redirect(url_for("client_admin", cid=cid))

    @app.post("/demo/c/<room:cid>/view-as-client")
    @access("staff")
    def view_as_client(cid):
        load(cid)
        session["view_as"] = cid
        store.log(conn, who(), "view as client", cid)
        return redirect(url_for("portal_home"))

    @app.post("/demo/view-as/exit")
    @access("staff")
    def exit_view_as():
        cid = session.pop("view_as", None)
        return redirect(url_for("client_admin", cid=cid) if cid and store.client(conn, cid) else url_for("home"))

    # ---------------------------------------------------------------- owner files
    def _room_file(cid, fid):
        f = portal_db.file(conn, fid)
        if not f or f["client_id"] != cid:
            abort(404)
        return f

    @app.get("/demo/c/<room:cid>/files/<fid>")
    @access("staff")
    def staff_file(cid, fid):
        f = _room_file(cid, fid)
        data = uploads.read_bytes(f["stored_path"])
        if data is None:
            abort(404)
        store.log(conn, who(), "download", cid, f["document_id"], f["original_name"])
        return Response(data, mimetype=f["mime"], headers={
            "Content-Disposition": f'attachment; filename="{f["original_name"]}"', "Cache-Control": "private, no-store"})

    @app.post("/demo/c/<room:cid>/files/<fid>/purge")
    @access("staff")
    def purge_file(cid, fid):
        f = _room_file(cid, fid)
        if request.form.get("confirm") != "PURGE":
            flash("Type PURGE to confirm. Purging deletes the original for good.")
            return redirect(url_for("client_admin", cid=cid))
        uploads.delete_bytes(f["stored_path"])
        portal_db.mark_purged(conn, fid, who())
        store.log(conn, who(), "purge file", cid, f["document_id"], f["original_name"])
        flash(f"Purged “{f['original_name']}”. The original and its text are deleted; the log keeps the record.")
        return redirect(url_for("client_admin", cid=cid))

    # ---------------------------------------------------------------- checklist
    @app.get("/demo/c/<room:cid>/checklist")
    @access("staff")
    def checklist_admin(cid):
        c = load(cid)
        files = portal_db.files(conn, cid)
        return render_template("checklist_admin.html", c=c, a=analysis.run(conn, cid, as_of_date()),
                               active="checklist_admin", as_of=as_of_date(), items=portal_db.checklist(conn, cid),
                               files=files, folder_names=FOLDER_NAMES)

    @app.post("/demo/c/<room:cid>/checklist")
    @access("staff")
    def checklist_save(cid):
        load(cid)
        f = request.form
        action = f.get("action")
        iid = f.get("item_id", type=int)
        if iid and (not portal_db.checklist_item(conn, iid) or portal_db.checklist_item(conn, iid)["client_id"] != cid):
            abort(404)
        if action == "add":
            if not (f.get("label") or "").strip() or f.get("folder") not in FOLDER_NAMES:
                flash("A new item needs a folder and a name.")
            else:
                portal_db.save_item(conn, cid, who(), folder=f["folder"], label=f["label"].strip(),
                                    help=(f.get("help") or "").strip() or None)
                store.log(conn, who(), "checklist add", cid, detail=f["label"].strip())
        elif action == "status" and iid:
            st = f.get("status")
            if st not in ("requested", "uploaded", "received", "needs_replacement", "accepted"):
                abort(400)
            reason = (f.get("client_reason") or "").strip()
            if st == "needs_replacement" and not reason:
                flash("Write the owner a short reason when you ask for a new copy. It's the only thing they'll see.")
                return redirect(url_for("checklist_admin", cid=cid) + f"#i{iid}")
            portal_db.set_item_status(conn, iid, st, who(), reason or None)
            store.log(conn, who(), "checklist status", cid, detail=f"{iid} -> {st}")
        elif action == "edit" and iid:
            it = portal_db.checklist_item(conn, iid)
            portal_db.save_item(conn, cid, who(), item_id=iid, folder=f.get("folder") if f.get("folder") in FOLDER_NAMES else None,
                                label=(f.get("label") or "").strip() or None, help=(f.get("help") or "").strip() or None,
                                client_reason=it["client_reason"], internal_note=(f.get("internal_note") or "").strip() or None)
            store.log(conn, who(), "checklist edit", cid, detail=str(iid))
        elif action == "delete" and iid:
            portal_db.delete_item(conn, cid, iid)
            store.log(conn, who(), "checklist delete", cid, detail=str(iid))
        return redirect(url_for("checklist_admin", cid=cid) + (f"#i{iid}" if iid else ""))

    # ---------------------------------------------------------------- questions: send + threads
    @app.post("/demo/c/<room:cid>/requests/send")
    @access("staff")
    def send_request(cid):
        c = load(cid)
        text = (request.form.get("client_text") or "").strip()
        key = request.form.get("key") or ""
        if not text or not key:
            flash("Write the question the way the owner should read it before sending.")
            return redirect(url_for("requests", cid=cid))
        rid = portal_db.send_request(conn, cid, key, text, who(), request.form.get("source") or "auto")
        notify.new_request(conn, c, dedupe=f"request:{rid}")
        store.log(conn, who(), "request sent to owner", cid, detail=text[:200])
        return redirect(url_for("requests", cid=cid) + f"#q{rid}")

    @app.post("/demo/c/<room:cid>/requests/<int:rid>/message")
    @access("staff")
    def request_message(cid, rid):
        load(cid)
        r = portal_db.request_by_id(conn, rid)
        if not r or r["client_id"] != cid:
            abort(404)
        body = (request.form.get("body") or "").strip()
        vis = request.form.get("visibility")
        if vis not in ("internal", "client"):
            vis = "internal"                       # default: internal, never client by accident
        if vis == "client" and not r["sent_at"]:
            flash("Send the question to the owner first; until then every note stays internal.")
            vis = "internal"
        if body:
            portal_db.add_message(conn, cid, rid, who(), "staff", body, vis)
            store.log(conn, who(), "message " + ("to owner" if vis == "client" else "internal note"), cid,
                      detail=f"question {rid}")
        return redirect(url_for("requests", cid=cid) + f"#q{rid}")

    # ---------------------------------------------------------------- releases
    @app.get("/demo/c/<room:cid>/releases")
    @access("staff")
    def releases_admin(cid):
        c = load(cid)
        return render_template("releases.html", c=c, a=analysis.run(conn, cid, as_of_date()), active="releases_admin",
                               as_of=as_of_date(), releases=portal_db.releases(conn, cid), kinds=RELEASE_KINDS)

    @app.post("/demo/c/<room:cid>/releases")
    @access("staff")
    def release_create(cid):
        c = load(cid)
        kind = request.form.get("kind")
        if kind not in RELEASE_KINDS:
            abort(400)
        path = None
        if kind != "addback_results":
            a = analysis.run(conn, cid, as_of_date())
            if kind == "sell_ready_report":
                data = report.to_docx(a, c, who())
            else:
                content = briefing.build(a, c)
                if content["leaks"]:
                    flash("The buyer summary still contains names (" + ", ".join(content["leaks"]) + "). Fix that first.")
                    return redirect(url_for("releases_admin", cid=cid))
                data = briefing.to_docx(content)
            import uuid as _uuid
            path = uploads.store_bytes(cfg.data_dir, c["uid"] + "_releases", _uuid.uuid4().hex, data)
        rid = portal_db.add_release(conn, cid, kind, RELEASE_KINDS[kind], path, who())
        rel = portal_db.release(conn, rid)
        notify.released(conn, c, dedupe=f"release:{rel['id']}")
        store.log(conn, who(), "release", cid, detail=rel["title"])
        flash(f"Released {rel['title']} to the owner.")
        return redirect(url_for("releases_admin", cid=cid))

    @app.post("/demo/c/<room:cid>/releases/<int:rid>/unrelease")
    @access("staff")
    def release_withdraw(cid, rid):
        load(cid)
        r = portal_db.release(conn, rid)
        if not r or r["client_id"] != cid:
            abort(404)
        portal_db.unrelease(conn, rid, who())
        store.log(conn, who(), "unrelease", cid, detail=r["title"])
        flash(f"{r['title']} is no longer visible to the owner.")
        return redirect(url_for("releases_admin", cid=cid))

    @app.get("/demo/c/<room:cid>/releases/<int:rid>")
    @access("staff")
    def release_file(cid, rid):
        load(cid)
        r = portal_db.release(conn, rid)
        if not r or r["client_id"] != cid or not r["stored_path"]:
            abort(404)
        data = uploads.read_bytes(r["stored_path"])
        if data is None:
            abort(404)
        return Response(data, mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": f'attachment; filename="release_{rid}.docx"'})
