"""Full-page screenshots of the staff workspace and owner portal (demo logins) at 1440 and 390, into audit/<folder>/.

    .venv\\Scripts\\python.exe audit\\shoot_app.py after-app [base_url]
The rehearsal server's demo passwords come from config defaults (see .claude/run_rehearsal.py).
"""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

folder = Path(__file__).parent / (sys.argv[1] if len(sys.argv) > 1 else "after-app")
base = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:5057"
folder.mkdir(parents=True, exist_ok=True)
STAFF_PW, OWNER_PW = os.environ.get("DEMO_STAFF_PASSWORD", "tieout-demo-staff"), os.environ.get("DEMO_OWNER_PASSWORD", "hollins-demo-owner")
STAFF = ["/demo", "/ops", "ROOM/overview", "ROOM", "ROOM/numbers", "ROOM/addbacks", "ROOM/issues",
         "ROOM/requests", "ROOM/ai", "ROOM/client", "ROOM/activity"]
OWNER = ["/portal", "/portal/documents", "/portal/upload", "/portal/questions", "/portal/templates", "/portal/expenses", "/portal/reports"]
OVERFLOW = "Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)"


def login(p, email, pw):
    p.goto(base + "/login")
    p.fill("#email", email)
    p.fill("#password", pw)
    p.click('form[action="/login"] button[type=submit]')
    p.wait_for_load_state()


def shoot(p, paths, prefix, w, room=""):
    for path in paths:
        r = p.goto(base + path)
        p.wait_for_load_state("networkidle")
        short = (path.replace(room, "ROOM") if room else path).strip("/").replace("/", "-") or "home"
        name = f"{prefix}-{short}-{w}.jpeg"
        p.screenshot(path=str(folder / name), full_page=True, type="jpeg", quality=80)
        print(f"{r.status} {path:22} {w}px overflow={p.evaluate(OVERFLOW)}px -> {name}")


with sync_playwright() as pw:
    b = pw.chromium.launch()
    for w, h in ((1440, 900), (390, 844)):
        ctx = b.new_context(viewport={"width": w, "height": h}, reduced_motion="reduce")
        p = ctx.new_page()
        login(p, "demo-staff@tieout.example", STAFF_PW)
        p.goto(base + "/demo")
        room = p.locator("a[href*='/c/']").first.get_attribute("href").split("/overview")[0].split("/documents")[0]
        shoot(p, [x.replace("ROOM", room) for x in STAFF], "staff", w, room)
        ctx.close()
        ctx = b.new_context(viewport={"width": w, "height": h}, reduced_motion="reduce")
        p = ctx.new_page()
        login(p, "owner@hollinscreek.example", OWNER_PW)
        shoot(p, OWNER, "owner", w)
        ctx.close()
    b.close()
