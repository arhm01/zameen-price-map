"""Cleaning rules and aggregation on a tiny hand-made table."""

import pandas as pd
import pytest

from zameen.build import add_quality_flags, aggregate
from zameen.config import load_config


@pytest.fixture
def cfg():
    return load_config()


def row(i, ppm, marla=5.0, loc="A", cat="houses", **kw):
    r = {
        "listing_id": str(i), "category": cat, "segment": "residential", "snapshot_id": "S", "city": "fsd",
        "price_pkr": ppm * marla, "area_m2": marla * 20.9, "area_marla": marla, "price_per_marla": ppm,
        "price_per_sqft": ppm / 225, "rooms": 3, "location_id": loc, "location_path": f"Faisalabad > {loc}",
        "l2_id": "16", "l2_name": "Faisalabad", "l3_id": loc, "l3_name": loc, "l4_id": None, "l4_name": None,
        "l5_id": None, "l5_name": None, "l6_id": None, "l6_name": None,
        "lat": 31.0, "lng": 73.0, "has_exact_geography": True, "has_installment_plan": False,
        "created_at": f"2026-01-{i % 28 + 1:02d}",
        "title": "5 Marla House For Sale" if cat == "houses" else "5 Marla Plot For Sale",
    }
    r.update(kw)
    return r


def test_flags(cfg):
    rows = [row(i, 4_000_000 + i * 10_000) for i in range(10)]
    rows += [
        row(100, 4_000_000, marla=0.2),                 # area_too_small
        row(101, 10_000),                               # ppm_out_of_bounds
        row(102, 4_100_000, has_installment_plan=True), # installment_plan
        row(103, 4_000_000 + 0 * 10_000),               # duplicate of row 0 (same loc/price/area/rooms)
        row(104, 60_000_000),                           # outlier vs ~4M group
    ]
    df = add_quality_flags(pd.DataFrame(rows), cfg).set_index("listing_id")
    assert "area_too_small" in df.loc["100", "quality_flags"]
    assert "ppm_out_of_bounds" in df.loc["101", "quality_flags"]
    assert "installment_plan" in df.loc["102", "quality_flags"]
    assert "probable_duplicate" in (df.loc["103", "quality_flags"] + df.loc["0", "quality_flags"])
    assert "ppm_outlier" in df.loc["104", "quality_flags"]
    assert df.loc[[str(i) for i in range(1, 10)], "usable_for_pricing"].all()


def test_aggregate_levels_and_low_sample(cfg):
    rows = [row(i, 4_000_000) for i in range(6)] + [row(10 + i, 2_000_000, loc="B", rooms=i) for i in range(2)]
    df = add_quality_flags(pd.DataFrame(rows).assign(rooms=range(8)), cfg)
    agg = aggregate(df, cfg)
    city = agg[(agg["level"] == 2)].iloc[0]
    assert city["n_listings"] == 8
    a = agg[(agg["level"] == 3) & (agg["location_id"] == "A")].iloc[0]
    b = agg[(agg["level"] == 3) & (agg["location_id"] == "B")].iloc[0]
    assert a["median_ppm"] == 4_000_000 and not a["low_sample"]
    assert b["n_listings"] == 2 and b["low_sample"]


def test_wrong_category(cfg):
    rows = [
        row(1, 4_000_000, title="1 Kanal Plot for sale Margalla Enclave"),               # plot filed as house
        row(2, 4_000_000, title="D Markaz Commercial Plot 80x80"),                       # commercial filed as house
        row(3, 4_000_000, title="Brand new 1 kanal house, 6 beds"),                      # a real house
        row(4, 1_000_000, cat="residential_plots", title="11 Marla Fully Renovated House For Sale"),
        row(5, 1_000_000, cat="residential_plots", title="10 marla plot, ideal to build your dream house"),
    ]
    df = add_quality_flags(pd.DataFrame(rows), cfg).set_index("listing_id")
    flagged = {i for i in df.index if "wrong_category" in df.loc[i, "quality_flags"]}
    assert flagged == {"1", "2", "4"}
