"""
Extract the first external website link from an Instagram profile bio.

Uses cloudscraper HTTP GET (no browser). No login; best-effort only — Instagram may
return minimal HTML or block requests.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, unquote, urlparse
from typing import Optional

import cloudscraper
from bs4 import BeautifulSoup

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

# Domains we do not consider "external website" (social / link aggregators)
BIO_LINK_SKIP_DOMAINS = (
    "instagram.com",
    "facebook.com",
    "fb.com",
    "fb.me",
    "tiktok.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "wa.me",
    "linktr.ee",
    "lnk.bio",
    "bit.ly",
    "vk.com",
)

# https:// or http:// URLs in raw HTML (fallback if few <a> tags)
_HREF_IN_HTML = re.compile(
    r'https?://[^\s"\'<>]+',
    re.I,
)


def _is_external_website(href: str) -> bool:
    if not href or not href.startswith(("http://", "https://")):
        return False
    lower = href.lower()
    return not any(domain in lower for domain in BIO_LINK_SKIP_DOMAINS)


def _decode_instagram_redirect(href: str) -> Optional[str]:
    """
    Decode Instagram's link wrapper: https://l.instagram.com/?u=<ENCODED_URL>&e=...
    Returns the decoded URL or None if not this format.
    """
    parsed = urlparse(href)
    if "l.instagram.com" not in parsed.netloc.lower():
        return None
    qs = parse_qs(parsed.query)
    u_list = qs.get("u")
    if not u_list:
        return None
    decoded = unquote(u_list[0])
    if decoded.startswith(("http://", "https://")):
        return decoded
    return None


def _normalize_external_href(href: str) -> Optional[str]:
    href = href.strip()
    if "l.instagram.com" in href:
        decoded = _decode_instagram_redirect(href)
        if decoded and _is_external_website(decoded):
            return decoded
        return None
    if _is_external_website(href):
        parsed = urlparse(href)
        base = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/") or href
        return base if _is_external_website(base) else href
    return None


def _collect_hrefs_from_html(html: str) -> list[str]:
    out: list[str] = []
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        h = (a.get("href") or "").strip()
        if h:
            out.append(h)
    for m in _HREF_IN_HTML.finditer(html):
        s = m.group(0).rstrip(").,;\"'")
        if s not in out:
            out.append(s)
    return out


def extract_bio_website(instagram_profile_url: str) -> Optional[str]:
    """
    Return the first external website link found in the Instagram profile response.

    - GET via cloudscraper with a Chrome User-Agent.
    - Handles l.instagram.com/?u=... wrappers.
    - Returns None if the request fails or no suitable link is found.
    """
    if not instagram_profile_url or "instagram.com" not in instagram_profile_url.lower():
        return None

    url = instagram_profile_url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    try:
        scraper = cloudscraper.create_scraper(
            browser={"browser": "chrome", "platform": "windows", "mobile": False},
        )
        scraper.headers.update({"User-Agent": CHROME_UA})
        resp = scraper.get(url, timeout=15, allow_redirects=True)
        if not resp.ok:
            return None
        html = resp.text or ""
    except Exception:
        return None

    for href in _collect_hrefs_from_html(html):
        found = _normalize_external_href(href)
        if found:
            return found

    return None
