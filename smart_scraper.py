import asyncio
from scrapling.fetchers import Fetcher
from scrapling.parser import Selector
from camoufox.async_api import AsyncCamoufox


async def fetch_with_fallback(url: str, force_stealth: bool = False) -> Selector:
    """
    1. Tries Scrapling's fast HTTP Fetcher first.
    2. Falls back to Camoufox stealth browser if blocked or if force_stealth=True.
    Returns a Scrapling Selector so you can parse HTML the exact same way either way.
    """
    if not force_stealth:
        try:
            print(f"[1/2] Trying fast Scrapling Fetcher on: {url}")
            page = Fetcher.get(url, stealthy_headers=True, timeout=15)

            blocked_codes = {403, 429, 503}
            html_lower = page.html_content.lower()
            is_cf_block = "just a moment..." in html_lower or "cf-browser-verification" in html_lower

            if page.status not in blocked_codes and not is_cf_block:
                print("[OK] Fast fetch succeeded!")
                return page

            print(f"[!] Blocked (Status {page.status}). Switching to Camoufox backup...")
        except Exception as e:
            print(f"[!] Fast fetch failed ({e}). Switching to Camoufox backup...")

    print(f"[2/2] Launching Camoufox stealth browser for: {url}")
    async with AsyncCamoufox(headless=True) as browser:
        page = await browser.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(2000)
        html = await page.content()

    print("[OK] Camoufox fetch succeeded!")
    return Selector(html, url=url)


async def main():
    doc = await fetch_with_fallback("https://nowsecure.nl")
    title = doc.css("title::text").get()
    print("Page Title:", title)


if __name__ == "__main__":
    asyncio.run(main())
