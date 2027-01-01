import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import crawl

PAGES = {
    "/robots.txt": ("text/plain", "User-agent: *\nDisallow: /secret\n"),
    "/": ("text/html", "<p>Home page</p><script>bad()</script><a href='/a#x'>a</a><a href='/secret'>s</a>"
                       "<a href='/closed'>c</a><a href='/moved'>m</a><a href='file:///etc/passwd'>f</a>"),
    "/a": ("text/html", "<p>Page A</p><a href='/'>home</a>"),
    "/b": ("text/html", "<p>Page B</p>"),
    "/closed": ("text/html", "<meta name='robots' content='noai'><p>Closed</p>"),
    "/secret": ("text/html", "<p>Secret</p>"),
}


class Site(BaseHTTPRequestHandler):
    hits = []

    def do_GET(self):
        self.hits.append(self.path)
        if self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "/b")
            self.end_headers()
            return
        kind, body = PAGES.get(self.path, ("text/plain", ""))
        self.send_response(200 if self.path in PAGES else 404)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


def test_crawler_follows_links_and_obeys_rules(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        start = f"http://127.0.0.1:{server.server_port}/"
        out = tmp_path / "pages.jsonl"
        crawler = crawl.Crawler(delay=0, allow_private=True)
        assert crawler.run([start], out, max_pages=10) == 3
        texts = sorted(json.loads(s)["text"] for s in out.read_text().splitlines())
        assert texts == ["Home page\nascmf", "Page A\nhome", "Page B"]
        assert "/secret" not in Site.hits

        Site.hits.clear()
        assert crawl.Crawler(delay=0).run([start], tmp_path / "none.jsonl", max_pages=10) == 0
        assert Site.hits == []
    finally:
        server.shutdown()


def test_private_addresses_are_not_public():
    for host in ("127.0.0.1", "10.0.0.5", "169.254.169.254", "localhost", "::1"):
        assert not crawl.is_public(host)
