"""Scrapling-first fetcher with an optional Camoufox browser fallback."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import redirect_stdout
import re
import sys
from html.parser import HTMLParser
from typing import Any

from scrapling.fetchers import Fetcher
from scrapling.parser import Selector


def _blocked(page: Any) -> bool:
    status = getattr(page, "status", None)
    html = (getattr(page, "html_content", "") or "").lower()
    markers = (
        "just a moment...", "cf-browser-verification", "challenge-platform",
        "checking your browser", "verify you are human",
    )
    return status in {403, 429, 503} or any(marker in html for marker in markers)


async def fetch_with_fallback(
    url: str, force_stealth: bool = False, proxy: str | None = None,
) -> Selector:
    """Fetch via HTTP first, then render in a fresh Camoufox session if needed."""
    if not force_stealth:
        try:
            options: dict[str, Any] = {"stealthy_headers": True, "timeout": 20}
            if proxy:
                options["proxy"] = proxy
            page = await asyncio.to_thread(Fetcher.get, url, **options)
            if not _blocked(page):
                print("path=http", file=sys.stderr)
                return page
            print(f"HTTP path blocked (status={getattr(page, 'status', 'unknown')}); using Camoufox", file=sys.stderr)
        except Exception as exc:
            print(f"HTTP path failed ({type(exc).__name__}); using Camoufox", file=sys.stderr)

    from camoufox.async_api import AsyncCamoufox

    browser_options: dict[str, Any] = {"headless": True}
    if proxy:
        browser_options["proxy"] = {"server": proxy}
    async with AsyncCamoufox(**browser_options) as browser:
        page = await browser.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        html = await page.content()
    print("path=camoufox", file=sys.stderr)
    return Selector(html, url=url)


class _ReadableHTML(HTMLParser):
    """Small dependency-free readable text/Markdown serializer."""

    BLOCKS = {"article", "section", "div", "p", "main", "header", "footer", "br", "hr", "tr"}
    SKIP = {"script", "style", "noscript", "svg", "canvas", "nav", "footer"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.links: list[str | None] = []
        self.lists: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = dict(attrs)
        if tag in self.SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag in self.BLOCKS:
            self.parts.append("\n")
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n" + "#" * int(tag[1]) + " ")
        if tag == "li":
            self.parts.append("\n- ")
        if tag == "a":
            href = attrs_map.get("href")
            self.links.append(href)
            if href:
                self.parts.append("[")
        if tag == "ul":
            self.lists.append("ul")
        elif tag == "ol":
            self.lists.append("ol")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self.skip:
            self.skip -= 1
            return
        if self.skip:
            return
        if tag == "a" and self.links:
            href = self.links.pop()
            if href:
                self.parts.append(f"]({href})")
        if tag in {"ul", "ol"} and self.lists:
            self.lists.pop()
        if tag in self.BLOCKS or tag.startswith("h") and len(tag) == 2:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip and data.strip():
            self.parts.append(data)

    def render(self) -> str:
        lines = [" ".join(line.split()) for line in "".join(self.parts).splitlines()]
        out: list[str] = []
        for line in lines:
            if line or (out and out[-1]):
                out.append(line)
        return "\n".join(out).strip()


def render_document(doc: Selector, output_format: str) -> str:
    html = getattr(doc, "html_content", None) or str(doc)
    if output_format == "html":
        return html
    parser = _ReadableHTML()
    parser.feed(html)
    text = parser.render()
    if output_format == "text":
        # Strip only structural heading and list markers.
        return "\n".join(re.sub(r"^(?:#{1,6} |[-*] )", "", line) for line in text.splitlines()).strip()
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch a URL with Scrapling and a Camoufox fallback.")
    parser.add_argument("--url", required=True, help="Page URL")
    parser.add_argument("--format", choices=("markdown", "text", "html"), default="markdown")
    parser.add_argument("--force-stealth", action="store_true", help="Skip HTTP and use Camoufox")
    parser.add_argument("--proxy", help="Proxy server URL (for example http://host:port)")
    args = parser.parse_args()
    try:
        # Keep library diagnostics away from stdout so Hermes receives only page content.
        with redirect_stdout(sys.stderr):
            doc = asyncio.run(fetch_with_fallback(args.url, args.force_stealth, args.proxy))
        print(render_document(doc, args.format))
    except Exception as exc:
        print(f"fetch failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
