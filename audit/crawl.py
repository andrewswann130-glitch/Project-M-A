"""Crawl the public site for broken internal links and missing page metadata.

    .venv\\Scripts\\python.exe audit\\crawl.py [base_url]
"""
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5057"
START = ["/", "/services", "/how-it-works", "/brokers", "/pricing", "/contact", "/sample-report", "/marketplace", "/login",
         "/help", "/privacy", "/register"]


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs, self.title, self.desc, self.h1, self._t = [], "", "", 0, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("a", "link") and a.get("href"):
            self.hrefs.append(a["href"])
        if tag in ("img", "script") and a.get("src"):
            self.hrefs.append(a["src"])
        if tag == "meta" and a.get("name") == "description":
            self.desc = a.get("content", "")
        if tag == "title":
            self._t = True
        if tag == "h1":
            self.h1 += 1

    def handle_data(self, d):
        if self._t:
            self.title += d

    def handle_endtag(self, tag):
        if tag == "title":
            self._t = False


seen, bad, queue, meta = {}, [], list(START), []
while queue:
    path = queue.pop(0)
    if path in seen:
        continue
    try:
        with urlopen(Request(base + path, headers={"User-Agent": "tieout-crawl"})) as r:
            status, ctype, body = r.status, r.headers.get("content-type", ""), r.read()
    except HTTPError as e:
        status, ctype, body = e.code, "", b""
    seen[path] = status
    if status >= 400:
        bad.append((status, path))
        continue
    if "text/html" not in ctype:
        continue
    p = Links()
    p.feed(body.decode("utf-8", "replace"))
    if path in START:
        meta.append((path, p.title.strip(), len(p.desc), p.h1))
    for h in p.hrefs:
        u = urljoin(base + path, h)
        u, _ = urldefrag(u)
        if urlparse(u).netloc != urlparse(base).netloc or u.startswith("mailto:"):
            continue
        q = urlparse(u).path + (("?" + urlparse(u).query) if urlparse(u).query else "")
        if q not in seen and q not in queue and not re.search(r"\.(docx|xlsx|csv)$|/logout|/login/demo", q):
            queue.append(q)

print(f"{len(seen)} URLs fetched")
for s, pth in bad:
    print("BROKEN", s, pth)
print("\npath                 h1  desc  title")
for pth, t, d, h in meta:
    flag = "" if (h == 1 and 50 <= d <= 160 and t) else "  <-- check"
    print(f"{pth:20} {h:2}  {d:4}  {t}{flag}")
