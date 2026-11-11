"""Load and validate config.yaml into typed objects.

Validation lives here so a typo in the YAML fails loudly at start-up instead
of half-way through a crawl.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = PROJECT_ROOT / "config.yaml"


@dataclass(frozen=True)
class City:
    key: str
    name: str
    slug: str
    location_id: int
    enabled: bool


@dataclass(frozen=True)
class Category:
    key: str
    slug: str
    segment: str
    label: str
    enabled: bool


@dataclass(frozen=True)
class HttpSettings:
    start_concurrency: int
    max_concurrency: int
    ramp_up_after: int
    min_interval_seconds: float
    timeout_seconds: float
    max_retries: int
    user_agent: str
    max_consecutive_blocks: int


@dataclass(frozen=True)
class CrawlSettings:
    main_sort: str
    fill_sorts: list[str]
    target_coverage: float
    max_pages_per_search: int
    resume_within_hours: float


@dataclass(frozen=True)
class QualitySettings:
    min_area_marla: float
    max_area_marla: float
    min_price_per_marla: float
    max_price_per_marla: float
    outlier_mad_z: float
    outlier_min_fold: float
    outlier_min_group: int


@dataclass(frozen=True)
class AggregateSettings:
    levels: list[int]
    min_listings: int


@dataclass(frozen=True)
class Config:
    base_url: str
    cities: dict[str, City]
    categories: dict[str, Category]
    http: HttpSettings
    crawl: CrawlSettings
    quality: QualitySettings
    aggregate: AggregateSettings
    data_dir: Path
    aggregates_dir: Path
    report_dir: Path
    log_dir: Path
    source_path: Path = field(default=DEFAULT_CONFIG)

    def enabled_cities(self) -> list[City]:
        return [c for c in self.cities.values() if c.enabled]

    def enabled_categories(self) -> list[Category]:
        return [c for c in self.categories.values() if c.enabled]


class ConfigError(ValueError):
    pass


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise ConfigError(msg)


def load_config(path: Path | str = DEFAULT_CONFIG) -> Config:
    path = Path(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))

    cities = {
        key: City(key=key, name=v["name"], slug=v["slug"], location_id=int(v["location_id"]),
                  enabled=bool(v.get("enabled", False)))
        for key, v in raw["cities"].items()
    }
    categories = {
        key: Category(key=key, slug=v["slug"], segment=v["segment"], label=v.get("label", key),
                      enabled=bool(v.get("enabled", False)))
        for key, v in raw["categories"].items()
    }
    h = raw["http"]
    http = HttpSettings(
        start_concurrency=int(h["start_concurrency"]),
        max_concurrency=int(h["max_concurrency"]),
        ramp_up_after=int(h["ramp_up_after"]),
        min_interval_seconds=float(h["min_interval_seconds"]),
        timeout_seconds=float(h["timeout_seconds"]),
        max_retries=int(h["max_retries"]),
        user_agent=str(h["user_agent"]),
        max_consecutive_blocks=int(h["max_consecutive_blocks"]),
    )
    c = raw["crawl"]
    crawl = CrawlSettings(
        main_sort=str(c["main_sort"]),
        fill_sorts=[str(s) for s in c.get("fill_sorts", [])],
        target_coverage=float(c["target_coverage"]),
        max_pages_per_search=int(c["max_pages_per_search"]),
        resume_within_hours=float(c["resume_within_hours"]),
    )
    q = raw["quality"]
    quality = QualitySettings(
        min_area_marla=float(q["min_area_marla"]),
        max_area_marla=float(q["max_area_marla"]),
        min_price_per_marla=float(q["min_price_per_marla"]),
        max_price_per_marla=float(q["max_price_per_marla"]),
        outlier_mad_z=float(q["outlier_mad_z"]),
        outlier_min_fold=float(q["outlier_min_fold"]),
        outlier_min_group=int(q["outlier_min_group"]),
    )
    a = raw["aggregate"]
    aggregate = AggregateSettings(levels=[int(x) for x in a["levels"]], min_listings=int(a["min_listings"]))
    p = raw["paths"]

    def resolve(rel: str) -> Path:
        rp = Path(rel)
        return rp if rp.is_absolute() else PROJECT_ROOT / rp

    cfg = Config(
        base_url=raw["base_url"].rstrip("/"),
        cities=cities, categories=categories, http=http, crawl=crawl, quality=quality,
        aggregate=aggregate,
        data_dir=resolve(p["data_dir"]), aggregates_dir=resolve(p["aggregates_dir"]),
        report_dir=resolve(p["report_dir"]), log_dir=resolve(p["log_dir"]),
        source_path=path,
    )

    # --- sanity checks -------------------------------------------------------
    _require(1 <= http.start_concurrency <= http.max_concurrency,
             "http.start_concurrency must be between 1 and max_concurrency")
    # A hard ceiling so a config typo can't turn this into a flood.
    _require(http.max_concurrency <= 16, "http.max_concurrency above 16 is not allowed")
    _require(http.min_interval_seconds >= 0.05, "http.min_interval_seconds must be >= 0.05")
    _require("python-requests" not in http.user_agent.lower(), "set a descriptive http.user_agent")
    _require(0 < crawl.target_coverage <= 1, "crawl.target_coverage must be in (0, 1]")
    for cat in categories.values():
        _require(cat.segment in {"residential", "commercial"},
                 f"category {cat.key}: segment must be residential or commercial")
    _require(quality.min_area_marla < quality.max_area_marla, "quality: min_area_marla >= max_area_marla")
    _require(quality.outlier_min_fold > 1, "quality.outlier_min_fold must be > 1")
    _require(all(lv >= 2 for lv in aggregate.levels), "aggregate.levels start at 2 (city)")
    return cfg
