"""
Aggressive email discovery from multiple sources: website, contact pages,
footer, JavaScript, Instagram bio, Facebook About. Does not crash pipeline.
Uses cloudscraper; no retries on 403/429/WAF-style blocks.
"""

from __future__ import annotations

import re
import threading
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from leadfinder.analyzer.http_scrape import create_scraper_session, fetch_get

try:
    import urllib3
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
except Exception:
    pass

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
MAILTO_REGEX = re.compile(r"mailto:([^\s?&#]+)", re.I)

TIMEOUT = 7
MAX_PAGES = 4

CONTACT_PATHS = ("/", "/contact", "/about", "/elaqe")

# Domains where email extraction is pointless (social / link aggregators)
SKIP_DOMAINS = (
    "instagram.com",
    "facebook.com",
    "wa.me",
    "tiktok.com",
    "linktr.ee",
)

# Module-level cache of domains that already failed (timeout/blocked/ssl)
_blocked_domains: Set[str] = set()
_tls = threading.local()
PRIMARY_PREFIXES = ("info@", "contact@", "sales@", "office@", "support@")

SOURCE_WEBSITE = "website"
SOURCE_CONTACT_PAGE = "contact_page"
SOURCE_FOOTER = "footer"
SOURCE_JAVASCRIPT = "javascript"
SOURCE_INSTAGRAM_BIO = "instagram_bio"
SOURCE_FACEBOOK_ABOUT = "facebook_about"
SOURCE_GOOGLE_MAPS = "google_maps"


def _thread_scraper() -> Any:
    s = getattr(_tls, "scraper", None)
    if s is None:
        s = create_scraper_session(verify_ssl=True)
        _tls.scraper = s
    return s


def _normalize_maps_listing_email(raw: Optional[str]) -> Optional[str]:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if s.lower().startswith("mailto:"):
        s = s[7:].split("?", 1)[0].strip()
    s_lower = s.lower()
    if EMAIL_REGEX.fullmatch(s_lower):
        return s_lower
    m = EMAIL_REGEX.search(s)
    if not m:
        return None
    addr = m.group(0).lower()
    return addr if EMAIL_REGEX.fullmatch(addr) else None


def normalized_maps_listing_email(raw: Optional[str]) -> Optional[str]:
    """Validate/normalize an email from a Google Maps listing field when the API returns one."""
    return _normalize_maps_listing_email(raw)


def _normalize_url(url: str) -> str:
    if not url or not isinstance(url, str):
        return ""
    url = url.strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def _extract_emails(text: str) -> List[str]:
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


def _pick_primary(emails_with_source: List[Tuple[str, str]]) -> Tuple[Optional[str], Optional[str]]:
    """Returns (primary_email, source)."""
    if not emails_with_source:
        return (None, None)
    for prefix in PRIMARY_PREFIXES:
        for email, source in emails_with_source:
            if email.lower().startswith(prefix):
                return (email, source)
    return (emails_with_source[0][0], emails_with_source[0][1])


def _fetch(url: str) -> Tuple[Optional[str], Optional[str]]:
    """Fetch URL. Returns (html, error). Skips known-bad domains; on hard block, marks domain blocked."""
    domain = urlparse(url).netloc or ""
    if domain in _blocked_domains:
        return (None, "blocked")

    session = _thread_scraper()
    html, err, _ = fetch_get(session, url, timeout=TIMEOUT)
    if err == "blocked" and domain:
        _blocked_domains.add(domain)
    elif err == "ssl_error" and domain:
        _blocked_domains.add(domain)
    return html, err


def _crawl_website(website: str) -> Tuple[List[Tuple[str, str]], Optional[str], List[str]]:
    """
    Crawl up to 8 pages. Returns (list of (email, source), first_facebook_url, list of all emails).
    Sources: website (homepage text), contact_page, footer, javascript.
    """
    base = _normalize_url(website)
    if not base:
        return ([], None, [])
    parsed = urlparse(base)
    origin = f"{parsed.scheme or 'https'}://{parsed.netloc or ''}".rstrip("/")
    if not origin.endswith("/"):
        origin = origin + "/"

    emails_with_source: List[Tuple[str, str]] = []
    seen_emails: Set[str] = set()
    facebook_url: Optional[str] = None
    pages_done = 0

    for path in CONTACT_PATHS:
        if pages_done >= MAX_PAGES:
            break
        url = urljoin(origin, path) if path != "/" else base
        url = _normalize_url(url)
        html, err = _fetch(url)
        if err is not None:
            domain = urlparse(base).netloc or "unknown"
            print(f"  [Email] {domain} -> {err}")
            if err == "blocked":
                break
            continue
        if not html:
            continue
        pages_done += 1

        soup = BeautifulSoup(html, "html.parser")
        is_contact = path != "/" and path.strip("/")

        # Collect facebook link from page (first occurrence)
        if facebook_url is None:
            for a in soup.find_all("a", href=True):
                h = (a.get("href") or "").strip()
                if "facebook.com" in h.lower():
                    full_fb = urljoin(url, h)
                    if full_fb.startswith("http"):
                        facebook_url = full_fb
                        break

        # Page text (homepage vs contact page)
        page_text = soup.get_text(separator=" ", strip=True)
        src = SOURCE_CONTACT_PAGE if is_contact else SOURCE_WEBSITE
        for e in _extract_emails(page_text):
            if e not in seen_emails:
                seen_emails.add(e)
                emails_with_source.append((e, src))

        # Footer
        footer = soup.find("footer")
        if footer:
            footer_text = footer.get_text(separator=" ", strip=True)
            for e in _extract_emails(footer_text):
                if e not in seen_emails:
                    seen_emails.add(e)
                    emails_with_source.append((e, SOURCE_FOOTER))
            for e in _extract_emails(str(footer)):
                if e not in seen_emails:
                    seen_emails.add(e)
                    emails_with_source.append((e, SOURCE_FOOTER))

        # Script tags
        for script in soup.find_all("script"):
            script_str = script.string or str(script)
            for e in _extract_emails(script_str):
                if e not in seen_emails:
                    seen_emails.add(e)
                    emails_with_source.append((e, SOURCE_JAVASCRIPT))

    all_emails = [e for e, _ in emails_with_source]
    return (emails_with_source, facebook_url, all_emails)


