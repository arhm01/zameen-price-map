"""Stage 2: raw pages -> clean listing table -> price-per-marla by area.

No network access here; re-run as often as you like (`python -m zameen build`).

Cleaning rules (rows are FLAGGED in `quality_flags`, never deleted; the
aggregates simply skip rows with an excluding flag):

  1. missing_price / missing_area   -> can't compute a price per marla
  2. area_too_small / area_too_large -> outside config quality.min/max_area_marla
  3. ppm_out_of_bounds              -> price per marla outside the global sanity band
                                      (catches "4.5 lakh" typed for "4.5 crore", rents
                                      posted as sales, total-society prices, ...)
  4. installment_plan               -> price on instalment ads is often the total
                                      payable over years, not a cash price
  5. probable_duplicate             -> same category + location + price + area (+ rooms)
                                      as another ad: usually the same plot/house posted
                                      by several agents (or re-posted by one). Each
                                      distinct price point counts once; the oldest ad
                                      is kept. Aggregates also report the median WITH
                                      duplicates, so the effect of this rule is visible.
  6. ppm_outlier                    -> far from its NEIGHBOURS' price: compared with the
                                      listing's own society/sub-area (level 4, or level 3
                                      if it has no level 4), both
                                        robust z of log(price/marla) > outlier_mad_z
                                        AND at least outlier_min_fold x off the median.
                                      Median/MAD so outliers can't hide by inflating the
                                      spread; the fold rule stops tight societies (where
                                      every plot is listed at the same rate) flagging a
                                      normal 20% difference. Groups smaller than
                                      outlier_min_group are not tested.
  7. wrong_category                 -> the ad is filed under the wrong type: a "house"
                                      whose title is about a plot or a shop/commercial
                                      unit and never mentions a house (0.4% of house
                                      ads), or a "plot" whose title describes a house
                                      and isn't about building one (0.15% of plots).
                                      Found when DHA Phase 4 Islamabad's houses came
                                      out at 16 lakh/marla: half its "houses" were plots.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd

from zameen.config import City, Config
from zameen.crawl import Snapshot, list_snapshots, read_page_file
from zameen.parse import flatten_hit

log = logging.getLogger("zameen.build")

# Title patterns for rule 7. Word boundaries keep "plot" from matching "plotting"
# and "home" from matching "homeland".
_HOUSE_WORDS = (r"house|home|villa|bungalow|portion|storey|story|\bbeds?\b|bedroom|room|floor|"
                r"constructed|built|structure")
_PLOT_WORDS = r"\bplots?\b|\bfile\b"
_COMMERCIAL_WORDS = r"\bcommercial\b|\bshop\b|\boffice\b|\bplaza\b"
_HOUSE_IN_PLOT = r"\bhouse\b|\bhome\b|\bvilla\b|\bbungalow\b|double stor|single stor|\bbeds?\b|bedroom"
_BUILDING_TALK = r"\bplots?\b|\bfile\b|\bland\b|possession|build|construct|dream|demolish"

EXCLUDING_FLAGS = {"wrong_category", "missing_price", "missing_area", "area_too_small", "area_too_large",
                   "ppm_out_of_bounds", "installment_plan", "probable_duplicate", "ppm_outlier"}

# Sort passes in priority order: when a listing was seen in several passes we
# keep the copy from the earliest pass (fresher data, the main crawl).
PASS_ORDER = {"date_desc": 0, "price_asc": 1, "price_desc": 2}


def load_listings(cfg: Config, snap: Snapshot) -> pd.DataFrame:
    rows = []
    for cat_key in snap.manifest["categories"]:
        cat = cfg.categories[cat_key]
        for path in sorted((snap.dir / cat_key).glob("*.json.gz")):
            page = read_page_file(path)
            for h in page["hits"]:
                r = flatten_hit(h)
                r.update({
                    "snapshot_id": snap.id, "city": snap.city.key, "category": cat.key,
                    "segment": cat.segment, "scraped_at": page["fetched_at"],
                    "_pass": PASS_ORDER.get(page["sort"], 9), "_page": page["page"],
                })
                rows.append(r)
    if not rows:
        raise RuntimeError(f"snapshot {snap.id} has no listings")
    df = pd.DataFrame(rows)
    n_raw = len(df)
    df = (df.sort_values(["category", "listing_id", "_pass", "_page"])
            .drop_duplicates(["category", "listing_id"], keep="first")
            .drop(columns=["_pass", "_page"])
            .reset_index(drop=True))
    log.info("%d listing rows read, %d unique (category, listing_id)", n_raw, len(df))
    # Explicit types so missing values stay missing (nullable Int64) instead of
    # turning numbers into floats/objects, and the Parquet schema is stable.
    for c in ["installment_count", "installment_advance_pkr", "installment_monthly_pkr",
              "rooms", "baths", "photo_count", "video_count", "location_level", "zameen_id"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
    for c in [c for c in df.columns if c.endswith(("_id", "_name"))] + ["location_path"]:
        if c != "zameen_id":
            df[c] = df[c].astype("string")
    return df


def add_quality_flags(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    q = cfg.quality
    flags: list[list[str]] = [[] for _ in range(len(df))]

    def mark(mask: pd.Series, name: str) -> None:
        for i in np.flatnonzero(mask.fillna(False).to_numpy()):
            flags[i].append(name)

    mark(df["price_pkr"].isna() | (df["price_pkr"] <= 0), "missing_price")
    mark(df["area_m2"].isna() | (df["area_m2"] <= 0), "missing_area")
    mark(df["area_marla"] < q.min_area_marla, "area_too_small")
    mark(df["area_marla"] > q.max_area_marla, "area_too_large")
    mark((df["price_per_marla"] < q.min_price_per_marla) | (df["price_per_marla"] > q.max_price_per_marla),
         "ppm_out_of_bounds")
    mark(df["has_installment_plan"], "installment_plan")

    title = df["title"].fillna("").str.lower()
    is_house, is_plot = df["category"] == "houses", df["category"] == "residential_plots"
    house_talk = title.str.contains(_HOUSE_WORDS)
    mark(is_house & ~house_talk & (title.str.contains(_PLOT_WORDS) | title.str.contains(_COMMERCIAL_WORDS)),
         "wrong_category")
    mark(is_plot & title.str.contains(_HOUSE_IN_PLOT) & ~title.str.contains(_BUILDING_TALK), "wrong_category")

    # Duplicates: the same property posted by several agents/agencies.
    # Only rows with a price and an area can be duplicates of each other.
    has_both = df["price_pkr"].notna() & df["area_marla"].notna()
    keyed = df[has_both].assign(_a=df["area_marla"].round(2)).sort_values("created_at")
    dup = keyed.duplicated(["category", "location_id", "price_pkr", "_a", "rooms"], keep="first")
    mark(dup.reindex(df.index, fill_value=False), "probable_duplicate")

    # Robust outliers, computed on rows that passed the checks above. Each
    # listing is compared only with its own neighbourhood: its society /
    # sub-area (level 4), or its main area (level 3) if it has no level 4.
    # An earlier version fell back to the main area for small societies, but
    # "Canal Road" spans gated societies at 60 lakh/marla and older schemes at
    # 8, so whole cheaper societies got flagged.
    pre_ok = pd.Series([not (set(f) & EXCLUDING_FLAGS) for f in flags], index=df.index)
    logp = np.log(df["price_per_marla"].where(pre_ok))
    hood = df["l4_id"].fillna(df["l3_id"])
    g = logp.groupby([df["category"], hood])
    size = g.transform("count")
    med = g.transform("median")
    mad = g.transform(lambda s: (s - s.median()).abs().median())
    dev = (logp - med).abs()
    # MAD 0 = every neighbour listed at the same rate; any deviation is "infinitely"
    # unusual, so the fold rule alone decides.
    z = np.where(mad > 0, dev / (1.4826 * mad), np.where(dev > 0, np.inf, 0.0))
    is_outlier = (size >= q.outlier_min_group) & (z > q.outlier_mad_z) & (dev >= np.log(q.outlier_min_fold))
    mark(is_outlier, "ppm_outlier")

    df = df.copy()
    df["quality_flags"] = [";".join(f) for f in flags]
    df["usable_for_pricing"] = [not (set(f) & EXCLUDING_FLAGS) for f in flags]
    return df


def aggregate(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Price-per-marla stats per (segment, category, location) at each configured level.

    Both the median and the mean are reported. The median is the headline
    number (one mis-typed price can drag a mean by millions; it barely moves a
    median). The mean is there because "average" is what people ask for.
    """
    ok = df[df["usable_for_pricing"]]
    # Sensitivity check for the duplicate rule: the same stats if every
    # repeated ad were counted (rows whose ONLY excluding flag is the duplicate one).
    only_dup = df["quality_flags"].map(lambda f: set(f.split(";")) & EXCLUDING_FLAGS == {"probable_duplicate"})
    with_dups = df[df["usable_for_pricing"] | only_dup]
    out = []
    for lv in cfg.aggregate.levels:
        id_col, name_col = f"l{lv}_id", f"l{lv}_name"
        sub = ok[ok[id_col].notna()]
        if sub.empty:
            continue
        wd = with_dups[with_dups[id_col].notna()].groupby(["category", id_col]).agg(
            n_ads_incl_duplicates=("listing_id", "count"),
            median_ppm_incl_duplicates=("price_per_marla", "median"),
        )
        exact = sub[sub["has_exact_geography"] == True]  # noqa: E712 (nullable bool)
        cent = exact.groupby(["category", id_col]).agg(lat=("lat", "median"), lng=("lng", "median"),
                                                       n_geo=("lat", "count"))
        agg = sub.groupby(["snapshot_id", "city", "segment", "category", id_col]).agg(
            location_name=(name_col, "first"),
            location_path=("location_path", lambda s: _path_to_level(s.iloc[0], lv)),
            parent_id=(f"l{lv - 1}_id", "first") if lv > 2 else (id_col, "first"),
            n_listings=("listing_id", "count"),
            median_ppm=("price_per_marla", "median"),
            mean_ppm=("price_per_marla", "mean"),
            p25_ppm=("price_per_marla", lambda s: s.quantile(0.25)),
            p75_ppm=("price_per_marla", lambda s: s.quantile(0.75)),
            min_ppm=("price_per_marla", "min"),
            max_ppm=("price_per_marla", "max"),
            median_price=("price_pkr", "median"),
            median_area_marla=("area_marla", "median"),
            median_price_per_sqft=("price_per_sqft", "median"),
            newest_listing=("created_at", "max"),
        ).reset_index()
        agg = agg.merge(cent.reset_index(), on=["category", id_col], how="left")
        agg = agg.merge(wd.reset_index(), on=["category", id_col], how="left")
        agg = agg.rename(columns={id_col: "location_id"})
        agg.insert(4, "level", lv)
        if lv == 2:
            agg["parent_id"] = None
        out.append(agg)
    res = pd.concat(out, ignore_index=True)
    res["n_geo"] = res["n_geo"].fillna(0).astype(int)
    res["low_sample"] = res["n_listings"] < cfg.aggregate.min_listings
    for c in ["median_ppm", "mean_ppm", "p25_ppm", "p75_ppm", "min_ppm", "max_ppm",
              "median_price", "median_price_per_sqft", "median_ppm_incl_duplicates"]:
        res[c] = res[c].round(0)
    res["median_area_marla"] = res["median_area_marla"].round(2)
    return res.sort_values(["category", "level", "n_listings"], ascending=[True, True, False]) \
              .reset_index(drop=True)


