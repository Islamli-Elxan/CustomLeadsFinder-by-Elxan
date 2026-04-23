from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from leadfinder.analyzer.website_analyzer import WebsiteAnalysis


EXCLUDED_KEYWORDS = [
    "bank",
    "insurance",
    "insurans",
    "telekom",
    "telecom",
    "mobile operator",
    "operator",
    "university",
    "universitet",
    "airport",
    "hava limanı",
]

EXCLUDED_EXACT_NAMES = {
    "holcim",
    "embawood",
    "azercell",
    "bakcell",
    "nar mobile",
}

# Longer phrases first within each group; first matching group wins.
ORDERED_CATEGORY_GROUPS: List[Tuple[str, Tuple[str, ...]]] = [
    (
        "veterinary_pet",
        (
            "pet grooming",
            "pet hotel",
            "pet shop",
            "veterinary",
            "vet clinic",
        ),
    ),
    (
        "food_drink",
        (
            "family restaurant",
            "children cafe",
            "fast food",
            "coffee shop",
            "cocktail bar",
            "juice bar",
            "pastry shop",
            "cake order",
            "tea house",
            "food delivery",
            "food truck",
            "doner kebab",
            "sushi",
            "pizza",
            "catering",
            "bakery",
            "restaurant",
            "cafe",
            "grill",
            "bar",
            "pub",
        ),
    ),
    (
        "beauty_care",
        (
            "eyelash extension",
            "makeup studio",
            "hair coloring",
            "massage salon",
            "nail studio",
            "brow studio",
            "beauty salon",
            "cosmetology",
            "tattoo studio",
            "solarium",
            "barber",
            "epilation",
            "spa",
        ),
    ),
    (
        "health_medical",
        (
            "plastic surgery",
            "private clinic",
            "eye clinic",
            "child development center",
            "pediatrics",
            "dermatology",
            "orthopedics",
            "physiotherapy",
            "maternity",
            "urology",
            "laboratory",
            "psychologist",
            "dentist",
            "pharmacy",
            "clinic",
        ),
    ),
    (
        "fitness_sport",
        (
            "children sports",
            "children playground",
            "swimming pool",
            "martial arts",
            "dance studio",
            "football pitch",
            "tennis court",
            "trampoline park",
            "boxing club",
            "crossfit",
            "pilates",
            "fitness",
            "gym",
            "yoga",
            "bowling",
            "billiard",
            "paintball",
        ),
    ),
    (
        "education",
        (
            "child development center",
            "language school",
            "tutoring center",
            "coding school",
            "accounting courses",
            "driving school",
            "music school",
            "art school",
            "law courses",
            "culinary school",
            "kindergarten",
        ),
    ),
    (
        "auto",
        (
            "auto electrician",
            "car accessories",
            "car dealership",
            "car painting",
            "body shop",
            "gas equipment",
            "tire service",
            "car rental",
            "car wash",
            "car repair",
            "auto service",
        ),
    ),
    (
        "real_estate_construction",
        (
            "real estate agency",
            "property rental",
            "construction company",
            "interior design",
            "custom furniture",
            "furniture store",
            "window door installation",
            "moving service",
            "curtain store",
            "landscaping",
            "home repair",
            "electrician",
            "plumbing",
        ),
    ),
    (
        "retail_shops",
        (
            "children clothing",
            "wedding dress store",
            "electronics store",
            "phone accessories",
            "home goods store",
            "cosmetics store",
            "sports store",
            "gift shop",
            "flower shop",
            "bookstore",
            "toy store",
            "grocery store",
            "jewelry store",
            "clothing store",
            "shoe store",
            "optician",
        ),
    ),
    (
        "entertainment",
        (
            "entertainment center",
            "wedding hall",
            "photo studio",
            "videography",
            "escape room",
            "laser tag",
            "private cinema",
            "photo booth",
            "decoration service",
            "animation",
            "karaoke",
        ),
    ),
    (
        "hotels_tourism",
        (
            "travel agency",
            "tour operator",
            "apart hotel",
            "guest house",
            "sanatorium",
            "hostel",
            "resort",
            "hotel",
        ),
    ),
    (
        "b2b_professional",
        (
            "insurance company",
            "recruitment agency",
            "advertising agency",
            "printing service",
            "logistics company",
            "translation service",
            "accounting firm",
            "law firm",
            "notary",
            "it services",
            "copy center",
        ),
    ),
]

