"""Start the intake website:  .venv\\Scripts\\python.exe -m intake   (PYTHONPATH=tools)"""
import argparse
import threading
import webbrowser

from .web import create_app


def main():
    p = argparse.ArgumentParser(description="Tieout intake website (local only)")
    p.add_argument("--port", type=int, default=5050)
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args()
    url = f"http://127.0.0.1:{args.port}"
    print(f"\n  Tieout intake is running at {url}\n  Leave this window open. Press Ctrl+C to stop.\n")
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    create_app().run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
