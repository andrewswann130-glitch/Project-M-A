"""The site's own stylesheets and scripts, served from a fixed allow-list.

The app runs with Flask(static_folder=None) so nothing on disk is served by accident (uploads,
databases, config). This module adds back exactly the files listed in ASSETS and nothing else:
the URL name is looked up in the dict, never joined onto a path, so "../intake.db" or any other
name is a 404. Each URL carries a content hash (?v=...), so browsers can cache the file for a year
and still pick up a new version the moment it changes.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from flask import Response, abort, request

from .auth import access

HERE = Path(__file__).resolve().parent / "assets"

# URL name -> (file in tools/intake/assets/, content type). Nothing outside this dict is served.
ASSETS = {
    "tieout.css": ("tieout.css", "text/css; charset=utf-8"),     # shared tokens + components
    "app.css": ("app.css", "text/css; charset=utf-8"),           # staff data room
    "site.css": ("site.css", "text/css; charset=utf-8"),         # public pages
    "portal.css": ("portal.css", "text/css; charset=utf-8"),     # owner portal
    "marketplace.css": ("marketplace.css", "text/css; charset=utf-8"),  # marketplace pages (public, staff, seller)
    "app.js": ("app.js", "text/javascript; charset=utf-8"),      # staff shell, index, viewer
    "inter-latin.woff2": ("inter-latin.woff2", "font/woff2"),
    "og-image.png": ("images/og-image.png", "image/png"),                           # social share card, rendered from the site's own type                       # body type (docs/image-sources.md)
    # Photographs (docs/image-sources.md), resized to 1800px wide. Flat URL names; the files sit in images/.
    "photo-storefront.jpg": ("images/landing-storefront.jpg", "image/jpeg"),
    "photo-handshake.jpg": ("images/landing-handshake.jpg", "image/jpeg"),
    "photo-tax-review.jpg": ("images/hero-tax-review.jpg", "image/jpeg"),
    "photo-shop-owner.jpg": ("images/demo-shop-owner.jpg", "image/jpeg"),
    "photo-tax-docs.jpg": ("images/demo-tax-docs.jpg", "image/jpeg"),
    "photo-cafe.jpg": ("images/marketplace-cafe.jpg", "image/jpeg"),
    "photo-night-shop.jpg": ("images/marketplace-night-shop.jpg", "image/jpeg"),
}


def _load() -> dict[str, tuple[bytes, str, str]]:
    out = {}
    for name, (fname, mime) in ASSETS.items():
        data = (HERE / fname).read_bytes()
        out[name] = (data, mime, hashlib.sha256(data).hexdigest()[:12])
    return out


def register(app):
    cache = {"files": _load()}

    def files():
        # Re-read on every request in debug / template-reload mode, so CSS edits show at once locally.
        if app.debug or app.config.get("TEMPLATES_AUTO_RELOAD"):
            cache["files"] = _load()
        return cache["files"]

    @app.get("/assets/<name>")
    @access("public")
    def asset(name):
        f = files().get(name)
        if f is None:
            abort(404)
        data, mime, version = f
        immutable = request.args.get("v") == version
        return Response(data, content_type=mime, headers={
            "Cache-Control": "public, max-age=31536000, immutable" if immutable else "no-cache",
            "X-Content-Type-Options": "nosniff"})

    @app.template_global()
    def asset_url(name: str) -> str:
        f = files().get(name)
        if f is None:
            raise KeyError(f"unknown asset {name!r}; add it to assets.ASSETS")
        return f"/assets/{name}?v={f[2]}"
