"""Run axe-core against every public, staff and owner page; print violations grouped by impact.

    .venv\\Scripts\\python.exe audit\\axe.py <path-to-axe.min.js> [base_url]
"""
import json
import os
import sys
from collections import Counter

from playwright.sync_api import sync_playwright

axe_js = open(sys.argv[1], encoding="utf-8").read()
base = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:5057"
PUBLIC = ["/", "/services", "/how-it-works", "/brokers", "/pricing", "/contact", "/sample-report", "/marketplace", "/login", "/help", "/privacy"]
STAFF = ["/demo", "/ops", "ROOM/overview", "ROOM", "ROOM/numbers", "ROOM/addbacks", "ROOM/issues", "ROOM/requests", "ROOM/ai", "ROOM/client", "ROOM/activity"]
OWNER = ["/portal", "/portal/documents", "/portal/upload", "/portal/questions", "/portal/templates", "/portal/expenses", "/portal/reports"]
STAFF_PW, OWNER_PW = os.environ.get("DEMO_STAFF_PASSWORD", "tieout-demo-staff"), os.environ.get("DEMO_OWNER_PASSWORD", "hollins-demo-owner")


def login(p, email, pw):
    p.goto(base + "/login")
    p.fill("#email", email)
    p.fill("#password", pw)
    p.click('form[action="/login"] button[type=submit]')
    p.wait_for_load_state()


def audit(p, paths, label):
    out = {}
    for path in paths:
        p.goto(base + path)
        p.wait_for_load_state("networkidle")
        p.add_script_tag(content=axe_js)
        res = p.evaluate("async () => await axe.run(document, {runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa', 'best-practice']})")
        out[f"{label} {path}"] = res["violations"]
    return out


results = {}
with sync_playwright() as pw:
    b = pw.chromium.launch()
    for w in (1440, 390):
        ctx = b.new_context(viewport={"width": w, "height": 900})
        p = ctx.new_page()
        results.update({f"{w} {k}": v for k, v in audit(p, PUBLIC, "public").items()})
        login(p, "demo-staff@tieout.example", STAFF_PW)
        p.goto(base + "/demo")
        room = p.locator("a[href*='/c/']").first.get_attribute("href").rsplit("/", 1)[0] if "/overview" in p.locator("a[href*='/c/']").first.get_attribute("href") else p.locator("a[href*='/c/']").first.get_attribute("href")
        results.update({f"{w} {k}": v for k, v in audit(p, [x.replace("ROOM", room) for x in STAFF], "staff").items()})
        ctx.close()
        ctx = b.new_context(viewport={"width": w, "height": 900})
        p = ctx.new_page()
        login(p, "owner@hollinscreek.example", OWNER_PW)
        results.update({f"{w} {k}": v for k, v in audit(p, OWNER, "owner").items()})
        ctx.close()
    b.close()

counts = Counter()
for page, vs in results.items():
    for v in vs:
        counts[(v["impact"], v["id"])] += len(v["nodes"])
        print(f"{page}: [{v['impact']}] {v['id']} x{len(v['nodes'])}: {v['help']}")
        for n in v["nodes"][:2]:
            print("     ", n["target"][0][:90], "|", (n.get("failureSummary") or "").split("\n")[1][:110] if n.get("failureSummary") else "")
print("\nTOTAL by rule:")
for (impact, rid), n in counts.most_common():
    print(f"  {impact:9} {rid:28} {n}")
json.dump(results, open(os.path.join(os.path.dirname(__file__), "axe-results.json"), "w"), indent=1)
