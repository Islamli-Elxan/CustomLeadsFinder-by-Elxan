"""
Platform link lookup for businesses already discovered from Google Maps.

Uses Google Search (requests + BeautifulSoup) to find profile/business links
on Instagram, TikTok, Sahibkar.az, Wolt, Bolt Food. No scraping of the
platforms themselves; no login. Only enriches existing leads.
"""

from __future__ import annotations

import re
import time
from typing import Dict, Optional, Tuple

import requests
from bs4 import BeautifulSoup


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36"
}

# (domain_substring, path_skip_substring) for preferring profile over post links
PLATFORM_CONFIG = [
    ("instagram.com", "/p/"),
    ("tiktok.com", "/video/"),  # prefer profile over video post links
    ("sahibkar.az", None),
    ("wolt.com", None),
    ("boltfood.com", None),
]

# Cache: (normalized_name, normalized_city) -> result dict
_platform_cache: Dict[Tuple[str, str], Dict[str, Optional[str]]] = {}


def _cache_key(business_name: str, city: str) -> Tuple[str, str]:
    return (business_name.strip().lower(), (city or "").strip().lower())


def _decode_google_url(href: str) -> str:
    if "/url?" in href and "url?q=" in href:
        match = re.search(r"url\?q=([^&]+)", href)
        if match:
            return requests.utils.unquote(match.group(1))
    return href


def _normalize_link(href: str) -> str:
    href = re.sub(r"(\?|#).*", "", href)
    return href.rstrip("/") or href


def _extract_first_platform_link(
    html: str,
    domain_substring: str,
    path_skip: Optional[str],
) -> Optional[str]:
    """From Google results HTML, return first link that belongs to the platform (profile preferred)."""
    soup = BeautifulSoup(html, "html.parser")
    candidates = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if domain_substring not in href.lower():
            continue
        href = _decode_google_url(href)
        href = _normalize_link(href)
        if path_skip and path_skip in href:
            continue
        candidates.append(href)
    return candidates[0] if candidates else None


def _search_one(
    business_name: str,
    city: str,
    query_suffix: str,
    domain_substring: str,
    path_skip: Optional[str],
) -> Optional[str]:
    query = f"{business_name} {city} {query_suffix}".strip()
    params = {"q": query, "hl": "en"}
    try:
        time.sleep(1.0)
        resp = requests.get(
            "https://www.google.com/search",
            params=params,
            headers=HEADERS,
            timeout=15,
        )
        resp.raise_for_status()
    except Exception:
        return None
    return _extract_first_platform_link(resp.text, domain_substring, path_skip)


def find_platform_links(business_name: str, city: str) -> Dict[str, Optional[str]]:
    """
    Find links to this business on Instagram, TikTok, Sahibkar.az, Wolt, Bolt Food.

    Uses Google Search only; does not scrape the platforms. Returns the first
    valid profile/business link per platform. Results are cached by (name, city).
    """
    if not business_name or not business_name.strip():
        return {
            "instagram": None,
            "tiktok": None,
            "sahibkar": None,
            "wolt": None,
            "bolt_food": None,
        }

    key = _cache_key(business_name, city)
    if key in _platform_cache:
        return _platform_cache[key]

    city_part = (city or "").strip()
    name_part = business_name.strip()

    result = {
        "instagram": _search_one(name_part, city_part, "instagram", "instagram.com", "/p/"),
        "tiktok": _search_one(name_part, city_part, "tiktok", "tiktok.com", None),
        "sahibkar": _search_one(name_part, city_part, "site:sahibkar.az", "sahibkar.az", None),
        "wolt": _search_one(name_part, city_part, "site:wolt.com", "wolt.com", None),
        "bolt_food": _search_one(name_part, city_part, "bolt food", "boltfood.com", None),
    }

    _platform_cache[key] = result
    return result
