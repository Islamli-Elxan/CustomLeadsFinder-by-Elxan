from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import requests


@dataclass
class Business:
    name: str
    address: Optional[str] = None
    phone: Optional[str] = None
    website: Optional[str] = None
    maps_url: Optional[str] = None
    rating: Optional[float] = None
    review_count: Optional[int] = None
    category: Optional[str] = None
    city: Optional[str] = None
    # Populated if Places API ever returns a listing email (rare); kept for forward compatibility.
    maps_listing_email: Optional[str] = None


# Approximate city-center coordinates for location bias
CITY_COORDINATES: Dict[str, tuple] = {
    "baku": (40.4093, 49.8671),
    "sumqayit": (40.5855, 49.6317),
    "ganja": (40.6828, 46.3606),
    "mingachevir": (40.7703, 47.0596),
    "lankaran": (38.7536, 48.8511),
    "shaki": (41.1919, 47.1706),
    "shirvan": (39.9381, 48.9206),
    "nakhchivan": (39.2089, 45.4122),
    "shamakhi": (40.6319, 48.6364),
    "quba": (41.3614, 48.5131),
    "gabala": (40.9814, 47.8458),
    "barda": (40.3753, 47.1264),
    "lenkeran": (38.7536, 48.8511),
}

DEFAULT_LOCATION_RADIUS = 30000.0  # 30 km

# Field mask for Text Search (New) — prefixed with "places."
TEXT_SEARCH_FIELD_MASK = ",".join([
    "places.id",
    "places.displayName",
    "places.formattedAddress",
    "places.rating",
    "places.userRatingCount",
    "places.websiteUri",
    "places.internationalPhoneNumber",
    "places.nationalPhoneNumber",
    "places.googleMapsUri",
    "nextPageToken",
])

# Field mask for Place Details (New) — no prefix
DETAILS_FIELD_MASK = ",".join([
    "id",
    "displayName",
    "formattedAddress",
    "internationalPhoneNumber",
    "nationalPhoneNumber",
    "websiteUri",
    "googleMapsUri",
    "rating",
    "userRatingCount",
])


