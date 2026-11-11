"""Write a short markdown summary per city: coverage, data quality, top areas."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from zameen.config import City, Config

MAX_TABLE_ROWS = 75


def _pkr(x: float) -> str:
    """PKR in the units Pakistanis actually use: lakh (1e5) and crore (1e7)."""
    if pd.isna(x):
        return "n/a"
    if x >= 1e7:
        return f"{x / 1e7:.2f} crore"
    if x >= 1e5:
        return f"{x / 1e5:.1f} lakh"
    return f"{x:,.0f}"


def write_report(cfg: Config, city: City, result: dict) -> Path:
    snap, df, agg = result["snapshot"], result["listings"], result["aggregates"]
    m = snap.manifest
    lines = [f"# {city.name}: price per marla snapshot `{snap.id}`", ""]
    lines += [f"Crawl status: **{m['status']}**, started {m['started_at'][:16]} UTC.", ""]

    lines += ["## Coverage", "", "| Category | Zameen total | Unique scraped | Coverage | Passes |",
              "|---|---:|---:|---:|---|"]
    for key, info in m["categories"].items():
        passes = ", ".join(f"{p['sort']} ({p['pages']} pages, {p['seconds']:.0f}s)" for p in info["passes"])
        cov = f"{100 * info['coverage']:.2f}%" if info.get("coverage") is not None else "n/a"
        lines.append(f"| {cfg.categories[key].label} | {info['reported_total']:,} | "
                     f"{info['unique_listings']:,} | {cov} | {passes} |")
    if m.get("http_stats"):
        s = m["http_stats"]
        lines += ["", f"HTTP: {s['requests']:,} requests, {s['retries']} retries, {s['blocks']} blocks, "
                      f"{s['bytes'] / 1e6:.0f} MB of HTML."]

    lines += ["", "## Data quality", "",
              "Rows are flagged, never deleted. Flagged rows are left out of the price tables.", "",
              "| Category | Listings | Usable for pricing | Flag counts |", "|---|---:|---:|---|"]
    for cat, g in df.groupby("category"):
        counts = g["quality_flags"].str.split(";").explode()
        counts = counts[counts != ""].value_counts()
        fl = ", ".join(f"{k} {v}" for k, v in counts.items()) or "none"
        lines.append(f"| {cfg.categories[cat].label} | {len(g):,} | {int(g['usable_for_pricing'].sum()):,} | {fl} |")

    for cat in agg["category"].unique():
        a = agg[agg["category"] == cat]
        label = cfg.categories[cat].label
        city_row = a[a["level"] == 2]
        lines += ["", f"## {label}", ""]
        if not city_row.empty:
            r = city_row.iloc[0]
            lines.append(f"City-wide median **{_pkr(r['median_ppm'])} per marla** "
                         f"(mean {_pkr(r['mean_ppm'])}, IQR {_pkr(r['p25_ppm'])} to {_pkr(r['p75_ppm'])}, "
                         f"{int(r['n_listings']):,} listings).")
        for lv, title in [(3, "main areas"), (4, "sub-areas / societies")]:
            t = a[(a["level"] == lv) & ~a["low_sample"]]
            if t.empty:
                continue
            # Big cities have hundreds of areas; keep the report readable and
            # leave the complete list to the CSV.
            n_all = len(t)
            t = t.nlargest(MAX_TABLE_ROWS, "n_listings").sort_values("median_ppm", ascending=False)
            heading = (f"### All {title} with at least {cfg.aggregate.min_listings} listings"
                       if n_all <= MAX_TABLE_ROWS else
                       f"### The {MAX_TABLE_ROWS} most-listed {title} (of {n_all} with "
                       f"{cfg.aggregate.min_listings}+ listings; all are in aggregates/{city.key}/)")
            lines += ["", f"{heading}, most expensive first", "",
                      "| Area | Listings | Median / marla | Mean / marla | Typical size (marla) |",
                      "|---|---:|---:|---:|---:|"]
            for _, r in t.iterrows():
                lines.append(f"| {r['location_path'].removeprefix(city.name + ' > ')} | {int(r['n_listings'])} | "
                             f"{_pkr(r['median_ppm'])} | {_pkr(r['mean_ppm'])} | {r['median_area_marla']:g} |")

    cfg.report_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.report_dir / f"{city.key}_summary.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
