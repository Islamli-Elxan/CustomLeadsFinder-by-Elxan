"""
Extract business email addresses from public website pages.

Robust crawl: homepage + fixed contact paths + link discovery.
Uses cloudscraper; skips immediately on 403/429/WAF-style responses (no wasteful retries).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from leadfinder.analyzer.http_scrape import create_scraper_session, fetch_get

try:
    import urllib3
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
except Exception:
    pass

try:
    import tldextract
    _HAS_TLDEXTRACT = True
except ImportError:
    _HAS_TLDEXTRACT = False


REQUEST_TIMEOUT = 15
MAX_PAGES = 8

# Fixed paths to try (relative to site base)
CONTACT_PATHS = (
    "/contact",
    "/contact-us",
    "/about",
    "/about-us",
    "/elaqe",
    "/haqqinda",
    "/support",
)

# Keywords in href/path for discovering contact links from homepage
LINK_KEYWORDS = ("contact", "about", "support", "elaqe", "haqqinda")

PRIMARY_EMAIL_PREFIXES = ("info@", "contact@", "sales@", "office@", "support@")

# Email in body and mailto:
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
MAILTO_REGEX = re.compile(r"mailto:([^\s?&#]+)", re.I)


def normalize_url(url: str) -> str:
    """Ensure scheme (https://) and remove trailing spaces."""
    if not url or not isinstance(url, str):
        return ""
    url = url.strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def extract_emails(text: str) -> List[str]:
    """Extract emails via regex and from mailto: links. Scans full text (e.g. HTML including scripts)."""
    if not text:
        return []
    found: Set[str] = set()
    for m in EMAIL_REGEX.finditer(text):
        found.add(m.group(0).lower())
    for m in MAILTO_REGEX.finditer(text):
        addr = m.group(1).strip().lower()
        if EMAIL_REGEX.fullmatch(addr):
            found.add(addr)
    return sorted(found)


def _registered_domain(url: str) -> str:
    if _HAS_TLDEXTRACT:
        ex = tldextract.extract(url)
        return f"{ex.domain}.{ex.suffix}".lower() if ex.suffix else ex.domain.lower()
    parsed = urlparse(url)
    netloc = (parsed.netloc or "").lower().lstrip("www.")
    return netloc


def _same_domain(base_url: str, link_url: str) -> bool:
    base_domain = _registered_domain(base_url)
    link_domain = _registered_domain(link_url)
    return bool(base_domain and link_domain and base_domain == link_domain)


def _get_base_origin(url: str) -> str:
    parsed = urlparse(normalize_url(url))
    return f"{parsed.scheme or 'https'}://{parsed.netloc or ''}".rstrip("/")


def _urls_to_crawl(base_url: str, homepage_html: str) -> List[str]:
    """
    Build list of additional URLs to crawl (homepage already fetched): fixed paths then links from homepage.
    Returns up to 7 URLs so total with homepage is at most 8.
    """
    base = _get_base_origin(base_url)
    if not base.endswith("/"):
        base = base + "/"
    seen: Set[str] = set()
    out: List[str] = []
    max_extra = MAX_PAGES - 1  # homepage already fetched

    # 1) Fixed paths
    for path in CONTACT_PATHS:
        if len(out) >= max_extra:
            break
        full = urljoin(base, path)
        full = normalize_url(full)
        if full and full not in seen:
            seen.add(full)
            out.append(full)

    # 2) Links from homepage containing keywords
    soup = BeautifulSoup(homepage_html, "html.parser")
    for a in soup.find_all("a", href=True):
        if len(out) >= max_extra:
            break
        href = (a["href"] or "").strip()
        if not href or href.startswith("#") or href.startswith("javascript:"):
            continue
        full = urljoin(base, href)
        full = normalize_url(full)
        if not full or not full.startswith("http"):
            continue
        if not _same_domain(base_url, full):
            continue
        path_lower = urlparse(full).path.lower()
        href_lower = href.lower()
        if not any(kw in path_lower or kw in href_lower for kw in LINK_KEYWORDS):
            continue
        if full in seen:
            continue
        seen.add(full)
        out.append(full)

    return out[:max_extra]


def _extract_emails_from_html(html: str) -> List[str]:
    """Extract from full HTML (including scripts) and from <footer> text."""
    emails: List[str] = []
    seen: Set[str] = set()

    for e in extract_emails(html):
        if e not in seen:
            seen.add(e)
            emails.append(e)

    soup = BeautifulSoup(html, "html.parser")
    footer = soup.find("footer")
    if footer:
        footer_text = footer.get_text(separator=" ", strip=True)
        for e in extract_emails(footer_text):
            if e not in seen:
                seen.add(e)
                emails.append(e)
    # Also scan raw HTML of footer for mailto and inline scripts
    if footer:
        for e in extract_emails(str(footer)):
            if e not in seen:
                seen.add(e)
                emails.append(e)

    return emails


def _pick_primary_email(emails: List[str]) -> Optional[str]:
    if not emails:
        return None
    for prefix in PRIMARY_EMAIL_PREFIXES:
        for e in emails:
            if e.lower().startswith(prefix):
                return e
    return emails[0]


def _fetch_page(session: Any, url: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Fetch one URL; returns (html, error, final_url)."""
    return fetch_get(session, url, timeout=REQUEST_TIMEOUT)


def extract_emails_from_site(base_url: str) -> Dict[str, Any]:
    """
    Crawl up to 8 pages (homepage + contact paths + discovered links), extract emails
    from full HTML (including scripts) and footer. Returns primary_email, all_emails, pages_checked.
    Also returns status and error for pipeline logging (error is short: blocked / timeout / ssl_error).
    """
    result: Dict[str, Any] = {
        "primary_email": None,
        "all_emails": [],
        "pages_checked": [],
        "status": "ok",
        "error": None,
    }
    base_url = normalize_url(base_url)
    if not base_url:
        result["status"] = "error"
        result["error"] = "invalid_url"
        return result

    session = create_scraper_session(verify_ssl=True)

    html, err, final_from_resp = _fetch_page(session, base_url)
    if err is not None:
        result["status"] = "error"
        result["error"] = err
        return result

    final_url = final_from_resp or base_url
    all_emails: List[str] = []
    seen_emails: Set[str] = set()
    for e in _extract_emails_from_html(html or ""):
        if e not in seen_emails:
            seen_emails.add(e)
            all_emails.append(e)
    result["pages_checked"].append(final_url)

    urls_to_crawl = _urls_to_crawl(final_url, html or "")
    for page_url in urls_to_crawl:
        if page_url in result["pages_checked"]:
            continue
        if len(result["pages_checked"]) >= MAX_PAGES:
            break
        page_html, page_err, _ = _fetch_page(session, page_url)
        if page_err == "blocked":
            break
        if page_err is not None:
            continue
        result["pages_checked"].append(page_url)
        for e in _extract_emails_from_html(page_html or ""):
            if e not in seen_emails:
                seen_emails.add(e)
                all_emails.append(e)

    result["all_emails"] = all_emails
    result["primary_email"] = _pick_primary_email(all_emails)
    if not all_emails:
        result["status"] = "no_emails"
    return result
