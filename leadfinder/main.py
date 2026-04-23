import argparse
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from dataclasses import dataclass
from typing import List, Optional, Dict, Any, Set, Tuple

from dotenv import load_dotenv
import pandas as pd
from tqdm import tqdm

from leadfinder.scrapers.google_maps_scraper import GoogleMapsScraper, Business
from leadfinder.scrapers.instagram_scraper import find_instagram_profile
from leadfinder.scrapers.instagram_bio_extractor import extract_bio_website
from leadfinder.enrichment.platform_lookup import find_platform_links
from leadfinder.analyzer.website_analyzer import analyze_website
from leadfinder.analyzer.lead_scoring import score_lead, ExclusionDecision, compute_qr_menu_score, compute_service_fit
from leadfinder.analyzer.advanced_email_finder import (
    SOURCE_CONTACT_PAGE,
    SOURCE_FOOTER,
    SOURCE_JAVASCRIPT,
    SOURCE_WEBSITE,
    find_business_emails,
    normalized_maps_listing_email,
)
from leadfinder.export.excel_exporter import export_leads_to_excel

DEFAULT_CITIES = "Baku"

DEFAULT_CATEGORIES = (
    "restaurant,cafe,fast food,pizza,sushi,doner kebab,tea house,pastry shop,cake order,bakery,"
    "coffee shop,juice bar,cocktail bar,grill,family restaurant,children cafe,food delivery,"
    "food truck,catering,hotel,hostel,guest house,apart hotel,resort,travel agency,tour operator,"
    "sanatorium,beauty salon,barber,nail studio,brow studio,eyelash extension,cosmetology,"
    "tattoo studio,solarium,spa,massage salon,hair coloring,epilation,makeup studio,fitness,gym,"
    "yoga,pilates,boxing club,children sports,swimming pool,crossfit,martial arts,dance studio,"
    "football pitch,tennis court,bowling,billiard,paintball,trampoline park,dentist,private clinic,"
    "pediatrics,eye clinic,psychologist,dermatology,orthopedics,laboratory,physiotherapy,maternity,"
    "urology,plastic surgery,veterinary,pharmacy,real estate agency,property rental,construction company,"
    "interior design,furniture store,custom furniture,window door installation,plumbing,electrician,"
    "home repair,landscaping,moving service,curtain store,auto service,car repair,tire service,"
    "car wash,car rental,car dealership,car accessories,car painting,body shop,gas equipment,"
    "auto electrician,language school,child development center,kindergarten,tutoring center,coding school,"
    "accounting courses,driving school,music school,art school,law courses,culinary school,clothing store,"
    "shoe store,children clothing,electronics store,phone accessories,grocery store,gift shop,flower shop,"
    "bookstore,toy store,sports store,home goods store,jewelry store,wedding dress store,optician,"
    "cosmetics store,pet shop,wedding hall,photo studio,videography,animation,entertainment center,"
    "children playground,escape room,laser tag,karaoke,private cinema,photo booth,decoration service,"
    "phone repair,computer repair,appliance repair,air conditioning,refrigerator repair,locksmith,"
    "laundry repair,printer repair,security camera installation,accounting firm,law firm,notary,"
    "insurance company,recruitment agency,advertising agency,printing service,logistics company,"
    "IT services,copy center,translation service,pet grooming,pet hotel"
)

WEBSITE_FIRST_EMAIL_SOURCES = frozenset(
    {SOURCE_WEBSITE, SOURCE_CONTACT_PAGE, SOURCE_FOOTER, SOURCE_JAVASCRIPT}
)


def _load_env_files() -> None:
    """Load `.env` from repo root, then `leadfinder/.env` (first wins for duplicate keys)."""
    pkg_dir = Path(__file__).resolve().parent
    repo_root = pkg_dir.parent
    load_dotenv(repo_root / ".env")
    load_dotenv(pkg_dir / ".env")


_load_env_files()

# When Maps gives only these, we try to get a real website from Instagram bio
BIO_WEBSITE_TRY_SOCIAL_DOMAINS = (
    "instagram.com", "facebook.com", "fb.com", "tiktok.com", "linktr.ee",
)


