"""URL building and price-band splitting (no network)."""

from zameen.config import load_config
from zameen.crawl import PRICE_CEILING, Slice, page_url


def test_page_url_plain_and_banded():
    cfg = load_config()
    city, cat = cfg.cities["faisalabad"], cfg.categories["houses"]
    assert page_url(cfg, city, cat, 3, "date_desc") == \
        "https://www.zameen.com/Houses_Property/Faisalabad-16-3.html?sort=date_desc"
    assert page_url(cfg, city, cat, 1, "date_desc", Slice(0, 5_000_000)).endswith(
        "Faisalabad-16-1.html?sort=date_desc&price_min=0&price_max=5000000")


def test_split_covers_range_with_overlapping_bounds():
    lo, hi = Slice().split()
    assert lo.price_min == 0 and hi.price_max == PRICE_CEILING
    assert lo.price_max == hi.price_min          # inclusive bounds overlap: no gap possible
    a, b = lo.split()
    assert a.price_min == 0 and a.price_max == b.price_min and b.price_max == lo.price_max


def test_split_stops_on_tiny_band():
    assert Slice(10, 11).split() is None


def test_tags_are_unique_per_band():
    assert Slice().tag == "all"
    assert Slice(0, 100).tag != Slice(100, 200).tag
