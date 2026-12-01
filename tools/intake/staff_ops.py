"""The staff hub: what is waiting on someone, across every room, and managing accounts. It reads the canonical records and
stores nothing of its own. Sensitive actions need a recent password (auth.fresh_required), and each one is logged.

On the public demo the staff login is shared, so real inquiries stay hidden (as on /pipeline) and account actions are off.
"""
from __future__ import annotations

from datetime import date

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user

from . import accounts, auth, config, inquiries, notify, offsite, portal_db, store
from .auth import access
from .staff_portal import owner_threads


def issue_invite(conn, cfg, cid: int, email: str, name: str, who: str, root: str, invite_path) -> str:
    """Create the invitation and queue its email. The raw token leaves here only in the sealed queue row and the
    return value (shown once to staff, only where no mail provider can carry it)."""
    token = portal_db.create_invite(conn, cid, email, name, who)
    inv = portal_db.invite_by_token(conn, token)
    url = accounts.link(cfg, invite_path(token), root)
    notify.send(conn, "invite", email, "Your Tieout portal invitation",
                f"Hello {name},\n\nTieout has set up a private portal for you. Use this link within 7 days to get started:\n\n"
                f"{notify.ACTION_MARK}\n\nThe link works once. If you weren't expecting this, you can ignore it.\n\nThe Tieout team\n",
                cid, action=url, action_expires=inv["expires_at"], sealer=notify.box(cfg))
    return url


def invite_refusal(conn, cfg, room: dict, email: str) -> str | None:
    """Why this invitation can't be created, if it can't."""
    if config.synthetic_only(cfg) and not room["is_synthetic"]:
        return "This server only holds SYNTHETIC rooms, so it can't invite anyone to a real one."
    if not room["is_synthetic"] and not config.real_uploads_open(cfg):
        return "This server isn't open for real records yet (docs/client-ready-handoff.md)."
    if cfg.demo_mode and not email.endswith((".example", ".test", "@example.com")):
        return "The public demo only takes made-up addresses (ending in .example or .test), because it can't send email or take real accounts."
    u = portal_db.user_by_email(conn, email)
    if u and u["role"] != "pending":
        return "That email already has an account. Invitations can't be used to take over an existing login."
    return None


