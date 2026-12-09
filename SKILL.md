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
headless Camoufox browser only if the response is blocked or the HTTP fetch
fails. Use `--force-stealth` when a page is known to require browser rendering.
Choose `--format markdown` for readable page content, `--format text` for plain
text, or `--format html` when the DOM itself is needed. Output content goes to
stdout; the selected path and errors go to stderr.

An explicitly authorized proxy can be passed as `--proxy 'http://host:port'`.
Do not put proxy credentials into prompts, logs, or command history; use an
environment-provided secret-safe configuration if authentication is required.

This skill launches a separate ephemeral Camoufox browser. It does not attach
to, read, copy, or modify the persistent shared Chrome profile, cookies, or
accounts. Keep authenticated work in the existing central browser. Respect site
access rules and stop if the site denies access. For a CAPTCHA, use only normal
verification through the supported visible site UI and the existing central
browser; never bypass or outsource the challenge. Report whether content came
from the HTTP or browser path and preserve the URL as its source.
