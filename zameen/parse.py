"""Turn a Zameen search page into listing records.

Zameen's pages are rendered on the server and ship their data to the browser
as one JSON blob: `window.state = {...};`. Under state.algolia.content it
holds the search result for that page: nbHits (total matches), nbPages and
25 `hits`, each a complete listing (price, area, GPS, location tree).
Reading that JSON is far more robust than scraping HTML cards, whose CSS
classes change with every redesign.

Two steps, kept separate on purpose:
  * extract_page(): HTML -> {meta, hits}. hits are trimmed of personal data
    (seller names and phone numbers are never stored) and saved raw to disk.
  * flatten_hit(): one trimmed hit -> one flat row for the dataset. Re-run
    this any time without touching the network.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

STATE_MARKER = "window.state = "

# 1 marla = 225 sq ft. That is the definition Zameen uses when it converts a
# seller's "5 marla" into the square metres it stores (5 marla -> 104.5 m2).
# Some parts of Punjab use a 272.25 sq ft marla in revenue records, but on
# Zameen every area is normalised with 225, so that's what we must divide by.
SQFT_PER_M2 = 10.763910416709722
SQFT_PER_MARLA = 225.0
M2_PER_MARLA = SQFT_PER_MARLA / SQFT_PER_M2   # ~20.903 m2

# Fields we keep from each hit. Everything else (seller name, phone numbers,
# photos, Urdu duplicates of text fields, agency logo) is dropped before saving.
KEEP_KEYS = {
    "id", "externalID", "slug", "title", "purpose", "price", "area", "rooms", "baths",
    "geography", "hasExactGeography", "location", "category", "createdAt", "updatedAt",
    "product", "isVerified", "state", "installments", "photoCount", "videoCount",
    "rentFrequency", "propertyTour", "permitNumber",
}
AGENCY_KEEP = {"externalID", "name", "product", "tier"}
PLACE_KEEP = {"externalID", "name", "level", "slug"}


class PageParseError(ValueError):
    pass


def extract_state(html: str) -> dict:
    i = html.find(STATE_MARKER)
    if i < 0:
        raise PageParseError("no window.state on page (layout changed, or not a search page)")
    try:
        state, _ = json.JSONDecoder().raw_decode(html, i + len(STATE_MARKER))
    except json.JSONDecodeError as e:
        raise PageParseError(f"window.state is not valid JSON: {e}") from e
    return state


def sanitize_hit(hit: dict) -> dict:
    out = {k: v for k, v in hit.items() if k in KEEP_KEYS}
    out["location"] = [{k: v for k, v in p.items() if k in PLACE_KEEP} for p in hit.get("location") or []]
    out["category"] = [{k: v for k, v in p.items() if k in {"externalID", "slug", "name", "level"}}
                       for p in hit.get("category") or []]
    agency = hit.get("agency")
    out["agency"] = {k: v for k, v in agency.items() if k in AGENCY_KEEP} if agency else None
    return out


def extract_page(html: str) -> dict:
    """Return {'nb_hits', 'nb_pages', 'hits_per_page', 'page', 'hits': [...]} for one search page."""
    state = extract_state(html)
    alg = state.get("algolia") or {}
    content = alg.get("content") or {}
    if "hits" not in content:
        raise PageParseError("window.state has no search result (state.algolia.content.hits)")
    page = None
    filters = alg.get("filters")
    if isinstance(filters, dict) and isinstance(filters.get("page"), dict):
        page = filters["page"].get("value")
    return {
        "nb_hits": content.get("nbHits"),
        "nb_pages": content.get("nbPages"),
        "hits_per_page": content.get("hitsPerPage"),
        "page": page,
        "hits": [sanitize_hit(h) for h in content["hits"]],
    }


def _ts(epoch) -> str | None:
    if epoch in (None, 0):
        return None
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc).isoformat()


def flatten_hit(hit: dict) -> dict:
    """One sanitized hit -> one flat dict of typed values (None where missing)."""
    price = hit.get("price")
    area_m2 = hit.get("area")
    price = float(price) if price not in (None, "") else None
    area_m2 = float(area_m2) if area_m2 not in (None, "") else None
    area_marla = area_m2 / M2_PER_MARLA if area_m2 else None
    area_sqft = area_m2 * SQFT_PER_M2 if area_m2 else None

    geo = hit.get("geography") or {}
    places = sorted(hit.get("location") or [], key=lambda p: p.get("level", 0))
    # Levels: 0 Pakistan, 1 province, 2 city, 3 main area, 4 sub-area, 5/6 society/block.
    by_level = {p.get("level"): p for p in places}
    deepest = places[-1] if places else {}

    cats = sorted(hit.get("category") or [], key=lambda c: c.get("level", 0))
    inst = hit.get("installments") or {}
    agency = hit.get("agency") or {}

    row = {
        "listing_id": str(hit.get("externalID")),
        "zameen_id": hit.get("id"),
        "url": f"https://www.zameen.com/Property/{hit['slug']}.html" if hit.get("slug") else None,
        "title": hit.get("title"),
        "purpose": hit.get("purpose"),
        "category_slug": cats[-1].get("slug") if cats else None,
        "price_pkr": price,
        "area_m2": area_m2,
        "area_sqft": area_sqft,
        "area_marla": area_marla,
        "price_per_marla": price / area_marla if price and area_marla else None,
        "price_per_sqft": price / area_sqft if price and area_sqft else None,
        "rooms": hit.get("rooms"),
        "baths": hit.get("baths"),
        "lat": geo.get("lat"),
        "lng": geo.get("lng"),
        "has_exact_geography": hit.get("hasExactGeography"),
        "location_id": deepest.get("externalID"),
        "location_name": deepest.get("name"),
        "location_level": deepest.get("level"),
        "location_path": " > ".join(p.get("name", "") for p in places if p.get("level", 0) >= 2),
    }
    for lv in range(2, 7):
        p = by_level.get(lv) or {}
        row[f"l{lv}_id"] = p.get("externalID")
        row[f"l{lv}_name"] = p.get("name")
    remaining = inst.get("remainingInstallments") or 0
    row.update({
        "created_at": _ts(hit.get("createdAt")),
        "updated_at": _ts(hit.get("updatedAt")),
        "listing_tier": hit.get("product"),     # superhot / hot / premium / ... (paid placement)
        "is_verified": hit.get("isVerified"),
        "state": hit.get("state"),
        "has_installment_plan": remaining > 0,
        "installment_count": remaining or None,
        "installment_advance_pkr": inst.get("advanceAmount"),
        "installment_monthly_pkr": inst.get("monthlyAmount"),
        "agency_id": agency.get("externalID"),
        "agency_name": agency.get("name"),
        "photo_count": hit.get("photoCount"),
        "video_count": hit.get("videoCount"),
    })
    return row
