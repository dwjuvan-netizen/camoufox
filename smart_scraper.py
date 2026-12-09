"""Scrapling-first fetcher with an optional Camoufox browser fallback."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import redirect_stdout
import os
import re
import sys
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote, urlsplit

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


class _VisibleText(HTMLParser):
    """Collect visible page text while ignoring non-rendered source elements."""

    SKIP = {"script", "style", "noscript"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.body_depth = 0
        self.has_body = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "body":
            self.has_body = True
            self.body_depth += 1
        if tag in self.SKIP:
            self.skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "body" and self.body_depth:
            self.body_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self.skip and (self.body_depth or not self.has_body) and data.strip():
            self.parts.append(data)

    def text(self) -> str:
        return " ".join(" ".join(self.parts).split())


def _visible_text(page: Any) -> str:
    parser = _VisibleText()
    parser.feed(getattr(page, "html_content", "") or "")
    return parser.text()


def _needs_javascript(page: Any, min_text_length: int) -> tuple[bool, str]:
    if getattr(page, "status", None) != 200:
        return False, ""
    text = _visible_text(page)
    if len(text) < min_text_length:
        return True, f"visible text is only {len(text)} characters (minimum {min_text_length})"
    lowered = text.lower()
    if "enable javascript" in lowered or "javascript is required" in lowered:
        return True, "page says JavaScript is required"
    return False, ""


def _camoufox_proxy_options(proxy: str) -> dict[str, str]:
    """Convert a proxy URL into Playwright/Camoufox's proxy configuration."""
    parsed = urlsplit(proxy)
    if parsed.scheme.lower() not in {"http", "https", "socks5", "socks5h"} or not parsed.hostname:
        raise ValueError("proxy must be an http, https, socks5, or socks5h URL with a host")
    options = {"server": proxy}
    if parsed.username is not None:
        options["username"] = unquote(parsed.username)
    if parsed.password is not None:
        options["password"] = unquote(parsed.password)
    # Playwright expects credentials in separate fields, not embedded in server.
    if parsed.username is not None or parsed.password is not None:
        host = parsed.hostname
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        options["server"] = f"{parsed.scheme}://{host}:{parsed.port}" if parsed.port else f"{parsed.scheme}://{host}"
    return options


async def fetch_with_fallback(
    url: str, force_stealth: bool = False, proxy: str | None = None,
    min_text_length: int = 200, no_fallback: bool = False,
) -> Selector:
    """Fetch via HTTP first, then render in a fresh Camoufox session if needed."""
    if min_text_length < 0:
        raise ValueError("min_text_length must be zero or greater")
    proxy = proxy or os.environ.get("CAMOUFOX_PROXY")
    if not force_stealth:
        try:
            options: dict[str, Any] = {"stealthy_headers": True, "timeout": 20}
            if proxy:
                options["proxy"] = proxy
            page = await asyncio.to_thread(Fetcher.get, url, **options)
            if _blocked(page):
                status = getattr(page, "status", "unknown")
                if no_fallback:
                    print(f"HTTP path blocked (status={status}); fallback disabled", file=sys.stderr)
                    print("path=http", file=sys.stderr)
                    return page
                print(f"HTTP path blocked (status={status}); using Camoufox", file=sys.stderr)
            else:
                needs_js, reason = _needs_javascript(page, min_text_length)
                if needs_js and not no_fallback:
                    print(f"HTTP path has thin or JavaScript-required content ({reason}); using Camoufox", file=sys.stderr)
                else:
                    if needs_js:
                        print(f"HTTP path has thin or JavaScript-required content ({reason}); fallback disabled", file=sys.stderr)
                    print("path=http", file=sys.stderr)
                    return page
        except Exception as exc:
            if no_fallback:
                raise RuntimeError(f"HTTP path failed and fallback is disabled: {type(exc).__name__}") from exc
            print(f"HTTP path failed ({type(exc).__name__}); using Camoufox", file=sys.stderr)
    elif no_fallback:
        raise ValueError("--force-stealth cannot be combined with --no-fallback")

    from camoufox.async_api import AsyncCamoufox

    browser_options: dict[str, Any] = {"headless": True}
    if proxy:
        browser_options["proxy"] = _camoufox_proxy_options(proxy)
        browser_options["geoip"] = True
    async with AsyncCamoufox(**browser_options) as browser:
        page = await browser.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        try:
            await page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            # Some pages keep background requests open; retain the rendered DOM
            # after the bounded wait rather than failing the fetch.
            pass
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
        if tag == "span" and self.parts and not self.parts[-1].endswith((" ", "\n")):
            self.parts.append(" ")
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
        if tag == "span":
            self.parts.append(" ")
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--force-stealth", action="store_true", help="Skip HTTP and use Camoufox")
    mode.add_argument("--no-fallback", action="store_true", help="Return fast HTTP content without browser fallback")
    parser.add_argument("--min-text-length", type=int, default=200, help="Minimum visible HTTP text length before rendering in Camoufox (default: 200)")
    parser.add_argument("--proxy", help="Proxy URL (http[s]://user:pass@host:port or socks5://host:port; defaults to CAMOUFOX_PROXY)")
    args = parser.parse_args()
    try:
        # Keep library diagnostics away from stdout so Hermes receives only page content.
        with redirect_stdout(sys.stderr):
            doc = asyncio.run(fetch_with_fallback(args.url, args.force_stealth, args.proxy, args.min_text_length, args.no_fallback))
        print(render_document(doc, args.format))
    except Exception as exc:
        print(f"fetch failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
