---
name: camoufox
description: Recover blocked or JavaScript-rendered public pages with a browser.
version: 0.1.0
author: Don Juvan, Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [Research, Browser, Fetching, Fallback]
    related_skills: [blocked-page-recovery]
---

# Camoufox fetch fallback

Use the existing browser or ordinary fetch tool first. When it returns a block
page, fails to render required page content, or the site requires JavaScript,
run the local Scrapling plus Camoufox CLI:

```bash
/home/ubuntu/dataproducts/camoufox/.venv/bin/python \
  /home/ubuntu/dataproducts/camoufox/smart_scraper.py \
  --url 'https://example.com/page' --format markdown
```

The CLI tries Scrapling HTTP first and automatically starts a fresh, isolated
headless Camoufox browser if the response is blocked, the HTTP fetch fails, or
a successful response has fewer than 200 visible characters (configurable with
`--min-text-length`) or says JavaScript is required. This catches thin
JavaScript shells without requiring `--force-stealth`. Use `--force-stealth`
when a page is known to require browser rendering; use `--no-fallback` to keep
the request HTTP-only.
Choose `--format markdown` for readable page content, `--format text` for plain
text, or `--format html` when the DOM itself is needed. Output content goes to
stdout; the selected path and errors go to stderr.

An explicitly authorized proxy can be passed as `--proxy
'http://user:pass@host:port'` or `--proxy 'socks5://host:port'`. If omitted,
the CLI reads `CAMOUFOX_PROXY` from its environment. Proxy credentials are
parsed into the browser's proxy configuration and are never included in the
CLI's path notices. With a proxy, Camoufox enables GeoIP matching for timezone,
locale, and geolocation. Do not put proxy credentials into prompts, logs, or
tracked files; provide them through a secret-safe environment configuration.

This skill launches a separate ephemeral Camoufox browser. It does not attach
to, read, copy, or modify the persistent shared Chrome profile, cookies, or
accounts. Keep authenticated work in the existing central browser. Respect site
access rules and stop if the site denies access. For a CAPTCHA, use only normal
verification through the supported visible site UI and the existing central
browser; never bypass or outsource the challenge. Report whether content came
from the HTTP or browser path and preserve the URL as its source.
