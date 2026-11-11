"""Parser tests on a synthetic page shaped like Zameen's (no real seller data in the repo)."""

import json

import pytest

from zameen.parse import M2_PER_MARLA, PageParseError, extract_page, flatten_hit


def make_hit(**over):
    hit = {
        "id": 1, "externalID": "111", "slug": "faisalabad_test_house-111-1", "title": "5 Marla House",
        "purpose": "for-sale", "price": 25_000_000, "area": 5 * M2_PER_MARLA, "rooms": 3, "baths": 3,
        "geography": {"lat": 31.4, "lng": 73.1}, "hasExactGeography": True,
        "location": [
            {"externalID": "1521", "name": "Pakistan", "level": 0, "slug": "/Pakistan-1521"},
            {"externalID": "1522", "name": "Punjab", "level": 1, "slug": "/Punjab-1522"},
            {"externalID": "16", "name": "Faisalabad", "level": 2, "slug": "/Faisalabad-16"},
            {"externalID": "1140", "name": "Canal Road", "level": 3, "slug": "/x"},
            {"externalID": "4890", "name": "Abdullah Gardens", "level": 4, "slug": "/y"},
        ],
        "category": [{"externalID": "1", "slug": "Homes", "level": 0},
                     {"externalID": "9", "slug": "Houses_Property", "level": 1}],
        "createdAt": 1794338415, "updatedAt": 1794338415, "product": "premium", "isVerified": True,
        "state": "active", "installments": {"remainingInstallments": 0}, "photoCount": 4, "videoCount": 0,
        "contactName": "Some Person", "phoneNumber": {"mobile": "+920000000000"},
        "agency": {"externalID": "9", "name": "Agency", "logo": {"url": "x"}, "product": "titanium"},
    }
    hit.update(over)
    return hit


def page_html(hits, nb_hits=2, nb_pages=1):
    state = {"algolia": {"filters": {"page": {"value": 1}},
                         "content": {"hits": hits, "nbHits": nb_hits, "nbPages": nb_pages, "hitsPerPage": 25}}}
    return f"<html><script>window.state = {json.dumps(state)};\nwindow.other = 1;</script></html>"


def test_extract_page_reads_totals_and_hits():
    page = extract_page(page_html([make_hit(), make_hit(externalID="222")], nb_hits=794, nb_pages=32))
    assert page["nb_hits"] == 794 and page["nb_pages"] == 32 and page["page"] == 1
    assert [h["externalID"] for h in page["hits"]] == ["111", "222"]


def test_personal_data_is_dropped():
    hit = extract_page(page_html([make_hit()]))["hits"][0]
    assert "contactName" not in hit and "phoneNumber" not in hit
    assert "logo" not in hit["agency"]


def test_flatten_computes_marla_and_location_levels():
    row = flatten_hit(extract_page(page_html([make_hit()]))["hits"][0])
    assert row["area_marla"] == pytest.approx(5.0)
    assert row["area_sqft"] == pytest.approx(1125.0)
    assert row["price_per_marla"] == pytest.approx(5_000_000)
    assert row["l2_name"] == "Faisalabad" and row["l3_name"] == "Canal Road" and row["l4_id"] == "4890"
    assert row["location_name"] == "Abdullah Gardens" and row["l5_id"] is None
    assert row["location_path"] == "Faisalabad > Canal Road > Abdullah Gardens"
    assert row["url"].endswith("/Property/faisalabad_test_house-111-1.html")


def test_missing_area_gives_null_not_zero():
    row = flatten_hit(make_hit(area=None))
    assert row["area_marla"] is None and row["price_per_marla"] is None


def test_installments_detected():
    row = flatten_hit(make_hit(installments={"remainingInstallments": 20, "advanceAmount": 1, "monthlyAmount": 2}))
    assert row["has_installment_plan"] and row["installment_count"] == 20


def test_non_search_page_raises():
    with pytest.raises(PageParseError):
        extract_page("<html><title>Security check | Zameen</title></html>")