def _path_to_level(path: str, level: int) -> str:
    parts = path.split(" > ")
    return " > ".join(parts[: level - 1])   # path starts at level 2 (city)


def build_snapshot(cfg: Config, city: City, snapshot_id: str | None = None) -> dict:
    snaps = list_snapshots(cfg, city)
    if snapshot_id:
        snaps = [s for s in snaps if s.id == snapshot_id]
    else:
        snaps = [s for s in snaps if s.manifest["status"] in ("finished", "partial")]
    if not snaps:
        raise RuntimeError(f"no usable snapshot for {city.key} (run `python -m zameen scrape` first)")
    snap = snaps[-1]

    df = add_quality_flags(load_listings(cfg, snap), cfg)
    agg = aggregate(df, cfg)

    proc = cfg.data_dir / "processed" / city.key
    proc.mkdir(parents=True, exist_ok=True)
    df.to_parquet(proc / f"listings_{snap.id}.parquet", index=False)
    df.to_parquet(proc / "listings_latest.parquet", index=False)
    df.to_csv(proc / "listings_latest.csv", index=False, encoding="utf-8-sig")

    adir = cfg.aggregates_dir / city.key
    adir.mkdir(parents=True, exist_ok=True)
    agg.to_csv(adir / "price_per_marla_latest.csv", index=False)
    _append_history(agg, adir / "price_per_marla_history.csv")
    log.info("wrote %d listings and %d area rows for snapshot %s", len(df), len(agg), snap.id)
    return {"snapshot": snap, "listings": df, "aggregates": agg}


def _append_history(agg: pd.DataFrame, path: Path) -> None:
    """One file with every snapshot's area prices, so the map can show trends later."""
    if path.exists():
        old = pd.read_csv(path, dtype={"location_id": str, "parent_id": str})
        old = old[old["snapshot_id"] != agg["snapshot_id"].iloc[0]]   # rebuilding replaces
        agg = pd.concat([old, agg], ignore_index=True)
    agg.to_csv(path, index=False)
