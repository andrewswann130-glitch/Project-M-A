"""The public sample report: synthetic, derived from the pipeline, and unable to reach any room."""
from __future__ import annotations

import io
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

import docx  # noqa: E402

from intake import analysis, demo, exhibit, sample, store  # noqa: E402
from test_intake import _site  # noqa: E402

FORBIDDEN = r"(?i)\b(audit\w*|review\w*|compilation\w*)"


def _text(data: bytes) -> tuple[str, list[str]]:
    d = docx.Document(io.BytesIO(data))
    body = [p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells]
    heads = [p.text for s in d.sections for part in (s.header, s.footer) for p in part.paragraphs]
    return "\n".join(body), heads


def test_a_signed_out_visitor_gets_the_labeled_sample():
    app, web, _ = _site(demo=False)
    client = app.test_client()
    r = client.get("/sample-report")
    page = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "SYNTHETIC" in page and "fictitious" in page and "ESTIMATE" in page and "Request a readiness check" in page
    text = re.sub(r"<[^>]+>", " ", page)
    assert not re.findall(FORBIDDEN, text), re.findall(FORBIDDEN, text)
    assert "no assurance" in text


def test_figures_come_from_the_pipeline():
    _, web, d = _site(demo=False)
    conn = store.connect(d / "x.db")
    cid = demo.seed(conn)
    a = analysis.run(conn, cid, demo.as_of())
    page = web.get("/sample-report").get_data(as_text=True)
    bad = next(r for r in exhibit.rows(a) if r["cls"] == "bad")
    assert f"({-bad['diff']:,.0f})" in page
    latest = a["sde"][a["latest"]]
    assert f"{latest['sde']:,.0f}" in page
    assert "left out" in page.lower() and "supporting document" in page


def test_every_downloadable_page_is_marked_synthetic():
    app, _, _ = _site(demo=False)
    r = app.test_client().get("/sample-report.docx")
    assert r.status_code == 200 and r.data[:2] == b"PK" and "SYNTHETIC" in r.headers["Content-Disposition"]
    body, heads = _text(r.data)
    assert heads and all("SYNTHETIC" in h for h in heads if h.strip())
    assert len([h for h in heads if h.strip()]) == 2            # the header and footer repeat on every page
    assert "SYNTHETIC" in body
    assert not re.findall(FORBIDDEN, body), re.findall(FORBIDDEN, body)
    assert "assurance" in body


def test_the_sample_cannot_reach_any_room():
    _, web, d = _site(demo=True)
    conn = store.connect(d / "intake.db")
    cid = next(c["id"] for c in store.clients(conn) if c["name"] == demo.ROOM_NAME)
    private = store.add_client(conn, "SYNTHETIC Private Room", "tester")
    uid = store.client(conn, private)["uid"]
    store.add_adjustment(conn, cid, 2025, "SECRET-MARK-ADJ", 1.0, "x", "x", "manual")
    store.set_issue_status(conn, cid, analysis.run(conn, cid, demo.as_of())["issues"][0].kind, "fixing", "SECRET-MARK-NOTE", "tester")
    sample._built = None
    for url in ("/sample-report", f"/sample-report?cid={private}", f"/sample-report?room={uid}", "/sample-report?path=../intake.db",
                "/sample-report.docx", f"/sample-report.docx?cid={private}"):
        r = web.get(url)
        assert r.status_code == 200
        assert b"SECRET-MARK" not in r.data and b"SYNTHETIC Private Room" not in r.data
    body, _ = _text(web.get("/sample-report.docx").data)
    assert "SECRET-MARK" not in body
    assert web.get(f"/sample-report/{uid}").status_code == 404
    assert web.get(f"/sample-report/{private}.docx").status_code == 404


def test_landing_links_to_the_sample_and_keeps_its_primary_action():
    _, web, _ = _site(demo=True)
    page = web.get("/").get_data(as_text=True)
    assert page.count('href="/sample-report"') >= 2 and "Request a readiness check" in page and "sign-in required" in page
    assert re.findall(r'class="btn"[^>]*>Request a readiness check', page)
    rows = exhibit.build()["rows"]
    bad = next(r for r in rows if r["cls"] == "bad")
    good = next(r for r in rows if r["year"] == bad["year"] and r["cls"] == "ok")
    assert f"${good['pnl']:,.0f}" in page and f"${bad['pnl']:,.0f}" in page and f"${bad['tax']:,.0f}" in page
    assert "Which P&amp;L is final?" in page


def test_the_team_section_states_only_confirmed_facts():
    _, web, _ = _site(demo=True)
    text = re.sub(r"<[^>]+>", " ", web.get("/").get_data(as_text=True))
    assert "Andrew Swann" in text and "Washington and Lee" in text
    assert not re.search(r"(?i)teammate \d|lorem|placeholder|years of experience|certified", text)
    assert "will read it and reply by email" in text
