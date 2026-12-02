"""The design system's colors stay readable, and the old identity stays gone."""
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
CSS = (REPO / "tools/intake/assets/tieout.css").read_text(encoding="utf-8")
ALL_CSS = "".join((REPO / "tools/intake/assets" / n).read_text(encoding="utf-8") for n in ("tieout.css", "site.css", "app.css", "portal.css"))
TOKENS = dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})", CSS))


def _lum(hex_color):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return .2126 * ch(r) + .7152 * ch(g) + .0722 * ch(b)


def _ratio(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + .05) / (lo + .05)


@pytest.mark.parametrize("fg, bg", [
    ("text", "surface"), ("text", "bg"), ("text-2", "surface"), ("text-2", "bg"), ("text-3", "surface"), ("text-3", "bg"), ("text-3", "surface-2"),
    ("link", "surface"), ("link", "bg"), ("accent-2", "accent-bg"), ("on-ink", "ink"), ("on-ink-2", "ink"), ("accent-on-ink", "ink"),
    ("ok", "ok-bg"), ("warn", "warn-bg"), ("bad", "bad-bg"), ("bad", "surface"), ("info", "info-bg"), ("text", "bad-bg"), ("text", "warn-bg")])
def test_text_colors_meet_wcag_aa(fg, bg):
    assert _ratio(TOKENS[fg], TOKENS[bg]) >= 4.5, (fg, bg, round(_ratio(TOKENS[fg], TOKENS[bg]), 2))


def test_white_on_the_action_color_meets_wcag_aa():
    assert _ratio("#ffffff", TOKENS["accent"]) >= 4.5 and _ratio("#ffffff", TOKENS["accent-2"]) >= 4.5


def test_form_borders_are_visible_against_their_ground():
    assert _ratio(TOKENS["control-line"], TOKENS["surface"]) >= 3


@pytest.mark.parametrize("gone", ["--serif", "--brass", "--bg-warm", "Source Serif", "Public Sans", "hero-store", "fonts.googleapis"])
def test_the_previous_identity_is_gone(gone):
    templates = "".join(p.read_text(encoding="utf-8") for p in (REPO / "tools/intake/templates").rglob("*.html"))
    assert gone not in ALL_CSS and gone not in templates


def test_fonts_are_allow_listed_and_self_hosted(tmp_path):
    from intake import assets
    assert assets.ASSETS["inter-latin.woff2"][1] == "font/woff2" and assets.ASSETS["instrument-sans-latin.woff2"][1] == "font/woff2"
    assert 'url("/assets/inter-latin.woff2")' in CSS and "font-display: swap" in CSS


# The public homepage and sample report (body.site.ed in site.css) use their own ivory, ink and green.
SITE_CSS = (REPO / "tools/intake/assets/site.css").read_text(encoding="utf-8")
ED = dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})", SITE_CSS.split("body.site.ed {", 1)[1].split("}", 1)[0]))


@pytest.mark.parametrize("fg, bg", [
    ("text", "bg"), ("text", "surface"), ("text", "surface-2"), ("text-2", "bg"), ("text-2", "surface"), ("text-2", "surface-2"),
    ("text-3", "bg"), ("text-3", "surface"), ("text-3", "surface-2"), ("link", "bg"), ("link", "surface"),
    ("ok", "ok-bg"), ("warn", "warn-bg"), ("bad", "bad-bg"), ("bad", "surface"), ("text", "warn-bg"), ("text-2", "warn-bg"),
    ("on-ink", "ink"), ("on-ink-2", "ink")])
def test_homepage_and_sample_report_colors_meet_wcag_aa(fg, bg):
    assert _ratio(ED[fg], ED[bg]) >= 4.5, (fg, bg, round(_ratio(ED[fg], ED[bg]), 2))


def test_homepage_action_color_and_field_borders_hold_up():
    assert _ratio("#ffffff", ED["accent"]) >= 4.5 and _ratio("#ffffff", ED["accent-2"]) >= 4.5
    assert _ratio(ED["control-line"], ED["surface"]) >= 3
