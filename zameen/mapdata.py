"""Stage 3: export compact JSON for the web map (site/).

One file per city, site/data/<city>.json, plus site/data/cities.json (the
index the map's city picker reads). Everything in them is AGGREGATE data:

  areas  - one entry per named Zameen location (levels 3-6) with its price
           stats and centre point, straight from aggregates/<city>/.
  hexes  - a hexagonal grid (Uber's H3, resolution 8: cells of ~0.74 km2,
           ~500 m across) with the median price per marla of the listings
           inside each cell. Zameen publishes no area boundaries, only points,
           so named areas can only be drawn as circles; the grid shows the
           same prices as a continuous surface that doesn't depend on how
           Zameen names places. Cells with fewer than HEX_MIN_LISTINGS clean
           listings are left out: too few to call a price, and it keeps
           single listings from being identifiable.
  breaks - colour-class boundaries: the city's clean listings split into
           fifths by price per marla, so each colour holds the same number of
           listings and the whole colour range is used in every city. Five, not
           more, because that is as many steps as one blue ramp can hold while
           each step stays visibly different (checked with a palette validator).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import h3
import numpy as np
import pandas as pd

from zameen.config import PROJECT_ROOT, City, Config

log = logging.getLogger("zameen.mapdata")

SITE_DATA = PROJECT_ROOT / "site" / "data"
HEX_RES = 8
HEX_MIN_LISTINGS = 3
N_CLASSES = 5


def _nice(x: float) -> int:
    """Round to 2 significant figures so legend labels read cleanly (46.37 lakh -> 46 lakh)."""
    if x <= 0:
        return 0
    mag = 10 ** (int(np.floor(np.log10(x))) - 1)
    return int(round(x / mag) * mag)


def _breaks(ppm: pd.Series) -> list[int]:
    qs = np.linspace(0, 1, N_CLASSES + 1)[1:-1]
    out = sorted({_nice(v) for v in ppm.quantile(qs)})
    return out


def _round(x, nd=0):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    return round(float(x), nd) if nd else int(round(float(x)))


def build_city(cfg: Config, city: City) -> dict:
    agg = pd.read_csv(cfg.aggregates_dir / city.key / "price_per_marla_latest.csv",
                      dtype={"location_id": str, "parent_id": str})
    listings = pd.read_parquet(cfg.data_dir / "processed" / city.key / "listings_latest.parquet")
    ok = listings[listings["usable_for_pricing"]]
    geo = ok[ok["has_exact_geography"] == True]  # noqa: E712

    out = {
        "key": city.key, "name": city.name,
        "snapshot_id": str(agg["snapshot_id"].iloc[0]),
        "scraped_at": str(listings["scraped_at"].max())[:10],
        "center": [_round(geo["lat"].median(), 5), _round(geo["lng"].median(), 5)],
        # 5th-95th percentile box: frames where most listings are; the far-off
        # schemes on the outskirts are one zoom-out away. (2nd-98th zoomed
        # Faisalabad out so far its core was a cluster of specks.)
        "bounds": [[_round(geo["lat"].quantile(0.05), 5), _round(geo["lng"].quantile(0.05), 5)],
                   [_round(geo["lat"].quantile(0.95), 5), _round(geo["lng"].quantile(0.95), 5)]],
        "categories": {},
    }
    for cat_key in agg["category"].unique():
        cat = cfg.categories[cat_key]
        a = agg[(agg["category"] == cat_key)]
        city_row = a[a["level"] == 2].iloc[0]
        areas = []
        for r in a[(a["level"] >= 3) & a["lat"].notna()].itertuples():
            areas.append({
                "id": r.location_id, "lvl": int(r.level), "name": r.location_name,
                "path": str(r.location_path).removeprefix(city.name + " > "),
                "parent": r.parent_id if isinstance(r.parent_id, str) else None,
                "n": int(r.n_listings), "med": _round(r.median_ppm), "mean": _round(r.mean_ppm),
                "p25": _round(r.p25_ppm), "p75": _round(r.p75_ppm),
                "size": _round(r.median_area_marla, 2), "price": _round(r.median_price),
                "lat": _round(r.lat, 5), "lng": _round(r.lng, 5),
                "low": bool(r.low_sample),
            })

        g = geo[geo["category"] == cat_key]
        cells = [h3.latlng_to_cell(la, ln, HEX_RES) for la, ln in zip(g["lat"], g["lng"])]
        hx = g.assign(cell=cells).groupby("cell")["price_per_marla"].agg(["count", "median"])
        hx = hx[hx["count"] >= HEX_MIN_LISTINGS]
        hexes = [{"n": int(row["count"]), "med": _round(row["median"]),
                  "b": [[round(la, 5), round(ln, 5)] for la, ln in h3.cell_to_boundary(cell)]}
                 for cell, row in hx.iterrows()]

        out["categories"][cat_key] = {
            "label": cat.label, "segment": cat.segment,
            "city": {"n": int(city_row["n_listings"]), "med": _round(city_row["median_ppm"]),
                     "mean": _round(city_row["mean_ppm"]), "p25": _round(city_row["p25_ppm"]),
                     "p75": _round(city_row["p75_ppm"])},
            "breaks": _breaks(ok.loc[ok["category"] == cat_key, "price_per_marla"]),
            "areas": areas,
            "hexes": hexes,
        }
    return out


def export_map(cfg: Config, cities: list[City]) -> list[Path]:
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    written = []
    for city in cities:
        if not (cfg.aggregates_dir / city.key / "price_per_marla_latest.csv").exists():
            log.warning("no aggregates for %s yet, skipping map export", city.key)
            continue
        data = build_city(cfg, city)
        path = SITE_DATA / f"{city.key}.json"
        path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        written.append(path)
        log.info("map data: %s (%d KB)", path.name, path.stat().st_size // 1024)

    # The index lists every configured city that has a data file, not just the
    # ones exported now. (site/data also holds insights.json, so match by city key.)
    index = []
    for key in cfg.cities:
        p = SITE_DATA / f"{key}.json"
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        index.append({"key": d["key"], "name": d["name"], "scraped_at": d["scraped_at"],
                      "categories": list(d["categories"]),
                      "listings": sum(c["city"]["n"] for c in d["categories"].values())})
    index.sort(key=lambda c: -c["listings"])
    (SITE_DATA / "cities.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    return written