def register(app, conn, cfg, leads):
    def who():
        return current_user.name

    def locked():
        if cfg.demo_mode:
            flash("Account actions are switched off on the public demo, because everyone shares its staff login.")
            return redirect(url_for("ops"))
        return None

    def rooms_for_assignment():
        rooms = store.clients(conn)
        return [c for c in rooms if c["is_synthetic"] or not config.synthetic_only(cfg)]

    @app.get("/ops")
    @access("staff")
    def ops():
        today = date.today()
        rooms = store.clients(conn)
        accts = portal_db.all_accounts(conn)
        documents, unanswered, waiting, blockers, releases = [], [], [], [], []
        for c in rooms:
            cid = c["id"]
            items = portal_db.checklist(conn, cid)
            documents += [dict(i, room=c) for i in items if i["status"] == "uploaded"]
            wait, ans = owner_threads(conn, cid)
            unanswered += [dict(r, room=c) for r in ans]
            waiting += [dict(r, room=c) for r in wait]
            releases += [dict(r, room=c) for r in portal_db.releases(conn, cid, active_only=True)]
            if not c["is_synthetic"] and portal_db.owners(conn, cid) and not store.engagement(conn, cid).get("nda_signed_on"):
                blockers.append({"room": c, "text": "An owner has access, but no signed NDA is recorded, so uploads stay closed."})
            for f in portal_db.files(conn, cid):
                if f.get("processing_error"):
                    blockers.append({"room": c, "text": f"“{f['original_name']}” couldn't be read automatically; open it and enter what's needed by hand."})
        invites = []
        for c in rooms:
            for i in portal_db.invites(conn, c["id"]):
                if not i["used_at"] and not i["revoked_at"]:
                    invites.append(dict(i, room=c, expired=i["expires_at"] < portal_db.now()))
        real_visible = not cfg.demo_mode
        real = leads.list(is_test=False) if real_visible else []
        test = leads.list(is_test=True)
        return render_template(
            "ops.html", accounts=accts, pending=[a for a in accts if a["role"] == "pending" and a["active"]],
            others=[a for a in accts if a["role"] != "pending" or not a["active"]], rooms=rooms_for_assignment(),
            documents=documents, unanswered=unanswered, waiting=waiting, blockers=blockers, invites=invites,
            failed_mail=notify.failed(conn), releases=sorted(releases, key=lambda r: r["released_at"], reverse=True)[:8],
            inquiries_due=[r for r in real if inquiries.needs_action(r, today)],
            tests_due=[r for r in test if inquiries.needs_action(r, today)], real_visible=real_visible, demo=cfg.demo_mode,
            problems=[] if cfg.demo_mode else config.opening_problems(cfg), me_id=current_user.id,
            backups=offsite.status(cfg.data_dir), show_backups=not cfg.demo_mode)

    def new_room_for(uid, business):
        """Create the client's own room as part of approving them, under the same rules as creating one from the
        data rooms page. Returns the room, or None (with a message) when this server may not hold it."""
        u = portal_db.user_by_id(conn, uid)
        # Check everything approval will check before making anything, so a refusal never leaves an empty room behind.
        if not u or u["role"] != "pending" or not u["active"]:
            flash("That account isn't waiting for approval.")
            return None
        if not u["email_verified_at"]:
            flash(f"{u['name']} hasn't confirmed their email yet, so they can't be approved.")
            return None
        if not business:
            flash(f"Type the business name for {u['name']}'s new room.")
            return None
        synthetic = "synthetic" in business.lower()
        if not synthetic and (cfg.demo_mode or cfg.deployment == "staging" or config.synthetic_only(cfg)):
            flash("This server only holds practice rooms: put SYNTHETIC in the business name.")
            return None
        if not synthetic and not config.real_uploads_open(cfg):
            flash("This server isn't open for real records yet, so it can't create a client's room.")
            return None
        cid = store.add_client(conn, business, who())
        store.log(conn, who(), "room created for approval", cid, detail=f"user {uid}")
        return store.client(conn, cid)

    @app.post("/ops/accounts/<int:uid>/approve")
    @access("staff")
    @auth.fresh_required
    def ops_approve(uid):
        if (r := locked()):
            return r
        # The room comes only from this signed-in staff member's decision, checked against what this server may hold.
        if request.form.get("room") == "new":
            c = new_room_for(uid, " ".join((request.form.get("business") or "").split())[:120])
            if c is None:
                return redirect(url_for("ops"))
        else:
            c = store.client_by_uid(conn, request.form.get("room") or "")
        if not c:
            flash("Choose a room first.")
            return redirect(url_for("ops"))
        if c["id"] not in {x["id"] for x in rooms_for_assignment()} or not (c["is_synthetic"] or config.real_uploads_open(cfg)):
            flash("This server can't assign anyone to that room.")
            store.log(conn, who(), "approval refused", c["id"], detail=f"user {uid}")
            return redirect(url_for("ops"))
        try:
            result = accounts.approve(conn, uid, c["id"], who())
        except accounts.Refused as exc:
            flash(str(exc))
            return redirect(url_for("ops"))
        u = portal_db.user_by_id(conn, uid)
        if result == "approved":
            notify.send(conn, "approved", u["email"], "Your Tieout workspace is ready",
                        "Hello,\n\nYour Tieout workspace is ready. Please sign in to see your next step.\n\nThe Tieout team\n",
                        c["id"], dedupe=f"approved:{uid}:{c['id']}")
            flash(f"{u['name']} now has access to {c['name']}.")
        else:
            flash(f"{u['name']} already had access to {c['name']}. Nothing changed.")
        return redirect(url_for("ops"))

    @app.post("/ops/accounts/<int:uid>/disable")
    @access("staff")
    @auth.fresh_required
    def ops_disable(uid):
        if (r := locked()):
            return r
        if uid == current_user.id:
            flash("You can't disable your own account.")
            return redirect(url_for("ops"))
        accounts.disable(conn, uid, who())
        flash("Account disabled. Their sessions ended and their links stopped working.")
        return redirect(url_for("ops"))

    @app.post("/ops/accounts/<int:uid>/enable")
    @access("staff")
    @auth.fresh_required
    def ops_enable(uid):
        if (r := locked()):
            return r
        accounts.enable(conn, uid, who())
        flash("Account enabled.")
        return redirect(url_for("ops"))

    @app.post("/ops/accounts/<int:uid>/send-reset")
    @access("staff")
    @auth.fresh_required
    def ops_send_reset(uid):
        if (r := locked()):
            return r
        u = portal_db.user_by_id(conn, uid)
        if u and u["active"]:
            accounts.mail_reset(conn, cfg, u, lambda raw: url_for("reset_password", token=raw), request.url_root)
            store.log(conn, who(), "password reset sent by staff", u["client_id"], detail=f"user {uid}")
            flash("Reset link queued. You don't see the link; it goes only to their email.")
        return redirect(url_for("ops"))

    @app.post("/ops/accounts/<int:uid>/reset-mfa")
    @access("staff")
    @auth.fresh_required
    def ops_reset_mfa(uid):
        if (r := locked()):
            return r
        why = (request.form.get("reason") or "").strip()[:150]
        if uid == current_user.id or not why:
            flash("Say how you confirmed it's them. Nobody can reset their own two-step sign-in here.")
            return redirect(url_for("ops"))
        u = portal_db.user_by_id(conn, uid)
        if u:
            accounts.remove_mfa(conn, uid, who(), why)
            accounts.mail_notice(conn, u, "Two-step sign-in was reset", "A Tieout staff member reset two-step sign-in on your account, at your request.")
            flash("Two-step sign-in removed, and their sessions ended.")
        return redirect(url_for("ops"))

    @app.post("/ops/invites/<int:iid>/resend")
    @access("staff")
    @auth.fresh_required
    def ops_invite_resend(iid):
        if (r := locked()):
            return r
        row = conn.execute("SELECT * FROM invites WHERE id=? AND used_at IS NULL", (iid,)).fetchone()
        if not row:
            flash("That invitation has been used or doesn't exist.")
            return redirect(url_for("ops"))
        room = store.client(conn, row["client_id"])
        refusal = invite_refusal(conn, cfg, room, row["email"])
        if refusal:
            flash(refusal)
            return redirect(url_for("ops"))
        # Only a hash exists, so "resend" means a new link, and the old one stops working.
        conn.execute("UPDATE invites SET revoked_at=? WHERE id=? AND revoked_at IS NULL", (portal_db.now(), iid))
        conn.commit()
        issue_invite(conn, cfg, room["id"], row["email"], row["name"], who(), request.url_root, lambda t: url_for("accept_invite", token=t))
        store.log(conn, who(), "invite resent", room["id"], detail=f"invite {iid}")
        flash("A new invitation is queued, and the old link no longer works.")
        return redirect(url_for("ops"))

    @app.post("/ops/invites/<int:iid>/revoke")
    @access("staff")
    def ops_invite_revoke(iid):
        conn.execute("UPDATE invites SET revoked_at=? WHERE id=? AND used_at IS NULL AND revoked_at IS NULL", (portal_db.now(), iid))
        conn.commit()
        store.log(conn, who(), "invite revoked", detail=f"invite {iid}")
        flash("Invitation cancelled.")
        return redirect(url_for("ops"))

    @app.post("/ops/mail/<int:mid>/retry")
    @access("staff")
    def ops_mail_retry(mid):
        problem = notify.retry(conn, mid)
        flash(problem or "Queued again.")
        if not problem:
            store.log(conn, who(), "email retried", detail=f"message {mid}")
        return redirect(url_for("ops"))
