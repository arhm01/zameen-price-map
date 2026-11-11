"""Stage 4: the numbers behind the write-up page (site/index.html).

Writes site/data/insights.json. Every figure quoted on the page comes from
this file, so re-running the pipeline after a new scrape updates the
write-up's charts and numbers together. Like the map data, it holds only
aggregates.

Analyses (all on rows usable_for_pricing unless noted):
  cities        city medians, middle half, plot/house ad mix, repeat-ad share,
                agency share (the last three on ALL scraped ads)
  gradient      median price per marla by distance from a fixed city-centre
                point (CENTRES below), in distance bands with 30+ listings
  size          within-neighbourhood size discount: in each neighbourhood
                with 3+ listings at both sizes, price per marla at 10 or 20
                marla divided by the price per marla at 5 marla; the median of
                those ratios. Comparing inside a neighbourhood removes the
                "big plots are in rich areas" effect a city-wide comparison has.
  brands        DHA Defence and Bahria Town across cities, with the median
                distance of their listings from the city centre
  hoods         neighbourhood = level-4 area, or level-3 if Zameen gives no
                level 4. Median price per marla, plus the median asking price
                at exactly 5, 10 and 20 marla (3+ listings) for the budget tool.
  spread        priciest tenth of neighbourhoods vs cheapest tenth (20+ listings)
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from zameen.config import City, Config
from zameen.mapdata import SITE_DATA

log = logging.getLogger("zameen.insights")

# Reference "centre" per city for the distance analysis: the main commercial
# core, picked by hand. Moving it a km or two changes the first band only.
CENTRES = {
    "lahore": ("Liberty / Gulberg", 31.5104, 74.3420),
    "karachi": ("Saddar", 24.8556, 67.0270),
    "islamabad": ("Blue Area", 33.7100, 73.0590),
    "faisalabad": ("Clock Tower", 31.4187, 73.0791),
}
BANDS = [0, 3, 6, 10, 15, 20, 30, 50]
MIN_BAND = 30
MIN_HOOD = 10
MIN_SIZE = 3
SIZES = (5, 10, 20)


def _km(lat, lng, c):
    la, lo = np.radians(lat), np.radians(lng)
    cl, co = np.radians(c[0]), np.radians(c[1])
    a = np.sin((la - cl) / 2) ** 2 + np.cos(la) * np.cos(cl) * np.sin((lo - co) / 2) ** 2
    return 2 * 6371 * np.arcsin(np.sqrt(a))


def _i(x):
    return None if x is None or pd.isna(x) else int(round(float(x)))


def _s(x):
    """A string, or None for any kind of missing value (None, NaN, pd.NA)."""
    return x if isinstance(x, str) else None


def _f(x, nd=3):
    return None if x is None or pd.isna(x) else round(float(x), nd)


def build_insights(cfg: Config, cities: list[City]) -> dict:
    frames = []
    for c in cities:
        p = cfg.data_dir / "processed" / c.key / "listings_latest.parquet"
        if p.exists():
            frames.append(pd.read_parquet(p))
    if not frames:
        raise RuntimeError("no processed listings; run `python -m zameen build` first")
    allads = pd.concat(frames, ignore_index=True)
    ok = allads[allads["usable_for_pricing"]].copy()
    names = {c.key: c.name for c in cities}
    cat_key = {"houses": "houses", "residential_plots": "plots"}

    # --- crawl totals from the snapshot manifests -------------------------
    crawl = []
    for c in cities:
        mans = sorted((cfg.data_dir / "raw" / c.key).glob("*/manifest.json"))
        mans = [json.loads(m.read_text()) for m in mans]
        mans = [m for m in mans if m["status"] == "finished"]
        if not mans:
            continue
        m = mans[-1]
        secs = sum(p["seconds"] for i in m["categories"].values() for p in i["passes"])
        crawl.append({
            "city": c.key, "name": c.name, "snapshot": m["snapshot_id"],
            "on_zameen": sum(i["reported_total"] for i in m["categories"].values()),
            "scraped": sum(i["unique_listings"] for i in m["categories"].values()),
            "requests": m.get("http_stats", {}).get("requests"), "seconds": round(secs),
        })

    # --- per city -----------------------------------------------------------
    city_rows = []
    for key in names:
        a = allads[allads["city"] == key]
        if a.empty:
            continue
        row = {"city": key, "name": names[key],
               "dup_share": _f(a["quality_flags"].str.contains("probable_duplicate").mean()),
               "agency_share": _f(a["agency_id"].notna().mean()),
               "plots_per_house": _f((a["category"] == "residential_plots").sum()
                                     / max((a["category"] == "houses").sum(), 1), 2)}
        for cat, short in cat_key.items():
            o = ok[(ok["city"] == key) & (ok["category"] == cat)]["price_per_marla"]
            row[short] = {"scraped": int((a["category"] == cat).sum()), "used": int(len(o)),
                          "med": _i(o.median()), "p25": _i(o.quantile(.25)), "p75": _i(o.quantile(.75))}
        city_rows.append(row)

    # --- distance from centre ----------------------------------------------
    geo = ok[(ok["has_exact_geography"] == True) & ok["city"].isin(CENTRES)].copy()  # noqa: E712
    geo["km"] = [_km(la, ln, CENTRES[c][1:]) for la, ln, c in zip(geo["lat"], geo["lng"], geo["city"])]
    geo["band"] = pd.cut(geo["km"], BANDS)
    gradient = []
    for (city, cat, band), g in geo.groupby(["city", "category", "band"], observed=True):
        if len(g) >= MIN_BAND:
            gradient.append({"city": city, "type": cat_key[cat], "from": int(band.left), "to": int(band.right),
                             "mid": (band.left + band.right) / 2, "med": _i(g["price_per_marla"].median()),
                             "n": int(len(g))})

    # --- neighbourhoods -----------------------------------------------------
    ok["hood_id"] = ok["l4_id"].fillna(ok["l3_id"])
    ok["hood"] = ok["l4_name"].fillna(ok["l3_name"])
    ok["parent"] = ok["l3_name"].where(ok["l4_id"].notna())
    ok["size_class"] = ok["area_marla"].round(1)
    hoods = []
    for (city, cat, hid), g in ok.groupby(["city", "category", "hood_id"]):
        if len(g) < MIN_HOOD:
            continue
        sizes = {}
        for s in SIZES:
            gs = g[g["size_class"] == s]
            if len(gs) >= MIN_SIZE:
                sizes[str(s)] = {"price": _i(gs["price_pkr"].median()), "n": int(len(gs)),
                                 "ppm": _i(gs["price_per_marla"].median())}
        geo_g = g[g["has_exact_geography"] == True]  # noqa: E712
        hoods.append({
            "city": city, "type": cat_key[cat], "id": str(hid), "name": g["hood"].iloc[0],
            "parent": _s(g["parent"].iloc[0]), "n": int(len(g)),
            "med": _i(g["price_per_marla"].median()), "sizes": sizes,
            "lat": _f(geo_g["lat"].median(), 5), "lng": _f(geo_g["lng"].median(), 5),
        })

    # --- within-neighbourhood size discount ----------------------------------
    size = {}
    by = ok[ok["size_class"].isin(SIZES)].groupby(["category", "city", "hood_id", "size_class"])
    med = by["price_per_marla"].median()[by.size() >= MIN_SIZE].unstack("size_class")
    for cat, short in cat_key.items():
        if cat not in med.index.get_level_values(0):
            continue
        m = med.loc[cat]
        out = {}
        for big in (10, 20):
            r = (m.get(big) / m.get(5)).dropna() if big in m and 5 in m else pd.Series(dtype=float)
            out[f"r{big}"] = {"ratio": _f(r.median()), "areas": int(len(r))}
        r = (m.get(20) / m.get(10)).dropna() if 20 in m and 10 in m else pd.Series(dtype=float)
        out["r20_10"] = {"ratio": _f(r.median()), "areas": int(len(r))}
        size[short] = out

    # --- brands across cities -------------------------------------------------
    brands = []
    for brand, l3 in [("DHA", "DHA Defence"), ("Bahria Town", "Bahria Town"),
                      ("Bahria Town", "Bahria Town Karachi")]:
        for (city, cat), g in ok[ok["l3_name"] == l3].groupby(["city", "category"]):
            if len(g) >= 20:
                gg = g[g["has_exact_geography"] == True]  # noqa: E712
                km = _km(gg["lat"].values, gg["lng"].values, CENTRES[city][1:]) if city in CENTRES else []
                brands.append({"brand": brand, "city": city, "type": cat_key[cat], "area": l3,
                               "km": _f(np.median(km), 1) if len(km) else None,
                               "med": _i(g["price_per_marla"].median()),
                               "p25": _i(g["price_per_marla"].quantile(.25)),
                               "p75": _i(g["price_per_marla"].quantile(.75)), "n": int(len(g))})

    # --- spread between neighbourhoods ----------------------------------------
    spread = []
    hdf = pd.DataFrame(hoods)
    for (city, typ), g in hdf[hdf["n"] >= 20].groupby(["city", "type"]):
        if len(g) < 10:
            continue
        hi, lo = g["med"].quantile(.9), g["med"].quantile(.1)
        top, bot = g.loc[g["med"].idxmax()], g.loc[g["med"].idxmin()]
        spread.append({"city": city, "type": typ, "p90": _i(hi), "p10": _i(lo), "ratio": _f(hi / lo, 2),
                       "hoods": int(len(g)),
                       "top": {"name": top["name"], "parent": _s(top["parent"]), "med": int(top["med"]), "n": int(top["n"])},
                       "bottom": {"name": bot["name"], "parent": _s(bot["parent"]), "med": int(bot["med"]), "n": int(bot["n"])}})

    # --- the most repeated single ad --------------------------------------------
    k = ["city", "category", "location_id", "price_pkr", allads["area_marla"].round(2).rename("a"), "rooms"]
    rep = allads.groupby(k).agg(n=("listing_id", "count"), agencies=("agency_id", "nunique"),
                                path=("location_path", "first")).reset_index().nlargest(1, "n").iloc[0]
    most_repeated = {"city": rep["city"], "type": cat_key[rep["category"]], "path": rep["path"],
                     "price": _i(rep["price_pkr"]), "marla": _f(rep["a"], 2), "ads": int(rep["n"]),
                     "agencies": int(rep["agencies"])}

    return {
        "snapshot_date": str(allads["scraped_at"].max())[:10],
        "totals": {"scraped": int(len(allads)), "used": int(len(ok)),
                   "on_zameen": sum(c["on_zameen"] for c in crawl),
                   "requests": sum(c["requests"] or 0 for c in crawl),
                   "seconds": sum(c["seconds"] for c in crawl), "cities": len(city_rows)},
        "crawl": crawl, "cities": city_rows, "centres": {k: v[0] for k, v in CENTRES.items()},
        "gradient": gradient, "size": size, "brands": brands, "hoods": hoods,
        "spread": spread, "most_repeated": most_repeated,
    }


def export_insights(cfg: Config, cities: list[City]) -> Path:
    data = build_insights(cfg, cities)
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    path = SITE_DATA / "insights.json"
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    log.info("insights: %s (%d KB, %d neighbourhoods)", path.name, path.stat().st_size // 1024, len(data["hoods"]))
    return path
