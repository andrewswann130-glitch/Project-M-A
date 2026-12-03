"""Full-page screenshots of the public pages at 1440 and 390 wide, into audit/<folder>/. Reports horizontal overflow.

    .venv\\Scripts\\python.exe audit\\shoot.py after [base_url]
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

folder = Path(__file__).parent / (sys.argv[1] if len(sys.argv) > 1 else "after")
base = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:5057"
folder.mkdir(parents=True, exist_ok=True)
PAGES = [("/", "home"), ("/services", "services"), ("/how-it-works", "how-it-works"), ("/brokers", "brokers"),
         ("/pricing", "pricing"), ("/contact", "contact"), ("/sample-report", "sample-report"), ("/marketplace", "marketplace"),
         ("/login", "login")]
OVERFLOW = "Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)"
with sync_playwright() as pw:
    b = pw.chromium.launch()
    for w, h in ((1440, 900), (390, 844)):
        ctx = b.new_context(viewport={"width": w, "height": h}, reduced_motion="reduce")
        p = ctx.new_page()
        for path, name in PAGES:
            r = p.goto(base + path)
            p.wait_for_load_state("networkidle")
            over = p.evaluate(OVERFLOW)
            out = folder / f"{name}-{w}.jpeg"
            p.screenshot(path=str(out), full_page=True, type="jpeg", quality=80)
            print(f"{r.status} {path:16} {w}px overflow={over}px -> {out.name}")
        ctx.close()
    b.close()