# Food-related keywords for QR menu targeting (subset aligned with food_drink group).
FOOD_DRINK_KEYWORDS: Tuple[str, ...] = tuple(
    sorted(
        {
            "restaurant",
            "cafe",
            "fast food",
            "pizza",
            "sushi",
            "doner kebab",
            "tea house",
            "pastry shop",
            "cake order",
            "bakery",
            "coffee shop",
            "juice bar",
            "cocktail bar",
            "grill",
            "family restaurant",
            "children cafe",
            "food delivery",
            "food truck",
            "catering",
            "restoran",
            "kafe",
            "qəhvəxana",
            "çörəkxana",
            "şirniyyat",
            "çay evi",
            "kabab",
            "kebab",
        },
        key=len,
        reverse=True,
    )
)


def _detect_sales_category_group(category: Optional[str]) -> Optional[str]:
    if not category:
        return None
    lowered = category.lower().strip()
    for group_name, keywords in ORDERED_CATEGORY_GROUPS:
        for kw in sorted(keywords, key=len, reverse=True):
            if kw in lowered:
                return group_name
    return None


def _review_phrase(review_count: Optional[int]) -> str:
    if review_count is None:
        return "strong"
    if review_count == 0:
        return "no"
    return str(review_count)


def _sales_insight_reason(
    group: Optional[str],
    status: str,
    category_label: str,
    review_count: Optional[int],
) -> Optional[str]:
    """Return a category-specific line, or None to use generic copy."""
    if not group:
        return None
    cat = category_label or "business"
    reviews = _review_phrase(review_count)

    if status == "no_website":
        templates: Dict[str, str] = {
            "food_drink": (
                f"Popular {cat} with {reviews} Google reviews but no website or QR menu — high conversion potential."
            ),
            "beauty_care": (
                f"Well-rated {cat} with no online presence — clients can't find or book them easily."
            ),
            "health_medical": (
                "Medical business with no website — patients can't verify services or book appointments."
            ),
            "fitness_sport": (
                "Active fitness business with no website — can't showcase schedules or memberships."
            ),
            "education": (
                "Education center with no website — parents and students can't find course info online."
            ),
            "auto": (
                f"{cat} with strong ratings but no website — misses online discovery entirely."
            ),
            "real_estate_construction": (
                "Professional service with no website — loses credibility and leads without online presence."
            ),
            "retail_shops": (
                "Physical store with no e-commerce or online catalog — missing significant digital sales."
            ),
            "entertainment": (
                "Event venue with no website — couples and clients can't browse packages or book online."
            ),
            "hotels_tourism": (
                "Accommodation/travel business with no website — invisible to online bookings."
            ),
            "b2b_professional": (
                "Professional firm with no website — lacks credibility for B2B clients."
            ),
            "veterinary_pet": (
                "Established vet/pet service with no website — pet owners search online first."
            ),
        }
        return templates.get(group)

    if status == "social_only":
        templates_social: Dict[str, str] = {
            "food_drink": (
                "Active on Instagram but no standalone website — QR menu + site would boost orders."
            ),
            "beauty_care": (
                "Only on Instagram — a booking-enabled website would increase appointments."
            ),
            "health_medical": (
                "Only social media presence — trust and discoverability are low without a proper site."
            ),
            "fitness_sport": (
                "Instagram-only presence — a site with class schedules would convert more members."
            ),
            "education": (
                "Only on social media — a proper site with curriculum and pricing builds more trust."
            ),
            "retail_shops": (
                "Sells only through Instagram — a proper storefront site would scale revenue."
            ),
            "entertainment": (
                "Only social media — a website with gallery and booking would significantly help."
            ),
            "b2b_professional": (
                "Only social media — a professional website would attract corporate clients."
            ),
        }
        return templates_social.get(group)

    if status == "weak":
        templates_weak: Dict[str, str] = {
            "food_drink": (
                "Has a website but it lacks menu, contact, or booking features."
            ),
            "beauty_care": (
                "Website exists but has no online booking or service list."
            ),
            "health_medical": (
                "Website lacks appointment booking, doctor profiles, or service descriptions."
            ),
            "auto": (
                "Basic website with no service list, pricing, or booking."
            ),
            "real_estate_construction": (
                "Website exists but lacks portfolio, contact form, or project showcase."
            ),
            "hotels_tourism": (
                "Website exists but lacks room showcase, pricing, or booking system."
            ),
        }
        return templates_weak.get(group)

    return None


