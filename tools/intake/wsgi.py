"""Entry point for production servers (gunicorn on Render):

    gunicorn --chdir tools intake.wsgi:app

Settings come from environment variables; see config.py. A real-client server refuses to start
when a critical setting is missing or its storage is temporary (docs/runbook-real-client.md).
"""
from . import config, notify, offsite
from .web import create_app

_cfg = config.load()
if config.must_be_strict(_cfg):
    _problems = config.deployment_problems(_cfg)
    if _problems:
        raise SystemExit("Tieout won't start: this deployment isn't safe for real records.\n  - " + "\n  - ".join(_problems))

app = create_app(settings=_cfg)
notify.start_worker(app.config["DB_PATH"], _cfg)
offsite.start_worker(_cfg)
