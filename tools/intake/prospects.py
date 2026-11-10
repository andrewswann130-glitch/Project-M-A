"""Staff queue for readiness-check requests: who needs a response, what's next, who's responsible,
and what has become an engagement.

The inquiry row (inquiries.py) holds only follow-up facts. Onboarding progress is never stored here:
it's read from the room's own records each time, so this page can't disagree with them.

Who sees what. The public demo's staff login is published, and that deployment's inquiry database
holds real people. So on a demo deployment a staff login sees test inquiries only; real ones need
the admin password. On a non-demo deployment, staff see both, kept apart.
"""
from __future__ import annotations

import re
from datetime import date

from flask import Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from . import config, inquiries, ledger, portal_db, store
from .auth import access

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ROOM_STAGES = ("qualified", "scope_sent", "engaged")     # a room comes after a fit has been established


def _room_by_uid(conn, uid: str | None) -> dict | None:
    if not uid:
        return None
    r = conn.execute("SELECT * FROM clients WHERE uid=?", (uid,)).fetchone()
    return dict(r) if r else None


def onboarding(conn, row: dict) -> list[dict]:
    """Each step and whether the canonical record says it happened. Nothing here is ticked by hand."""
    c = _room_by_uid(conn, row.get("room_uid"))
    e = store.engagement(conn, c["id"]) if c else {}
    invited = bool(c and (portal_db.invites(conn, c["id"]) or portal_db.owners(conn, c["id"])))
    checklist = portal_db.checklist(conn, c["id"]) if c else []
    received = store.documents(conn, c["id"]) if c else []
    return [
        {"label": "Staff member assigned", "done": bool(row.get("assigned_to")), "source": row.get("assigned_to") or "This inquiry"},
        {"label": "Room created", "done": bool(c), "source": c["name"] if c else "Data rooms"},
        {"label": "Fee recorded", "done": bool(e.get("fee")), "source": "Business overview, engagement"},
        {"label": "NDA signed", "done": bool(e.get("nda_signed_on")), "source": e.get("nda_signed_on") or "Business overview, engagement"},
        {"label": "Engagement letter signed", "done": bool(e.get("letter_signed_on")), "source": e.get("letter_signed_on") or "Business overview, engagement"},
        {"label": "Owner invited", "done": invited, "source": "Client portal"},
        {"label": "Initial records requested", "done": invited and bool(checklist), "source": f"{len(checklist)} checklist items" if c else "Owner checklist"},
        {"label": "First records received", "done": bool(received), "source": f"{len(received)} documents" if c else "Documents"},
    ]


def results(conn, real: list[dict], today: date) -> dict:
    """Actuals only, derived from records. Nothing here is a counter someone maintains."""
    rooms = [(r, _room_by_uid(conn, r["room_uid"])) for r in real if r.get("room_uid")]
    rooms = [(r, c) for r, c in rooms if c]
    started = [c for _, c in rooms if store.engagement(conn, c["id"]).get("letter_signed_on")]
    return {
        "by_stage": [(label, sum(r["stage"] == k for r in real)) for k, label in inquiries.STAGES.items()],
        "total": len(real),
        "awaiting": sum(inquiries.needs_action(r, today) for r in real),
        "unanswered": sum(r["stage"] == "new" and not r.get("last_contact_on") for r in real),
        "started": len(started),
        "released": sum(len(portal_db.releases(conn, c["id"], active_only=True)) for c in started),
        "hours": sum(e["minutes"] for c in started for e in store.time_entries(conn, c["id"])) / 60,
    }


