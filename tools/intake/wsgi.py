"""Entry point for production servers (gunicorn on Render):

    gunicorn --chdir tools intake.wsgi:app

Settings come from environment variables; see config.py.
"""
from .web import create_app

app = create_app()
