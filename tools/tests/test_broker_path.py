"""The broker referral path on the public landing page: the section, and the role pre-fill from its CTA."""
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools")]

from intake import config  # noqa: E402
from intake.web import create_app  # noqa: E402


def _client():
    d = Path(tempfile.mkdtemp(prefix="broker_"))
    cfg = config.Settings(secret_key="test-only", demo_mode=True, demo_allow_uploads=False, data_dir=d, port=0,
                          admin_password=None, database_url=None, secure_cookies=False,
                          demo_staff_password="p" * 16, demo_owner_password="q" * 16)
    app = create_app(d / "intake.db", settings=cfg)
    app.config["CSRF_ENABLED"] = False
    return app.test_client()


def test_landing_has_a_broker_referral_section_and_cta():
    page = _client().get("/").get_data(as_text=True)
    assert 'id="brokers"' in page
    assert "When to send us a client" in page
    assert "Refer a client" in page
    assert 'href="/?role=broker#request"' in page            # the CTA pre-selects the broker role
    assert ">For brokers<" in page                            # and the nav points to it


def test_the_refer_a_client_link_preselects_the_broker_role():
    page = _client().get("/?role=broker").get_data(as_text=True)
    assert '<option value="broker" selected>Business broker</option>' in page
    # A role nobody offers is ignored, and the page still renders without a pre-selection.
    other = _client().get("/?role=nonsense").get_data(as_text=True)
    assert "selected>Business broker" not in other and 'id="brokers"' in other


def test_the_broker_triggers_use_the_real_exhibit_figure_when_present():
    page = _client().get("/").get_data(as_text=True)
    # The $12,650 FY2024 conflict comes from the live practice-room analysis, not a typed-in number.
    if "The kind of problem we find" in page:        # exhibit built (practice room present)
        assert "$12,650 gap in the example above" in page


def test_no_public_page_offers_a_success_fee():
    # D-001 (docs/DECISIONS.md): no licensed partner exists, so no page may promise a share of the sale price.
    c = _client()
    for path in ("/", "/services", "/how-it-works", "/brokers", "/pricing", "/help", "/contact", "/privacy", "/sample-report"):
        page = c.get(path).get_data(as_text=True)
        assert "licensed partner" not in page and "% of the sale price" not in page, path
    assert "Nothing more when the business sells." in c.get("/").get_data(as_text=True)