def _generic_reason(status: str) -> str:
    if status == "no_website":
        return "No website."
    if status == "social_only":
        return "Only social media presence (no standalone website)."
    if status == "weak":
        return "Very weak or problematic website."
    if status == "average":
        return "Average website with room for improvement."
    if status == "strong":
        return "Strong, modern website detected; excluded from outreach list."
    return f"Unclassified website status '{status}', default medium score."


@dataclass
class ExclusionDecision:
    exclude: bool
    score: int
    reason: str


def _looks_like_large_corporate(name: Optional[str], review_count: Optional[int]) -> bool:
    if not name:
        return False

    lowered = name.lower()
    if any(keyword in lowered for keyword in EXCLUDED_KEYWORDS):
        return True
    if lowered in EXCLUDED_EXACT_NAMES:
        return True

    if review_count is not None and review_count >= 800:
        return True

    return False


def score_lead(
    business_name: str,
    rating: Optional[float],
    review_count: Optional[int],
    website_info: WebsiteAnalysis,
    category: Optional[str] = None,
) -> ExclusionDecision:
    if _looks_like_large_corporate(business_name, review_count):
        return ExclusionDecision(
            exclude=True,
            score=0,
            reason="Large / corporate brand with strong presence; excluded.",
        )

    group = _detect_sales_category_group(category)
    cat_label = (category or "").strip() or "business"

    if website_info.status == "no_website":
        reason = _sales_insight_reason(group, "no_website", cat_label, review_count) or _generic_reason(
            "no_website"
        )
        return ExclusionDecision(exclude=False, score=10, reason=reason)

    if website_info.status == "social_only":
        reason = _sales_insight_reason(group, "social_only", cat_label, review_count) or _generic_reason(
            "social_only"
        )
        return ExclusionDecision(exclude=False, score=9, reason=reason)

    if website_info.status == "weak":
        reason = _sales_insight_reason(group, "weak", cat_label, review_count) or _generic_reason("weak")
        return ExclusionDecision(exclude=False, score=8, reason=reason)

    if website_info.status == "average":
        return ExclusionDecision(
            exclude=False,
            score=5,
            reason=_generic_reason("average"),
        )

    if website_info.status == "strong":
        return ExclusionDecision(
            exclude=True,
            score=0,
            reason=_generic_reason("strong"),
        )

    return ExclusionDecision(
        exclude=False,
        score=5,
        reason=_generic_reason(website_info.status),
    )


def is_food_service(category: Optional[str]) -> bool:
    """Check if a business category matches food & drink for QR menu scoring."""
    if not category:
        return False
    lowered = category.lower()
    return any(kw in lowered for kw in FOOD_DRINK_KEYWORDS)


def compute_qr_menu_score(category: Optional[str], lead_score: int) -> int:
    """
    QR Menu suitability score (0–10).

    Only non-zero for food-service businesses:
      lead_score 10 (no website)   -> 10
      lead_score 9  (social only)  ->  9
      lead_score 8  (weak)         ->  8
      other lead_scores            ->  5
    """
    if not is_food_service(category):
        return 0
    if lead_score >= 8:
        return lead_score  # 10, 9, or 8
    return 5


def compute_service_fit(category: Optional[str], lead_score: int) -> str:
    """
    Determine which services fit this lead.

    - Food-service category        -> "QR Menu" (always)
    - Lead score >= 8 (weak/none)  -> "Website" (additionally)
    Combined example: "QR Menu + Website"
    """
    parts: List[str] = []
    if is_food_service(category):
        parts.append("QR Menu")
    if lead_score >= 8:
        parts.append("Website")
    return " + ".join(parts)