class GoogleMapsScraper:
    """
    Google Maps scraper using the Places API (New).

    Uses the v1 endpoints:
      - POST https://places.googleapis.com/v1/places:searchText
      - GET  https://places.googleapis.com/v1/places/{id}

    API key is passed via X-Goog-Api-Key header.
    """

    TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
    DETAILS_URL_BASE = "https://places.googleapis.com/v1/places/"

    def __init__(
        self,
        api_key: str,
        region: str = "AZ",
        language: str = "en",
        request_timeout: int = 15,
        debug: bool = False,
    ) -> None:
        self.api_key = api_key
        self.region = region
        self.language = language
        self.session = requests.Session()
        self.timeout = request_timeout
        self.debug = debug

    def _log(self, endpoint: str, status: str, city: str = "", category: str = "",
             error_message: str = "", result_count: int = 0) -> None:
        """Log API response status. Always logs errors; only logs OK when debug=True."""
        is_error = status not in ("OK", "ZERO_RESULTS")

        if is_error:
            parts = [f"[Places:{endpoint}] status={status}"]
            if error_message:
                parts.append(f'error="{error_message}"')
            if city:
                parts.append(f"city={city}")
            if category:
                parts.append(f"category={category}")
            print(" ".join(parts))
        elif self.debug:
            parts = [f"[Places:{endpoint}] status={status}"]
            if city:
                parts.append(f"city={city}")
            if category:
                parts.append(f"category={category}")
            parts.append(f"results={result_count}")
            print(" ".join(parts))

    def _api_headers(self, field_mask: str) -> Dict[str, str]:
        """Common headers for Places API (New) requests."""
        return {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.api_key,
            "X-Goog-FieldMask": field_mask,
        }

    def _get_location_bias(self, city: str) -> Optional[Dict[str, Any]]:
        """Return locationBias dict for a city, or None if city not in mapping."""
        coords = CITY_COORDINATES.get(city.lower().strip())
        if coords:
            lat, lng = coords
            return {
                "circle": {
                    "center": {"latitude": lat, "longitude": lng},
                    "radius": DEFAULT_LOCATION_RADIUS,
                }
            }
        return None

    def search_businesses(
        self,
        categories: List[str],
        cities: List[str],
        max_results_per_combo: int = 60,
    ) -> List[Business]:
        all_businesses: List[Business] = []

        for city in cities:
            for category in categories:
                query = f"{category} in {city}, Azerbaijan"
                try:
                    results = self._search_single_combo(
                        query=query,
                        category=category,
                        city=city,
                        max_results=max_results_per_combo,
                    )
                    all_businesses.extend(results)
                except Exception as exc:
                    self._log("searchText", "EXCEPTION", city=city, category=category,
                              error_message=str(exc))

        return all_businesses

    def _search_single_combo(
        self,
        query: str,
        category: str,
        city: str,
        max_results: int,
    ) -> List[Business]:
        businesses: List[Business] = []

        body: Dict[str, Any] = {
            "textQuery": query,
            "languageCode": self.language,
            "regionCode": self.region,
            "maxResultCount": min(max_results, 20),  # API max per page is 20
        }

        # Add location bias if we know the city coordinates
        location_bias = self._get_location_bias(city)
        if location_bias:
            body["locationBias"] = location_bias

        page_token: Optional[str] = None

        while True:
            if page_token:
                body["pageToken"] = page_token
                time.sleep(2)
            else:
                body.pop("pageToken", None)

            try:
                resp = self.session.post(
                    self.TEXT_SEARCH_URL,
                    json=body,
                    headers=self._api_headers(TEXT_SEARCH_FIELD_MASK),
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                self._log("searchText", "HTTP_ERROR", city=city, category=category,
                          error_message=str(exc))
                return businesses

            data = resp.json()

            # Check for HTTP-level errors (New API returns error in JSON body)
            if resp.status_code != 200:
                error_obj = data.get("error", {})
                api_status = error_obj.get("status", f"HTTP_{resp.status_code}")
                error_message = error_obj.get("message", resp.text[:200])
                self._log("searchText", api_status, city=city, category=category,
                          error_message=error_message)
                return businesses

            # Successful response
            places = data.get("places", [])

            if not places:
                self._log("searchText", "ZERO_RESULTS", city=city, category=category,
                          result_count=0)
            else:
                self._log("searchText", "OK", city=city, category=category,
                          result_count=len(places))

            for place in places:
                if len(businesses) >= max_results:
                    break
                business = self._build_business_from_place(place, category, city)
                businesses.append(business)

            if len(businesses) >= max_results:
                break

            page_token = data.get("nextPageToken")
            if not page_token:
                break

        return businesses

    def _build_business_from_place(self, place: dict, category: str, city: str) -> Business:
        """Build a Business from a Places API (New) place object."""
        display_name = place.get("displayName", {})
        name = display_name.get("text", "").strip() if isinstance(display_name, dict) else str(display_name).strip()
        address = place.get("formattedAddress")
        rating = place.get("rating")
        review_count = place.get("userRatingCount")
        website = place.get("websiteUri")
        phone = place.get("internationalPhoneNumber") or place.get("nationalPhoneNumber")
        maps_url = place.get("googleMapsUri")

        maps_listing_email: Optional[str] = None
        for key in ("email", "emailAddress", "businessEmail"):
            raw = place.get(key)
            if isinstance(raw, str) and "@" in raw:
                maps_listing_email = raw.strip()
                break

        return Business(
            name=name,
            address=address,
            phone=phone,
            website=website,
            maps_url=maps_url,
            rating=float(rating) if rating is not None else None,
            review_count=int(review_count) if review_count is not None else None,
            category=category,
            city=city,
            maps_listing_email=maps_listing_email,
        )
