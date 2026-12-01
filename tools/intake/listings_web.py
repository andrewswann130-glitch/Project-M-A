"""Marketplace routes: the public pages, the staff listing editor, and the seller's approval page.

Public pages (/marketplace, /marketplace/<id>) are read-only. They never write to the database, never log, answer
every request (404 and 429 included) with no-store headers, and are throttled in memory per client address so the
throttle itself can't become a way to write to or load the database. What may be shown is decided once, in
listings.VISIBLE_WHERE. Staff routes can change a listing; the owner can only approve or withdraw the listing of
the room they belong to (the room comes from the session, never from the request).
"""
from __future__ import annotations

import math
import time
from threading import Lock

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from . import auth, listings as L, portal, store
from .auth import access


class Limiter:
    """A token bucket per client address, in memory. Per process by design: it protects this process and writes nothing."""

    def __init__(self, capacity: float, per_minute: float, clock=time.monotonic, max_keys: int = 4096):
        self.capacity, self.rate, self.clock, self.max_keys = capacity, per_minute / 60.0, clock, max_keys
        self.state: dict[str, tuple[float, float]] = {}
        self.lock = Lock()

    def allow(self, key: str) -> bool:
        now = self.clock()
        with self.lock:
            tokens, then = self.state.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - then) * self.rate)
            ok = tokens >= 1
            if len(self.state) >= self.max_keys and key not in self.state:
                full = [k for k, (t, ts) in self.state.items() if t + (now - ts) * self.rate >= self.capacity]
                for k in full or list(self.state)[: self.max_keys // 4]:
                    del self.state[k]
            self.state[key] = (tokens - 1 if ok else tokens, now)
            return ok


PUBLIC_ENDPOINTS = ("marketplace", "marketplace_listing")


def _number(raw) -> float | None:
    s = (raw or "").strip().replace(",", "").replace("$", "")
    if not s:
        return None
    v = float(s)
    if not math.isfinite(v) or abs(v) > 1e10:
        raise ValueError
    return v


def _specs(form) -> dict:
    return {m: {"mode": form.get(f"{m}_mode") or "hidden", "source": form.get(f"{m}_source") or "entry",
                "entry": form.get(f"{m}_entry"), "year": form.get(f"{m}_year"), "band": form.get(f"{m}_band")}
            for m in L.METRICS}


def _fields(form) -> dict:
    return {k: form.get(k) for k in ("headline", "summary", "industry", "region", "established")}


def _form_from(rev: dict) -> dict:
    out = {k: ("" if rev[k] is None else str(rev[k])) for k in ("headline", "summary", "industry", "region", "established")}
    for m in L.METRICS:
        out[f"{m}_mode"] = rev[f"{m}_mode"]
        out[f"{m}_source"] = "derived" if rev[f"{m}_source_kind"] == "derived" else "entry"
        out[f"{m}_entry"] = "" if rev[f"{m}_source_kind"] != "synthetic_entry" or rev[f"{m}_source_amount"] is None \
            else f"{rev[f'{m}_source_amount']:.0f}"
        out[f"{m}_year"] = "" if rev[f"{m}_year"] is None else str(rev[f"{m}_year"])
        out[f"{m}_band"] = "" if rev[f"{m}_low"] is None else f"{rev[f'{m}_high'] - rev[f'{m}_low']:.0f}"
    return out


def register(app, conn, cfg, helpers):
    as_of_date = helpers["as_of_date"]
    page_limit = Limiter(capacity=30, per_minute=60)
    miss_limit = Limiter(capacity=10, per_minute=10)
    app.extensions["marketplace_limiters"] = (page_limit, miss_limit)

    def who() -> str:
        return current_user.name

    # ------------------------------------------------------------ public, read-only
    @app.after_request
    def _no_store(resp):
        if request.endpoint in PUBLIC_ENDPOINTS:
            resp.headers["Cache-Control"] = "no-store, max-age=0"
            resp.headers["Pragma"] = "no-cache"
            resp.headers["X-Robots-Tag"] = "noindex, nofollow"
            resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

    def too_many():
        return render_template("error.html", code=429, title="Too many requests",
                               text="Please wait a moment before searching again."), 429, {"Retry-After": "30"}

    @app.get("/marketplace")
    @access("public")
    def marketplace():
        if not page_limit.allow(auth.client_ip()):
            return too_many()
        args, notes = request.args, []
        mins, maxs = {}, {}
        for m in L.METRICS:
            for bucket, key in ((mins, f"{m}_min"), (maxs, f"{m}_max")):
                try:
                    v = _number(args.get(key))
                except ValueError:
                    notes.append(f"“{args.get(key, '')[:20]}” isn't a number, so that filter was ignored.")
                    continue
                if v is not None:
                    bucket[m] = v
        sort = args.get("sort", "newest")
        sort = sort if sort in L.SORTS else "newest"
        shown = dict(q=args.get("q", "")[:80], industry=args.get("industry", "")[:60], region=args.get("region", "")[:60], sort=sort,
                     **{f"{m}_min": args.get(f"{m}_min", "")[:20] for m in L.METRICS},
                     **{f"{m}_max": args.get(f"{m}_max", "")[:20] for m in L.METRICS})
        results = L.search(conn, q=shown["q"], industry=shown["industry"], region=shown["region"],
                           minimums=mins, maximums=maxs, sort=sort)
        facets = L.facets(conn)
        return render_template("marketplace.html", results=results, f=shown, notes=notes, facets=facets,
                               sorts=L.SORTS, capped=len(results) >= L.MAX_RESULTS, metrics=L.METRIC_LABELS,
                               has_published=bool(results or facets["industry"] or facets["region"]),
                               results_url=url_for("marketplace", **shown))

    @app.get("/marketplace/<pid>")
    @access("public")
    def marketplace_listing(pid):
        if not page_limit.allow(auth.client_ip()):
            return too_many()
        item = L.public_listing(conn, pid)
        if item is None:
            if not miss_limit.allow(auth.client_ip()):
                return too_many()
            abort(404)
        # Only known search fields can become a return link. In particular, request arguments
        # such as _external or a caller-provided URL must never influence its destination.
        keys = ("q", "industry", "region", "sort", "revenue_min", "revenue_max", "sde_min", "sde_max")
        back_filters = {key: request.args[key][:80] for key in keys if request.args.get(key)}
        if "sort" in back_filters and back_filters["sort"] not in L.SORTS:
            back_filters["sort"] = "newest"
        return render_template("marketplace_listing.html", item=item, metrics=L.METRIC_LABELS,
                               results_url=url_for("marketplace", **back_filters))

    # ------------------------------------------------------------ staff
    def listing_or_404(pid):
        lst = L.listing_by_public_id(conn, pid)
        if not lst:
            abort(404)
        return lst

    def sure() -> bool:
        return request.form.get("confirm") == "yes"

    def back(pid):
        return redirect(url_for("staff_listing", pid=pid))

    def synthetic_rooms():
        out = []
        for c in store.clients(conn):
            if not c["is_synthetic"]:
                continue
            out.append(dict(c, listing=L.listing_for_client(conn, c["id"]), cert=L.active_certification(conn, c["id"])))
        return out

    @app.get("/staff/marketplace")
    @access("staff")
    def staff_marketplace():
        return render_template("staff_marketplace.html", listings=L.all_listings(conn), rooms=synthetic_rooms(),
                               cert_statement=L.CERT_STATEMENT, active="marketplace")

    @app.post("/staff/marketplace/certify/<room:cid>")
    @access("staff")
    @auth.fresh_required
    def staff_listing_certify(cid):
        if not sure():
            flash("Tick the box to certify that the room is SYNTHETIC.")
            return redirect(url_for("staff_marketplace"))
        try:
            L.certify_synthetic(conn, cid, current_user.id)
            store.log(conn, who(), "certified room synthetic for marketplace", cid)
            flash("Certified as SYNTHETIC. The room can now have a marketplace listing.")
        except L.ListingError as e:
            flash(str(e))
        return redirect(url_for("staff_marketplace"))

    @app.post("/staff/marketplace/revoke/<room:cid>")
    @access("staff")
    @auth.fresh_required
    def staff_listing_revoke(cid):
        if not sure():
            flash("Tick the box to revoke the certification.")
            return redirect(url_for("staff_marketplace"))
        try:
            L.revoke_certification(conn, cid, current_user.id)
            store.log(conn, who(), "revoked marketplace certification", cid)
            flash("Certification revoked. The room's listing is off the marketplace.")
        except L.ListingError as e:
            flash(str(e))
        return redirect(url_for("staff_marketplace"))

    def editor(lst, rev, form, error=None, status=200, c=None):
        return render_template("staff_listing.html", lst=lst, rev=rev, form=form, error=error, room=c, bands=L.BANDS,
                               metrics=L.METRIC_LABELS, modes=L.MODES, active="marketplace",
                               preview=L.public_view(rev) if rev else None,
                               ap=L.approvals(conn, lst["id"], rev) if lst and rev else None,
                               events=L.events(conn, lst["id"]) if lst else [], consent=L.CONSENT_TEXT), status

    @app.get("/staff/marketplace/new/<room:cid>")
    @access("staff")
    def staff_listing_new(cid):
        c = store.client(conn, cid) or abort(404)
        if not L.active_certification(conn, cid):
            flash("Certify the room as SYNTHETIC before writing a listing.")
            return redirect(url_for("staff_marketplace"))
        existing = L.listing_for_client(conn, cid)
        if existing:
            return back(existing["public_id"])
        prof = store.profile(conn, cid)
        form = {"industry": (prof or {}).get("industry") or "", "region": (prof or {}).get("region") or "",
                "established": (prof or {}).get("founded") or ""}
        return render_template("staff_listing.html", lst=None, rev=None, form=form, error=None, room=c, bands=L.BANDS,
                               metrics=L.METRIC_LABELS, modes=L.MODES, active="marketplace", preview=None, ap=None,
                               events=[], consent=L.CONSENT_TEXT)

    @app.post("/staff/marketplace/new/<room:cid>")
    @access("staff")
    def staff_listing_create(cid):
        c = store.client(conn, cid) or abort(404)
        try:
            lst = L.create_listing(conn, cid, current_user.id, _fields(request.form), _specs(request.form), as_of_date())
        except L.ListingError as e:
            return render_template("staff_listing.html", lst=None, rev=None, form=request.form, error=str(e), room=c,
                                   bands=L.BANDS, metrics=L.METRIC_LABELS, modes=L.MODES, active="marketplace",
                                   preview=None, ap=None, events=[], consent=L.CONSENT_TEXT), 400
        store.log(conn, who(), "listing drafted", cid, detail=lst["public_id"])
        flash("Draft saved. Check the preview, then send it to the seller.")
        return back(lst["public_id"])

    @app.get("/staff/marketplace/<pid>")
    @access("staff")
    def staff_listing(pid):
        lst = listing_or_404(pid)
        rev = L.revision(conn, lst["id"])
        return editor(lst, rev, _form_from(rev), c=store.client(conn, lst["client_id"]))

    @app.post("/staff/marketplace/<pid>/save")
    @access("staff")
    def staff_listing_save(pid):
        lst = listing_or_404(pid)
        try:
            L.save_revision(conn, lst["id"], current_user.id, _fields(request.form), _specs(request.form), as_of_date())
        except L.ListingError as e:
            return editor(lst, L.revision(conn, lst["id"]), request.form, str(e), 400, store.client(conn, lst["client_id"]))
        store.log(conn, who(), "listing revised", lst["client_id"], detail=pid)
        flash("New revision saved. The listing is a draft again and off the marketplace until it is approved.")
        return back(pid)

    def step(pid, fn, done, log_action, *args):
        lst = listing_or_404(pid)
        try:
            fn(conn, lst["id"], current_user.id, *args)
            store.log(conn, who(), log_action, lst["client_id"], detail=pid)
            flash(done)
        except L.ListingError as e:
            flash(str(e))
        return back(pid)

    @app.post("/staff/marketplace/<pid>/submit")
    @access("staff")
    def staff_listing_submit(pid):
        return step(pid, L.submit_for_seller, "Sent to the seller for approval.", "listing sent to seller")

    @app.post("/staff/marketplace/<pid>/approve")
    @access("staff")
    def staff_listing_approve(pid):
        if not sure():
            flash("Tick the box to approve this exact text.")
            return back(pid)
        return step(pid, L.staff_approve, "Staff approval recorded.", "listing staff-approved")

    @app.post("/staff/marketplace/<pid>/publish")
    @access("staff")
    @auth.fresh_required
    def staff_listing_publish(pid):
        if not sure():
            flash("Tick the box to publish.")
            return back(pid)
        return step(pid, L.publish, "Published. It will leave the marketplace in 7 days unless rechecked.",
                    "listing published", as_of_date())

    @app.post("/staff/marketplace/<pid>/recheck")
    @access("staff")
    def staff_listing_recheck(pid):
        lst = listing_or_404(pid)
        try:
            found = L.recheck(conn, lst["id"], current_user.id, as_of_date())
            flash("The records changed, so the listing was taken down for review." if found
                  else "Sources unchanged. The 7-day clock restarted.")
        except L.ListingError as e:
            flash(str(e))
        return back(pid)

    @app.post("/staff/marketplace/<pid>/withdraw")
    @access("staff")
    def staff_listing_withdraw(pid):
        lst = listing_or_404(pid)
        if not sure():
            flash("Tick the box to withdraw. A withdrawn listing can't be brought back.")
            return back(pid)
        try:
            L.withdraw(conn, lst["id"], current_user.id, "staff", request.form.get("reason", ""))
            store.log(conn, who(), "listing withdrawn", lst["client_id"], detail=pid)
            flash("Withdrawn.")
        except L.ListingError as e:
            flash(str(e))
        return back(pid)

    @app.post("/staff/marketplace/<pid>/flag")
    @access("staff")
    def staff_listing_flag(pid):
        lst = listing_or_404(pid)
        try:
            L.flag(conn, lst["id"], current_user.id, request.form.get("metric", ""), request.form.get("reason", ""))
            flash("Flagged. The listing stays off the marketplace until a new revision is approved.")
        except L.ListingError as e:
            flash(str(e))
        return back(pid)

    # ------------------------------------------------------------ the seller's own room
    def owner_ctx(**extra):
        c = auth.portal_room(conn)
        return dict(room={"name": c["name"], "synthetic": bool(c["is_synthetic"])}, active="marketplace",
                    viewing_as=current_user.is_staff, contact=portal.contact(), demo_mode=cfg.demo_mode, me=current_user.name,
                    questions_waiting=0, **extra), c

    @app.get("/portal/marketplace")
    @access("owner")
    def portal_marketplace():
        ctx, c = owner_ctx()
        lst = L.listing_for_client(conn, c["id"])
        rev = L.revision(conn, lst["id"]) if lst else None
        return render_template("portal/marketplace.html", lst=lst, rev=rev, preview=L.public_view(rev) if rev else None,
                               ap=L.approvals(conn, lst["id"], rev) if rev else None, consent=L.CONSENT_TEXT,
                               metrics=L.METRIC_LABELS, **ctx)

    @app.post("/portal/marketplace/approve")
    @access("owner")
    def portal_marketplace_approve():
        c = auth.portal_room(conn)
        if request.form.get("consent") != "yes":
            flash("Tick the box to confirm you approve exactly what is shown.")
            return redirect(url_for("portal_marketplace"))
        try:
            L.seller_approve(conn, c["id"], current_user.id, request.form.get("shown_hash", ""))
            store.log(conn, who(), "listing approved by seller", c["id"])
            flash("Thank you. Your approval is recorded. The Tieout team will review it before anything is shown.")
        except L.ListingError as e:
            flash(str(e))
        return redirect(url_for("portal_marketplace"))

    @app.post("/portal/marketplace/withdraw")
    @access("owner")
    def portal_marketplace_withdraw():
        c = auth.portal_room(conn)
        lst = L.listing_for_client(conn, c["id"])
        if request.form.get("confirm") != "yes" or not lst:
            flash("Tick the box to withdraw your listing.")
            return redirect(url_for("portal_marketplace"))
        try:
            L.withdraw(conn, lst["id"], current_user.id, "owner", "withdrawn by the seller")
            store.log(conn, who(), "listing withdrawn by seller", c["id"])
            flash("Your listing is withdrawn and no longer shown.")
        except L.ListingError as e:
            flash(str(e))
        return redirect(url_for("portal_marketplace"))

    @app.context_processor
    def marketplace_tab():
        # The seller's Marketplace tab appears only when their room has a listing; nothing else changes for anyone.
        has = False
        if current_user.is_authenticated and current_user.is_owner and current_user.client_id:
            has = L.listing_for_client(conn, current_user.client_id) is not None
        return {"owner_has_listing": has}

    @app.cli.command("seed-listings")
    def seed_listings():
        """Publish SYNTHETIC practice listings for several invented businesses (demo mode only)."""
        import click
        from . import listings_demo
        if not cfg.demo_mode:
            raise click.ClickException("Practice listings are only created in demo mode.")
        click.echo(f"Added {listings_demo.seed(conn)} synthetic listing(s).")

    @app.cli.command("recheck-listings")
    def recheck_listings():
        """Recheck every published listing's sources once (run it at least daily; a listing lapses after 7 days)."""
        import click
        from datetime import date
        from . import demo
        click.echo(str(L.recheck_all(conn, demo.as_of() if cfg.demo_mode else date.today())))
