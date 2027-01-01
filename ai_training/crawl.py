import argparse
import ipaddress
import json
import socket
import time
import urllib.error
import urllib.request
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

AGENT = "TextCorpusBot"
MAX_BYTES = 2_000_000
BLOCK_TAGS = {"p", "br", "div", "li", "h1", "h2", "h3", "h4", "tr", "pre", "article", "section"}
SKIP_TAGS = {"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.links, self.skip, self.blocked = [], [], 0, False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in SKIP_TAGS:
            self.skip += 1
        if tag == "a" and attrs.get("href") and "nofollow" not in (attrs.get("rel") or ""):
            self.links.append(attrs["href"])
        if tag == "meta" and (attrs.get("name") or "").lower() == "robots":
            words = (attrs.get("content") or "").lower()
            self.blocked |= any(w in words for w in ("noindex", "noai", "none"))
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self.skip:
            self.skip -= 1
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def text(self):
        lines = (" ".join(s.split()) for s in "".join(self.parts).split("\n"))
        return "\n".join(s for s in lines if s)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def is_public(host):
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except (socket.gaierror, UnicodeError):
        return False
    return all(ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses)


def download(url, allow_private=False, timeout=15):
    if not allow_private and not is_public(urlsplit(url).hostname):
        return 0, {}, b""
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})
    try:
        with OPENER.open(request, timeout=timeout) as response:
            return response.status, response.headers, response.read(MAX_BYTES)
    except urllib.error.HTTPError as error:
        return error.code, error.headers, b""
    except Exception:
        return 0, {}, b""


class Crawler:
    def __init__(self, delay=1.0, allow_private=False, domains=()):
        self.delay, self.allow_private, self.domains = delay, allow_private, tuple(domains)
        self.robots = {}

    def allowed_url(self, url):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return False
        return not self.domains or any(parts.hostname == d or parts.hostname.endswith("." + d) for d in self.domains)

    def rules(self, url):
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self.robots:
            status, _, body = download(base + "/robots.txt", self.allow_private)
            parser = RobotFileParser()
            if status == 200:
                parser.parse(body.decode(errors="replace").splitlines())
            elif 400 <= status < 500 and status != 429:
                parser.allow_all = True
            else:
                parser.disallow_all = True
            parser.modified()
            self.robots[base] = parser
        return self.robots[base]

    def visit(self, url):
        rules = self.rules(url)
        if not rules.can_fetch(AGENT, url):
            return None, []
        time.sleep(max(self.delay, rules.crawl_delay(AGENT) or 0))
        status, headers, body = download(url, self.allow_private)
        if status in (301, 302, 303, 307, 308):
            return None, [urljoin(url, headers.get("Location", ""))]
        tags = str(headers.get("X-Robots-Tag", "")).lower() if headers else ""
        if status != 200 or "text/html" not in headers.get("Content-Type", "") or "noai" in tags or "noindex" in tags:
            return None, []
        page = Page()
        page.feed(body.decode(headers.get_content_charset() or "utf-8", errors="replace"))
        links = []
        for href in page.links:
            try:
                links.append(urldefrag(urljoin(url, href.strip())).url)
            except ValueError:
                pass
        return (None if page.blocked else page.text()), links

    def run(self, seeds, out, max_pages, workers=8, per_host=1000):
        out = Path(out)
        done = set()
        if out.exists():
            done = {json.loads(s)["url"] for s in out.read_text().splitlines() if s.strip()}
        queue, seen, count, saved = deque(seeds), set(seeds), {}, 0
        busy = {}
        with ThreadPoolExecutor(workers) as pool, out.open("a") as f:
            while (queue or busy) and saved < max_pages:
                for _ in range(len(queue)):
                    if len(busy) >= workers:
                        break
                    url = queue.popleft()
                    if not self.allowed_url(url):
                        continue
                    host = urlsplit(url).netloc
                    if any(h == host for _, h in busy.values()):
                        queue.append(url)
                        continue
                    if count.get(host, 0) >= per_host:
                        continue
                    count[host] = count.get(host, 0) + 1
                    busy[pool.submit(self.visit, url)] = (url, host)
                if not busy:
                    continue
                for future in wait(busy, return_when=FIRST_COMPLETED).done:
                    url, _ = busy.pop(future)
                    try:
                        text, links = future.result()
                    except Exception as error:
                        print(f"skip {url}: {error}")
                        continue
                    if text and url not in done and saved < max_pages:
                        f.write(json.dumps({"url": url, "text": text}, ensure_ascii=False) + "\n")
                        saved += 1
                    for link in links:
                        if link not in seen and len(seen) < max_pages * 20:
                            seen.add(link)
                            queue.append(link)
        return saved


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("seeds", nargs="+", help="start addresses")
    p.add_argument("--out", default="pages.jsonl")
    p.add_argument("--max-pages", type=int, default=1000)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--delay", type=float, default=1.0, help="seconds before each request to a site")
    p.add_argument("--domains", nargs="*", default=[], help="stay inside these domains; default: follow any link")
    args = p.parse_args(argv)
    crawler = Crawler(args.delay, domains=args.domains)
    print(f"saved {crawler.run(args.seeds, args.out, args.max_pages, args.workers)} pages to {args.out}")


if __name__ == "__main__":
    main()
