"""Crawl Getnet public pages into data/raw/pages.jsonl.

Run with `make crawl`. The output is committed, so the image builds the same
knowledge base even if the site changes or blocks crawlers on evaluation day.
"""

import hashlib
import json
import re
import sys
import time
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

import httpx
import trafilatura

SITEMAPS = {
    "pt-BR": "https://www.getnet.net/br/sitemap.xml",
    # Source suggested by the challenge; global site, kept for completeness without boost.
    "en": "https://www.getnet.net/en/sitemap.xml",
}

# Path fragments that never answer a merchant question.
EXCLUDE = re.compile(
    r"(-old|-copy|teste|hml|/obrigado|/error|/sucesso|/legal|/carreiras|/imprensa|"
    r"/patrocinios|guia-digital-da-marca|/bancos|/parcerias|/careers|/press|/legal-)",
    re.I,
)
USER_AGENT = "merchant-support-orchestrator/0.1 (technical challenge; contact via GitHub jv2410)"
MIN_CHARS = 120
OUT = Path("data/raw/pages.jsonl")


def sitemap_urls(client: httpx.Client, url: str) -> list[str]:
    root = ElementTree.fromstring(client.get(url).content)
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    return [loc.text.strip() for loc in root.findall(".//s:loc", ns) if loc.text]


def section_of(url: str) -> str:
    """Human-readable section from the path, e.g. 'get-ajuda > pix'."""
    parts = [p for p in httpx.URL(url).path.split("/") if p and p not in ("br", "en")]
    return " > ".join(parts[:2]) if parts else "home"


class _MainText(HTMLParser):
    """Collects block text inside <main>, in document order, keeping headings."""

    BLOCKS = {"h1", "h2", "h3", "h4", "p", "li", "td", "th", "dt", "dd", "summary", "button"}
    SKIP = {"script", "style", "nav", "svg", "noscript", "form"}

    def __init__(self):
        super().__init__()
        self.in_main = 0
        self.skip = 0
        self.stack: list[str] = []
        self.blocks: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.in_main += 1
        elif tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCKS and self.in_main and not self.skip:
            self.stack.append(tag)
            self.blocks.append((tag, ""))

    def handle_endtag(self, tag):
        if tag == "main":
            self.in_main -= 1
        elif tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif self.stack and tag == self.stack[-1]:
            self.stack.pop()

    def handle_data(self, data):
        if self.in_main and not self.skip and self.stack and data.strip():
            tag, text = self.blocks[-1]
            self.blocks[-1] = (tag, f"{text} {data.strip()}".strip())


NOISE = re.compile(r"^(voltar para|back to|saiba mais|learn more|veja também)", re.I)


def extract(html: str, url: str) -> tuple[str, str]:
    """Title from the first <h1> (else <title>); text from <main> blocks in order.

    Falls back to trafilatura when a page has no <main>.
    """
    parser = _MainText()
    parser.feed(html)
    lines, seen = [], set()
    for tag, text in parser.blocks:
        if not text or NOISE.match(text) or (tag != "li" and text in seen):
            continue  # repeated headings are layout noise; repeated list steps are content
        seen.add(text)
        lines.append(f"- {text}" if tag == "li" else text)
    title = next((text for tag, text in parser.blocks if tag == "h1" and text), "")
    if not title:
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
        title = m.group(1).strip() if m else ""
    title = re.sub(r"\s*\|\s*Getnet.*$", "", title).strip()
    text = "\n".join(lines)
    if len(text) < MIN_CHARS:  # no <main> or very little in it
        doc = trafilatura.extract(html, url=url, include_tables=True, favor_recall=True) or ""
        text = text if len(text) >= len(doc) else doc
    return title, text.strip()


def crawl(delay: float = 0.3) -> list[dict]:
    pages, seen_urls, seen_text = [], set(), set()
    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(headers=headers, follow_redirects=True, timeout=20) as client:
        for locale, sitemap in SITEMAPS.items():
            urls = [u for u in sitemap_urls(client, sitemap) if not EXCLUDE.search(u)]
            print(f"{locale}: {len(urls)} urls after filters", file=sys.stderr)
            for url in urls:
                try:
                    resp = client.get(url)
                except httpx.HTTPError as exc:
                    print(f"  skip {url}: {exc.__class__.__name__}", file=sys.stderr)
                    continue
                final = str(resp.url).rstrip("/")
                if resp.status_code != 200 or final in seen_urls:
                    continue
                title, text = extract(resp.text, final)
                digest = hashlib.sha1(text.encode()).hexdigest()
                if len(text) < MIN_CHARS or digest in seen_text:
                    continue
                seen_urls.add(final)
                seen_text.add(digest)
                pages.append(
                    {
                        "url": final,
                        "title": title or section_of(final),
                        "section": section_of(final),
                        "locale": locale,
                        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
                        "text": text,
                    }
                )
                time.sleep(delay)
    return pages


def main() -> None:
    pages = crawl()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as f:
        for page in pages:
            f.write(json.dumps(page, ensure_ascii=False) + "\n")
    chars = sum(len(p["text"]) for p in pages)
    print(f"wrote {len(pages)} pages ({chars:,} chars) to {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
