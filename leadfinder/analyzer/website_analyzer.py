from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

from bs4 import BeautifulSoup

from leadfinder.analyzer.http_scrape import create_scraper_session, fetch_get


SOCIAL_DOMAINS = [
    "instagram.com",
    "tiktok.com",
    "facebook.com",
    "fb.com",
    "vk.com",
    "youtube.com",
    "wa.me",
    "twitter.com",
    "x.com",
]

REQUEST_TIMEOUT = 15.0


@dataclass
class WebsiteAnalysis:
    status: str  # "no_website" | "social_only" | "weak" | "average" | "strong"
    reason: str
    canonical_website: Optional[str] = None
    primary_email: Optional[str] = None
    all_emails: List[str] = None
    instagram_profile: Optional[str] = None


def _looks_like_social(url: str) -> bool:
    lowered = url.lower()
    return any(domain in lowered for domain in SOCIAL_DOMAINS)


def _extract_emails(text: str) -> List[str]:
    email_regex = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    emails = set(email_regex.findall(text))
    return sorted(emails)


def _extract_instagram_link(soup: BeautifulSoup) -> Optional[str]:
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "instagram.com" in href:
            href = re.sub(r"(\?|#).*", "", href)
            return href
    return None


def _score_website_quality(html: str, final_url: str) -> WebsiteAnalysis:
    if not html:
        return WebsiteAnalysis(
            status="weak",
            reason="Website did not return any HTML content or request failed.",
            canonical_website=final_url,
            primary_email=None,
            all_emails=[],
            instagram_profile=None,
        )

    soup = BeautifulSoup(html, "html.parser")

    text_content = soup.get_text(separator=" ", strip=True)
    emails = _extract_emails(text_content)
    primary_email = emails[0] if emails else None

    instagram_profile = _extract_instagram_link(soup)

    html_length = len(html)
    has_viewport = bool(soup.find("meta", attrs={"name": "viewport"}))
    has_description = bool(soup.find("meta", attrs={"name": "description"}))
    has_h1 = bool(soup.find("h1"))
    has_nav = bool(soup.find("nav"))

    bad_score = 0
    reasons = []

    if html_length < 1500:
        bad_score += 3
        reasons.append("Very small HTML (likely placeholder or one-page site).")
    if not has_viewport:
        bad_score += 2
        reasons.append("Missing mobile viewport meta tag (not mobile-optimized).")
    if not has_description:
        bad_score += 1
        reasons.append("Missing meta description (weak SEO).")
    if not has_h1:
        bad_score += 1
        reasons.append("No H1 heading (unclear main content).")
    if not has_nav:
        bad_score += 1
        reasons.append("No navigation element (likely very simple site).")

    lowered = html.lower()
    if "coming soon" in lowered or "under construction" in lowered:
        bad_score += 4
        reasons.append("Site appears to be 'coming soon' or under construction.")

    if bad_score >= 7:
        status = "weak"
        reason = "Very weak website: " + " ".join(reasons)
    elif bad_score >= 4:
        status = "average"
        reason = "Average website with several issues: " + " ".join(reasons)
    else:
        status = "strong"
        reason = "Modern-looking website with at least basic SEO and structure."

    return WebsiteAnalysis(
        status=status,
        reason=reason,
        canonical_website=final_url,
        primary_email=primary_email,
        all_emails=emails,
        instagram_profile=instagram_profile,
    )


def analyze_website(website_url: Optional[str]) -> WebsiteAnalysis:
    """
    Classify the website quality for a business and extract basic signals.

    CASE 1 — No Website       -> status = "no_website"
    CASE 2 — Social Only      -> status = "social_only"
    CASE 3 — Weak Website     -> status = "weak"
    CASE 4 — Average/Strong   -> status = "average" or "strong"
    """
    if not website_url:
        return WebsiteAnalysis(
            status="no_website",
            reason="No website listed in Google Maps.",
            canonical_website=None,
            primary_email=None,
            all_emails=[],
            instagram_profile=None,
        )

    website_url = website_url.strip()
    if not website_url:
        return WebsiteAnalysis(
            status="no_website",
            reason="No website listed in Google Maps.",
            canonical_website=None,
            primary_email=None,
            all_emails=[],
            instagram_profile=None,
        )

    if _looks_like_social(website_url):
        return WebsiteAnalysis(
            status="social_only",
            reason="Only social media presence detected (no standalone website).",
            canonical_website=website_url,
            primary_email=None,
            all_emails=[],
            instagram_profile=website_url if "instagram.com" in website_url.lower() else None,
        )

    session = create_scraper_session(verify_ssl=True)
    html, err, final_url = fetch_get(session, website_url, timeout=REQUEST_TIMEOUT)
    if err is not None:
        msg = (
            "Website blocked or rate-limited (403/429/WAF)."
            if err == "blocked"
            else f"Website request failed ({err})."
        )
        return WebsiteAnalysis(
            status="weak",
            reason=msg,
            canonical_website=website_url,
            primary_email=None,
            all_emails=[],
            instagram_profile=None,
        )

    return _score_website_quality(html or "", (final_url or website_url).strip())
