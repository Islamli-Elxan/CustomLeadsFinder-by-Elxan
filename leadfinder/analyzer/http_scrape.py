"""Shared Cloudflare-aware HTTP helpers for analyzers (cloudscraper)."""

from __future__ import annotations

import random
import time
from typing import Any, Optional, Tuple

import cloudscraper
import requests

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

BROWSER_HEADERS = {
    "User-Agent": CHROME_UA,
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9,az-AZ,az;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
}


def create_scraper_session(verify_ssl: bool = True) -> Any:
    scraper = cloudscraper.create_scraper(
        browser={"browser": "chrome", "platform": "windows", "mobile": False},
    )
    scraper.headers.update(BROWSER_HEADERS)
    scraper.verify = verify_ssl
    return scraper


def response_body_suggests_block(text: str) -> bool:
    if not text:
        return False
    sample = text[:80000].lower()
    return "blocked" in sample or "access denied" in sample


def fetch_get(
    session: Any,
    url: str,
    *,
    timeout: float,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    GET with a random delay before the cloudscraper attempt.
    On 403/429 or WAF-style body: return blocked (no retry).
    On timeout: one retry after 3s, then timeout.
    On SSLError: return ssl_error.
    Other failures: return blocked.
    Returns (html, error, final_url).
    """
    time.sleep(random.uniform(0.5, 1.5))
    for attempt in range(2):
        try:
            resp = session.get(url, timeout=timeout, allow_redirects=True)
            text = resp.text or ""
            final = resp.url or url
            if resp.status_code in (403, 429) or response_body_suggests_block(text):
                return None, "blocked", None
            if not resp.ok:
                return None, "blocked", None
            return text, None, final
        except requests.exceptions.SSLError:
            return None, "ssl_error", None
        except requests.exceptions.Timeout:
            if attempt == 0:
                time.sleep(3)
                continue
            return None, "timeout", None
        except requests.RequestException:
            return None, "blocked", None
    return None, "timeout", None
