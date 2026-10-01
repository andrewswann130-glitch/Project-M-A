"""Start the site on this computer:  .venv\\Scripts\\python.exe -m intake   (PYTHONPATH=tools)

Local mode (DEMO_MODE off): real owner rooms allowed, data stays in intake/intake.db.
The hosted site runs through gunicorn instead (intake/wsgi.py, render.yaml).
"""
import argparse
import threading
import webbrowser

from . import config
from .web import create_app


def main():
    cfg = config.load()
    p = argparse.ArgumentParser(description="Tieout site (local)")
    p.add_argument("--port", type=int, default=cfg.port)
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args()
    url = f"http://127.0.0.1:{args.port}"
    print(f"\n  Tieout is running at {url}  (data room: {url}/demo)\n"
          f"  Leave this window open. Press Ctrl+C to stop.\n")
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url + "/demo")).start()
    create_app(settings=cfg).run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