@dataclass
class EnrichedLead:
    name: str
    owner_name: Optional[str]
    phone: Optional[str]
    email: Optional[str]
    all_emails: Optional[str]
    pages_checked: Optional[str]
    address: Optional[str]
    website: Optional[str]
    instagram: Optional[str]
    tiktok: Optional[str]
    sahibkar: Optional[str]
    wolt: Optional[str]
    bolt_food: Optional[str]
    website_from_instagram_bio: Optional[str]
    maps_link: Optional[str]
    rating: Optional[float]
    review_count: Optional[int]
    city: Optional[str]
    category: Optional[str]
    lead_score: int
    lead_reason: str
    service_fit: str
    qr_menu_score: int


def normalize_phone(phone: Optional[str]) -> Optional[str]:
    if not phone:
        return None
    digits = "".join(ch for ch in phone if ch.isdigit())
    if digits.startswith("994"):
        digits = "+" + digits
    elif digits.startswith("0") and len(digits) >= 10:
        digits = "+994" + digits.lstrip("0")
    elif digits and not digits.startswith("+"):
        digits = "+" + digits
    return digits


def normalize_name(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    return " ".join(name.lower().strip().split())


def _resolve_best_email(
    analyzer_primary: Optional[str],
    email_data: Dict[str, Any],
) -> Tuple[Optional[str], Optional[str]]:
    """
    Prefer crawl-based website emails; keep analyzer/homepage email over Maps/Instagram;
    use Maps then Instagram when the site yields nothing.
    """
    pri = email_data.get("primary_email")
    src = (email_data.get("source") or "").strip()
    all_emails = email_data.get("all_emails") or []
    all_emails_str = ",".join(all_emails) if all_emails else None

    if not pri:
        return analyzer_primary, all_emails_str

    if src in WEBSITE_FIRST_EMAIL_SOURCES:
        return pri, all_emails_str

    if analyzer_primary:
        return analyzer_primary, all_emails_str

    return pri, all_emails_str


def _should_try_bio_website(website: Optional[str]) -> bool:
    """True if we have no real website (None, empty, or only social/link aggregator)."""
    if not website or not website.strip():
        return True
    lower = website.lower().strip()
    return any(domain in lower for domain in BIO_WEBSITE_TRY_SOCIAL_DOMAINS)


def deduplicate_businesses(businesses: List[Business]) -> List[Business]:
    by_phone: Dict[str, Business] = {}
    by_name_city: Dict[str, Business] = {}

    def merge(existing: Business, new: Business) -> Business:
        for field in (
            "address",
            "phone",
            "website",
            "maps_url",
            "rating",
            "review_count",
            "category",
            "city",
            "maps_listing_email",
        ):
            if getattr(existing, field) in (None, "", 0) and getattr(new, field) not in (None, "", 0):
                setattr(existing, field, getattr(new, field))
        return existing

    for b in businesses:
        phone_key = normalize_phone(b.phone)
        name_city_key = (normalize_name(b.name) or "") + "|" + (b.city or "").lower()

        if phone_key:
            if phone_key in by_phone:
                by_phone[phone_key] = merge(by_phone[phone_key], b)
            else:
                by_phone[phone_key] = b

        if name_city_key.strip("|"):
            if name_city_key in by_name_city:
                by_name_city[name_city_key] = merge(by_name_city[name_city_key], b)
            else:
                by_name_city[name_city_key] = b

    # Use hashable string keys to track seen businesses (never store Business in a set)
    seen_keys: Set[str] = set()
    deduped: List[Business] = []
    for d in list(by_phone.values()) + list(by_name_city.values()):
        canonical_key = normalize_phone(d.phone) or (
            (normalize_name(d.name) or "") + "|" + (d.city or "").lower()
        )
        if canonical_key and canonical_key not in seen_keys:
            seen_keys.add(canonical_key)
            deduped.append(d)
    return deduped


def enrich_and_score_leads(
    businesses: List[Business],
    min_score: int = 6,
    min_reviews: int = 15,
    max_workers: int = 10,
    enable_instagram_lookup: bool = True,
    enable_instagram_bio_website: bool = True,
    enable_platform_lookup: bool = True,
    enable_email_extraction: bool = True,
) -> List[EnrichedLead]:
    leads: List[EnrichedLead] = []

    def process_business(b: Business) -> Optional[EnrichedLead]:
        if (b.review_count or 0) < min_reviews:
            return None

        website_info = analyze_website(b.website)
        exclusion: ExclusionDecision = score_lead(
            business_name=b.name,
            rating=b.rating,
            review_count=b.review_count,
            website_info=website_info,
            category=b.category,
        )
        if exclusion.exclude or exclusion.score < min_score:
            return None

        instagram = website_info.instagram_profile
        tiktok = sahibkar = wolt = bolt_food = None
        if enable_platform_lookup:
            platform_links = find_platform_links(b.name, b.city or "")
            instagram = platform_links.get("instagram") or instagram
            tiktok = platform_links.get("tiktok")
            sahibkar = platform_links.get("sahibkar")
            wolt = platform_links.get("wolt")
            bolt_food = platform_links.get("bolt_food")
        elif enable_instagram_lookup and not instagram:
            instagram = find_instagram_profile(b.name, b.city)

        website_from_bio: Optional[str] = None
        final_website = website_info.canonical_website or b.website
        final_email = website_info.primary_email
        final_score = exclusion.score
        final_reason = exclusion.reason

        if enable_instagram_bio_website and _should_try_bio_website(b.website) and instagram:
            bio_website = extract_bio_website(instagram)
            if bio_website:
                website_from_bio = bio_website
                website_info = analyze_website(bio_website)
                exclusion = score_lead(
                    business_name=b.name,
                    rating=b.rating,
                    review_count=b.review_count,
                    website_info=website_info,
                    category=b.category,
                )
                if exclusion.exclude or exclusion.score < min_score:
                    return None
                final_website = website_info.canonical_website or bio_website
                final_email = website_info.primary_email
                final_score = exclusion.score
                final_reason = f"{exclusion.reason} (Site found via Instagram bio.)"

        all_emails_str: Optional[str] = None
        pages_checked_str: Optional[str] = None
        if enable_email_extraction:
            email_data = find_business_emails(
                final_website,
                instagram,
                maps_listing_email=b.maps_listing_email,
            )
            best_email, merged_all = _resolve_best_email(final_email, email_data)
            final_email = best_email
            if merged_all:
                all_emails_str = merged_all
        elif b.maps_listing_email and not final_email:
            final_email = normalized_maps_listing_email(b.maps_listing_email)


        phone_normalized = normalize_phone(b.phone)

        # QR Menu targeting
        svc_fit = compute_service_fit(b.category, final_score)
        qr_score = compute_qr_menu_score(b.category, final_score)

        return EnrichedLead(
            name=b.name,
            owner_name=None,
            phone=phone_normalized,
            email=final_email,
            all_emails=all_emails_str,
            pages_checked=pages_checked_str,
            address=b.address,
            website=final_website,
            instagram=instagram,
            tiktok=tiktok,
            sahibkar=sahibkar,
            wolt=wolt,
            bolt_food=bolt_food,
            website_from_instagram_bio=website_from_bio,
            maps_link=b.maps_url,
            rating=b.rating,
            review_count=b.review_count,
            city=b.city,
            category=b.category,
            lead_score=final_score,
            lead_reason=final_reason,
            service_fit=svc_fit,
            qr_menu_score=qr_score,
        )

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(process_business, b) for b in businesses]
        for f in tqdm(as_completed(futures), total=len(futures), desc="Analyzing websites & scoring"):
            result = f.result()
            if result:
                leads.append(result)

    return leads