def register(app, conn, cfg, leads, admin_ok):
    def viewer() -> dict | Response:
        """Who is looking. Owners never get in; a demo staff login can't see real people."""
        admin = admin_ok()
        staff = current_user.is_authenticated and current_user.is_staff
        basic = cfg.admin_password and not config.must_be_strict(cfg)
        if not staff and not admin or (request.args.get("admin") and not admin and basic):
            if basic:
                return Response("Sign in to see inquiries.", 401, {"WWW-Authenticate": 'Basic realm="Tieout admin", charset="UTF-8"'})
            return redirect(url_for("login", next=request.path))
        return {"who": current_user.name if staff else "Admin", "real": admin or not cfg.demo_mode, "admin": admin}

    def load(iid: int, me: dict) -> dict:
        row = leads.get(iid)
        if not row or not (row["is_test"] or me["real"]):
            abort(404)
        return row

    def staff_names() -> list[str]:
        return [r["name"] for r in conn.execute("SELECT name FROM users WHERE role='staff' AND active=1 ORDER BY name")]

    def onboarding_block(row: dict) -> str | None:
        """Why this inquiry can't get a room yet, if it can't."""
        if row["stage"] not in ROOM_STAGES:
            return "Qualify the inquiry before creating a room."
        if not row["is_test"] and (cfg.demo_mode or cfg.deployment != "real-client" or not config.must_be_strict(cfg) or not config.accounts_open(cfg)):
            return ("Real records can't be onboarded here. This needs the real-client deployment, open under its checks "
                    "(docs/runbook-real-client.md).")
        return None

    @app.get("/pipeline")
    @access("staff_or_admin")  # enforce() refuses owners; viewer() requires a staff login or the admin password
    def pipeline():
        me = viewer()
        if isinstance(me, Response) or not isinstance(me, dict):
            return me
        today = date.today()
        real = leads.list(is_test=False) if me["real"] else []
        test = leads.list(is_test=True)
        queue = lambda rows: sorted((r for r in rows if inquiries.needs_action(r, today)), key=lambda r: r["follow_up_on"] or r["created_at"])   # noqa: E731
        rest = lambda rows: [r for r in rows if not inquiries.needs_action(r, today) and r["stage"] not in ("engaged", "closed")]   # noqa: E731
        return render_template("pipeline.html", me_view=me, stages=inquiries.STAGES, roles=inquiries.ROLES, bands=inquiries.REVENUE_BANDS,
                               queue=queue(real), rest=rest(real), done=[r for r in real if r["stage"] in ("engaged", "closed")],
                               test=test, can_ask_admin=cfg.demo_mode and bool(cfg.admin_password) and not me["admin"], today=today)

    @app.get("/pipeline/results")
    @access("staff_or_admin")
    def pipeline_results():
        me = viewer()
        if not isinstance(me, dict):
            return me
        real = leads.list(is_test=False) if me["real"] else []
        return render_template("pipeline_results.html", me_view=me, r=results(conn, real, date.today()), n_test=len(leads.list(is_test=True)),
                               money=ledger.load(), conversations=ledger.conversations_logged())

    @app.get("/pipeline/<int:iid>")
    @access("staff_or_admin")
    def pipeline_detail(iid):
        me = viewer()
        if not isinstance(me, dict):
            return me
        row = load(iid, me)
        name = me["who"] if me["who"] != "Admin" else "[your name]"
        return render_template("pipeline_detail.html", me_view=me, r=row, stages=inquiries.STAGES, roles=inquiries.ROLES, bands=inquiries.REVENUE_BANDS,
                               q_fields=inquiries.QUALIFICATION, staff=staff_names(), steps=onboarding(conn, row), room=_room_by_uid(conn, row["room_uid"]),
                               block=onboarding_block(row), drafts=inquiries.drafts(row, name),
                               rooms=[c for c in store.clients(conn) if bool(c["is_synthetic"]) == bool(row["is_test"])])

    @app.post("/pipeline/<int:iid>")
    @access("staff_or_admin")
    def pipeline_save(iid):
        me = viewer()
        if not isinstance(me, dict):
            return me
        row = load(iid, me)
        f = request.form
        stage = f.get("stage") or row["stage"]
        if stage not in inquiries.STAGES:
            abort(400)
        fields = {k: (f.get(k) or "").strip()[:1000] or None for k in ("assigned_to", "next_action", "closed_reason", *inquiries.QUALIFICATION)}
        follow = (f.get("follow_up_on") or "").strip()
        if follow and not DATE_RE.match(follow):
            flash("Use a real date for the follow-up.")
            return redirect(url_for("pipeline_detail", iid=iid))
        fields["follow_up_on"] = follow or None
        if stage == "closed" and not fields["closed_reason"]:
            flash("Write why this inquiry is closed.")
            return redirect(url_for("pipeline_detail", iid=iid))
        if stage == "engaged":
            room = _room_by_uid(conn, row["room_uid"])
            if not room or not store.engagement(conn, room["id"]).get("letter_signed_on"):
                flash("Engaged needs a linked room with a signed engagement letter recorded on it.")
                return redirect(url_for("pipeline_detail", iid=iid))
        leads.update(iid, stage=stage, **fields)
        store.log(conn, me["who"], "update inquiry", detail=f"inquiry {iid}: {stage}")
        flash("Saved.")
        return redirect(url_for("pipeline_detail", iid=iid))

    @app.post("/pipeline/<int:iid>/contact")
    @access("staff_or_admin")
    def pipeline_contact(iid):
        """A person says they contacted the prospect. Generating or copying a draft never does this."""
        me = viewer()
        if not isinstance(me, dict):
            return me
        load(iid, me)
        on = (request.form.get("last_contact_on") or "").strip()
        if not DATE_RE.match(on):
            flash("Enter the date you contacted them.")
            return redirect(url_for("pipeline_detail", iid=iid))
        leads.update(iid, last_contact_on=on)
        store.log(conn, me["who"], "record inquiry contact", detail=f"inquiry {iid}: {on}")
        flash("Contact recorded.")
        return redirect(url_for("pipeline_detail", iid=iid))

    @app.post("/pipeline/<int:iid>/room")
    @access("staff_or_admin")
    def pipeline_room(iid):
        """Create or link this inquiry's room, deliberately. Retrying does nothing new."""
        me = viewer()
        if not isinstance(me, dict):
            return me
        row = load(iid, me)
        back = redirect(url_for("pipeline_detail", iid=iid))
        if row["room_uid"]:
            flash("This inquiry already has a room. Nothing new was created.")
            return back
        block = onboarding_block(row)
        if block:
            flash(block)
            return back
        uid = (request.form.get("room_uid") or "").strip()
        if uid:
            c = _room_by_uid(conn, uid)
            if not c or bool(c["is_synthetic"]) != bool(row["is_test"]):
                flash("That room can't be linked: test inquiries use SYNTHETIC rooms, and real inquiries use real ones.")
                return back
            if leads.room_taken(uid):
                flash("That room already belongs to another inquiry.")
                return back
        else:
            name = (request.form.get("room_name") or "").strip()[:120]
            synthetic = "synthetic" in name.lower()
            if not name or synthetic != bool(row["is_test"]):
                flash("Name the room. Test inquiries need SYNTHETIC in the name, and real inquiries must not have it.")
                return back
            uid = store.client(conn, store.add_client(conn, name, me["who"]))["uid"]
        leads.update(iid, room_uid=uid)
        store.log(conn, me["who"], "link inquiry to room", detail=f"inquiry {iid}")
        flash("Room linked. Onboarding continues in the room.")
        return back