def _emails_from_instagram(instagram_url: str) -> List[str]:
    """Fetch Instagram profile HTML and extract emails (e.g. from bio). Best-effort."""
    url = _normalize_url(instagram_url)
    if not url or "instagram.com" not in url.lower():
        return []
    html, err = _fetch(url)
    if err is not None:
        domain = urlparse(url).netloc or "instagram.com"
        print(f"  [Email] {domain} -> {err}")
        return []
    if not html:
        return []
    return _extract_emails(html)


def _emails_from_facebook(fb_url: str) -> List[str]:
    """Fetch Facebook page HTML and extract emails. Best-effort."""
    url = _normalize_url(fb_url)
    if not url:
        return []
    html, err = _fetch(url)
    if err is not None:
        domain = urlparse(url).netloc or "facebook.com"
        print(f"  [Email] {domain} -> {err}")
        return []
    if not html:
        return []
    return _extract_emails(html)


def _is_social_domain(url: Optional[str]) -> bool:
    """Return True if url belongs to a social/aggregator domain we should skip."""
    if not url:
        return False
    lower = url.lower()
    return any(domain in lower for domain in SKIP_DOMAINS)


def find_business_emails(
    website: Optional[str],
    instagram: Optional[str],
    maps_listing_email: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Find business emails: website crawl, Google Maps listing (if provided), Instagram bio,
    Facebook About (when discovered from the site).

    Returns: { "primary_email": str|None, "all_emails": list[str], "source": str }.
    Source is one of: website, contact_page, footer, javascript, google_maps,
    instagram_bio, facebook_about.
    Does not crash; logs short [Email] domain -> timeout/blocked/ssl_error.
    """
    result: Dict[str, Any] = {
        "primary_email": None,
        "all_emails": [],
        "source": "",
    }

    try:
        emails_with_source: List[Tuple[str, str]] = []
        seen: Set[str] = set()
        facebook_url: Optional[str] = None

        if website and not _is_social_domain(website):
            ew, facebook_url, _ = _crawl_website(website)
            for e, src in ew:
                if e not in seen:
                    seen.add(e)
                    emails_with_source.append((e, src))

        primary, source = _pick_primary(emails_with_source)
        if primary is not None:
            result["primary_email"] = primary
            result["source"] = source or SOURCE_WEBSITE
            result["all_emails"] = [e for e, _ in emails_with_source]
            return result

        normalized_maps = _normalize_maps_listing_email(maps_listing_email)
        if normalized_maps and normalized_maps not in seen:
            seen.add(normalized_maps)
            emails_with_source.append((normalized_maps, SOURCE_GOOGLE_MAPS))

        primary, source = _pick_primary(emails_with_source)
        if primary is not None:
            result["primary_email"] = primary
            result["source"] = source or SOURCE_GOOGLE_MAPS
            result["all_emails"] = [e for e, _ in emails_with_source]
            return result

        if instagram:
            for e in _emails_from_instagram(instagram):
                if e not in seen:
                    seen.add(e)
                    emails_with_source.append((e, SOURCE_INSTAGRAM_BIO))
        primary, source = _pick_primary(emails_with_source)
        if primary is not None:
            result["primary_email"] = primary
            result["source"] = source or SOURCE_INSTAGRAM_BIO
            result["all_emails"] = [e for e, _ in emails_with_source]
            return result

        if facebook_url:
            for e in _emails_from_facebook(facebook_url):
                if e not in seen:
                    seen.add(e)
                    emails_with_source.append((e, SOURCE_FACEBOOK_ABOUT))

        primary, source = _pick_primary(emails_with_source)
        result["primary_email"] = primary
        result["source"] = source or ""
        result["all_emails"] = [e for e, _ in emails_with_source]
    except Exception as exc:
        # Never crash the pipeline — log and return empty result
        print(f"  [Email] Unexpected error: {exc}")

    return result
