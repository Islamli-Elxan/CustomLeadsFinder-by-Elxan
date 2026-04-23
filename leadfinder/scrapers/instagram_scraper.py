from __future__ import annotations

import re
import time
from typing import Optional

import requests
from bs4 import BeautifulSoup


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0 Safari/537.36"
}


def _extract_instagram_from_google_html(html: str) -> Optional[str]:
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "instagram.com" not in href:
            continue

        # Google wraps URLs with /url?q=...&sa=...
        if "/url?" in href and "url?q=" in href:
            match = re.search(r"url\?q=([^&]+)", href)
            if match:
                href = requests.utils.unquote(match.group(1))

        # Ignore direct links to posts; prefer profile pages
        if "/p/" in href:
            continue

        # Normalize to scheme + host + path (strip query/fragment)
        href = re.sub(r"(\?|#).*", "", href)
        return href

    return None


def find_instagram_profile(business_name: str, city: Optional[str] = None) -> Optional[str]:
    """
    Best-effort Instagram lookup via Google Search.

    This is optional sugar on top of the Google Maps data and may break
    if Google changes the markup. It is intentionally rate-limited.
    """
    if not business_name:
        return None

    query_parts = [business_name]
    if city:
        query_parts.append(city)
    query_parts.append("instagram")
    query = " ".join(query_parts)

    params = {"q": query, "hl": "en"}
    try:
        time.sleep(1.0)
        resp = requests.get("https://www.google.com/search", params=params, headers=HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception:
        return None

    return _extract_instagram_from_google_html(resp.text)

