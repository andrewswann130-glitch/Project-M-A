"""SYNTHETIC regression fixtures: public examples never read a runtime client room."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / 'tools'), str(REPO / 'tools' / 'tests')]

from intake import demo, pipeline, sample, store  # noqa: E402
from test_intake import _site  # noqa: E402


def test_public_exhibit_uses_practice_files_when_no_runtime_room_exists():
    app, _, _ = _site(demo=False)
    page = app.test_client().get('/').get_data(as_text=True)
    assert 'Exhibit A' in page
    assert '(12,650)' in page
    # The public page discloses the practice company in the footnote rather than with a SYNTHETIC label.
    assert 'Illustrative engagement' in page and 'fictional company' in page


@pytest.mark.parametrize('synthetic', [0, 1])
def test_duplicate_demo_names_and_runtime_documents_cannot_change_the_public_exhibit(synthetic):
    app, _, folder = _site(demo=True)
    conn = store.connect(folder / 'intake.db')
    try:
        collision = store.add_client(conn, demo.ROOM_NAME, 'SYNTHETIC test setup')
        pipeline.process(conn, collision, 'SYNTHETIC_private_source_marker.csv',
                         b'SYNTHETIC - TEST DATA ONLY\nProfit and Loss\nJanuary - December 2025\n'
                         b'Total Income,678901\nTotal Expenses,120000\nNet Income,558901\n',
                         'SYNTHETIC test setup', use_ai=False)
        # Both flagged and unflagged runtime rooms are untrusted public-example sources.
        conn.execute('UPDATE clients SET is_synthetic=? WHERE id=?', (synthetic, collision))
        conn.commit()
        page = app.test_client().get(f'/?cid={collision}').get_data(as_text=True)
        assert 'private_source_marker' not in page
        assert '678,901' not in page
        assert '(12,650)' in page
    finally:
        conn.close()


def test_unavailable_public_practice_source_fails_closed():
    app, _, _ = _site(demo=True)
    with mock.patch.object(sample, 'get', side_effect=RuntimeError('SYNTHETIC internal source error')):
        result = app.test_client().get('/')
    page = result.get_data(as_text=True)
    assert result.status_code == 200
    assert 'SYNTHETIC internal source error' not in page
    assert 'Computed live from its files.' not in page