def leads_to_dataframe(leads: List[EnrichedLead]) -> pd.DataFrame:
    """Build DataFrame with essential lead columns only (no enrichment-only columns in Excel)."""
    records: List[Dict[str, Any]] = []
    for lead in leads:
        records.append(
            {
                "Business Name": lead.name,
                "Owner Name": lead.owner_name,
                "Phone Number": lead.phone,
                "Email": lead.email,
                "Address": lead.address,
                "Website": lead.website,
                "Google Maps Link": lead.maps_link,
                "Google Rating": lead.rating,
                "Number of Reviews": lead.review_count,
                "City": lead.city,
                "Category": lead.category,
                "Lead Score": lead.lead_score,
                "Reason For Lead": lead.lead_reason,
                "Service Fit": lead.service_fit,
                "QR Menu Score": lead.qr_menu_score,
            }
        )
    return pd.DataFrame.from_records(records)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Automated lead generation for SMEs in Azerbaijan.")
    parser.add_argument(
        "--cities",
        type=str,
        default=DEFAULT_CITIES,
        help="Comma-separated list of cities to search.",
    )
    parser.add_argument(
        "--categories",
        type=str,
        default=DEFAULT_CATEGORIES,
        help="Comma-separated list of business categories.",
    )
    parser.add_argument(
        "--max-per-combo",
        type=int,
        default=60,
        help="Maximum number of businesses per (city, category) combination.",
    )
    parser.add_argument(
        "--min-score",
        type=int,
        default=6,
        help="Minimum lead score to include in the final Excel.",
    )
    parser.add_argument(
        "--min-reviews",
        type=int,
        default=15,
        help="Minimum number of Google reviews a business must have to be included.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="az_sme_leads.xlsx",
        help="Output Excel filename.",
    )
    parser.add_argument(
        "--no-instagram-lookup",
        action="store_true",
        help="Disable Google-based Instagram profile lookup (faster, fewer external requests).",
    )
    parser.add_argument(
        "--no-instagram-bio-website",
        action="store_true",
        help="Disable extracting website from Instagram bio (HTTP fetch).",
    )
    parser.add_argument(
        "--no-platform-lookup",
        action="store_true",
        help="Disable platform link lookup (Instagram, TikTok, Sahibkar.az, Wolt, Bolt Food).",
    )
    parser.add_argument(
        "--no-email-extraction",
        action="store_true",
        help="Disable email extraction from business websites.",
    )
    parser.add_argument(
        "--debug-places",
        action="store_true",
        help="Print detailed status for every Google Places API request.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    cities = [c.strip() for c in args.cities.split(",") if c.strip()]
    categories = [c.strip() for c in args.categories.split(",") if c.strip()]

    api_key = os.getenv("GOOGLE_MAPS_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise SystemExit(
            "Google Maps API key not found. Please set the environment variable GOOGLE_MAPS_API_KEY or GOOGLE_API_KEY."
        )

    # Show which key is being used (masked)
    key_source = "GOOGLE_MAPS_API_KEY" if os.getenv("GOOGLE_MAPS_API_KEY") else "GOOGLE_API_KEY"
    masked = api_key[-4:] if len(api_key) >= 4 else "????"
    print(f"[Config] Using {key_source} (masked) ...last4={masked}")

    scraper = GoogleMapsScraper(api_key=api_key, debug=args.debug_places)

    print(f"Searching Google Maps for {len(categories)} categories in {len(cities)} cities...")
    raw_businesses: List[Business] = scraper.search_businesses(
        categories=categories,
        cities=cities,
        max_results_per_combo=args.max_per_combo,
    )

    print(f"Collected {len(raw_businesses)} raw businesses. De-duplicating...")
    unique_businesses = deduplicate_businesses(raw_businesses)
    print(f"{len(unique_businesses)} unique businesses after de-duplication.")
    skipped_low_reviews = sum(
        1 for b in unique_businesses if (b.review_count or 0) < args.min_reviews
    )
    print(f"{skipped_low_reviews} businesses skipped (fewer than {args.min_reviews} reviews).")

    leads = enrich_and_score_leads(
        unique_businesses,
        min_score=args.min_score,
        min_reviews=args.min_reviews,
        enable_instagram_lookup=not args.no_instagram_lookup,
        enable_instagram_bio_website=not args.no_instagram_bio_website,
        enable_platform_lookup=not args.no_platform_lookup,
        enable_email_extraction=not args.no_email_extraction,
    )
    print(f"{len(leads)} leads passed the minimum score of {args.min_score}.")

    df = leads_to_dataframe(leads)
    export_leads_to_excel(df, args.output)
    print(f"Lead list exported to {args.output}")


if __name__ == "__main__":
    main()

