"""Stage 1: walk every search page for each (city, category) and save it raw.

One snapshot = one city crawled once. Pages are saved as gzipped JSON under
    data/raw/<city>/<snapshot_id>/<category>/<sort>-p0001.json.gz
holding the page's totals and its 25 sanitized listings. A re-run within
`resume_within_hours` reuses pages already on disk, so an interrupted crawl
continues where it stopped instead of starting over.

Completeness strategy (see config.yaml `crawl`):
  pass 1  newest-first (date_desc): new ads can only cause duplicates
  check   unique listings vs nbHits Zameen reports for the category
  pass 2+ only if short: walk again sorted by price, which shuffles the
          pages so listings that slipped through a gap get picked up

Big cities: Zameen serves at most 400 pages (10,000 listings) per search;
page 401 returns HTTP 500. Any search over that is split into price bands
(price_min / price_max, both inclusive) and each band is crawled on its own.
Bands are split recursively until each fits. Faisalabad never needs it
(70 pages max); Lahore houses (~25,000) and Islamabad plots (~30,000) do.
"""

from __future__ import annotations

import gzip
import json
import shutil
import logging
import math
import time
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from zameen.config import Category, City, Config
from zameen.fetch import BlockedError, Client
from zameen.parse import PageParseError, extract_page

log = logging.getLogger("zameen.crawl")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Upper bound for price bands: 10,000 crore, far above any real listing.
PRICE_CEILING = 100_000_000_000


@dataclass(frozen=True)
class Slice:
    """A price band of one search. Slice() = no price filter (the whole category)."""
    price_min: int | None = None
    price_max: int | None = None

    @property
    def tag(self) -> str:
        if self.price_min is None and self.price_max is None:
            return "all"
        return f"pr{self.price_min or 0}-{self.price_max or PRICE_CEILING}"

    def split(self) -> tuple["Slice", "Slice"] | None:
        lo = self.price_min or 0
        hi = self.price_max or PRICE_CEILING
        if hi - lo < 2:
            return None
        # Geometric midpoint: prices span 5 orders of magnitude (lakhs to arabs),
        # so halving on a log scale splits the listings far more evenly.
        mid = int(math.sqrt(max(lo, 100_000) * hi))
        if not lo < mid < hi:
            mid = (lo + hi) // 2
        # Both bounds are inclusive on Zameen, so the two bands overlap at
        # `mid`: a listing priced exactly at mid appears in both (de-duplicated
        # later) rather than in neither.
        return Slice(lo, mid), Slice(mid, hi)


def page_url(cfg: Config, city: City, cat: Category, page: int, sort: str | None,
             sl: Slice = Slice()) -> str:
    url = f"{cfg.base_url}/{cat.slug}/{city.slug}-{city.location_id}-{page}.html"
    params = [f"sort={sort}"] if sort else []
    if sl.price_min is not None:
        params.append(f"price_min={sl.price_min}")
    if sl.price_max is not None:
        params.append(f"price_max={sl.price_max}")
    return f"{url}?{'&'.join(params)}" if params else url


class Snapshot:
    def __init__(self, root: Path, snapshot_id: str, city: City, manifest: dict | None = None):
        self.root = root
        self.id = snapshot_id
        self.city = city
        self.dir = root / city.key / snapshot_id
        self.manifest = manifest or {
            "snapshot_id": snapshot_id, "city": city.key, "status": "running",
            "started_at": utcnow().isoformat(), "finished_at": None, "categories": {},
        }

    @property
    def manifest_path(self) -> Path:
        return self.dir / "manifest.json"

    def save_manifest(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.manifest_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.manifest, indent=2), encoding="utf-8")
        tmp.replace(self.manifest_path)

    def page_path(self, cat: Category, sort: str, page: int, sl: Slice = Slice()) -> Path:
        return self.dir / cat.key / f"{sort}-{sl.tag}-p{page:04d}.json.gz"


def raw_root(cfg: Config) -> Path:
    return cfg.data_dir / "raw"


def list_snapshots(cfg: Config, city: City) -> list[Snapshot]:
    base = raw_root(cfg) / city.key
    out = []
    for d in sorted(base.glob("*/manifest.json")) if base.exists() else []:
        m = json.loads(d.read_text(encoding="utf-8"))
        out.append(Snapshot(raw_root(cfg), m["snapshot_id"], city, m))
    return out


def open_snapshot(cfg: Config, city: City, force_new: bool = False) -> Snapshot:
    """Resume a recent unfinished snapshot, or start a new one."""
    if not force_new:
        for snap in reversed(list_snapshots(cfg, city)):
            started = datetime.fromisoformat(snap.manifest["started_at"])
            if snap.manifest["status"] != "finished" and \
                    utcnow() - started < timedelta(hours=cfg.crawl.resume_within_hours):
                log.info("resuming snapshot %s (%s)", snap.id, snap.manifest["status"])
                snap.manifest["status"] = "running"
                return snap
    sid = utcnow().strftime("%Y%m%dT%H%M%SZ")
    snap = Snapshot(raw_root(cfg), sid, city)
    snap.save_manifest()
    log.info("new snapshot %s for %s", sid, city.name)
    return snap


def _write_gz_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    tmp.replace(path)   # atomic: a half-written file never looks like a finished page


def read_page_file(path: Path) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def fetch_page(cfg: Config, client: Client, snap: Snapshot, cat: Category, sort: str, page: int,
               sl: Slice = Slice()) -> dict:
    path = snap.page_path(cat, sort, page, sl)
    if path.exists():
        return read_page_file(path)
    url = page_url(cfg, snap.city, cat, page, sort, sl)
    resp = client.get(url)

    # Zameen silently redirects unknown slug/id combos to some other city
    # (e.g. "Faisalabad-385" lands on Abbottabad). Catch that before it
    # pollutes the data.
    expected = urlparse(url).path
    if urlparse(resp.url).path != expected:
        raise RuntimeError(f"{url} redirected to {resp.url}: check slug/location_id for "
                           f"{snap.city.key} or {cat.key} in config.yaml")

    record = {"url": url, "status": resp.status, "fetched_at": utcnow().isoformat(),
              "elapsed_s": round(resp.elapsed, 2), "sort": sort, "page": page,
              "price_min": sl.price_min, "price_max": sl.price_max}
    try:
        record.update(extract_page(resp.text))
    except PageParseError as e:
        if resp.status == 404:              # past the last page: expected, empty
            record.update({"nb_hits": None, "nb_pages": None, "hits": []})
        else:
            raise RuntimeError(f"could not parse {url}: {e}") from e
    _write_gz_json(path, record)
    return record


def _check_city(snap: Snapshot, cat: Category, first: dict) -> None:
    """Listings from the wrong city on page 1 = wrong location_id in config. Fail fast."""
    for h in first["hits"][:5]:
        ids = {str(p.get("externalID")) for p in h.get("location", []) if p.get("level") == 2}
        if str(snap.city.location_id) not in ids:
            raise RuntimeError(f"page 1 of {cat.key} has listings outside {snap.city.name}: "
                               "check location_id in config.yaml")


def plan_slices(cfg: Config, client: Client, snap: Snapshot, cat: Category,
                sort: str) -> tuple[int, list[tuple[Slice, dict]]]:
    """Fetch page 1 of the search; split into price bands until each fits in 400 pages.

    Returns (total listings Zameen reports, [(band, its page-1 record), ...]).
    """
    cap = cfg.crawl.max_pages_per_search
    stack = [Slice()]
    leaves: list[tuple[Slice, dict]] = []
    total = 0
    while stack:
        sl = stack.pop()
        first = fetch_page(cfg, client, snap, cat, sort, 1, sl)
        if sl == Slice():
            total = first.get("nb_hits") or 0
            _check_city(snap, cat, first)
        pages = first.get("nb_pages") or 0
        halves = sl.split() if pages > cap else None
        if halves:
            log.info("%s/%s: band %s has %d pages (> %d cap), splitting by price",
                     snap.city.key, cat.key, sl.tag, pages, cap)
            stack.extend(reversed(halves))
        else:
            if pages > cap:
                log.warning("%s/%s: band %s can't be split further; only %d of %d pages reachable",
                            snap.city.key, cat.key, sl.tag, cap, pages)
            leaves.append((sl, first))
    return total, leaves


def crawl_category(cfg: Config, client: Client, snap: Snapshot, cat: Category,
                   max_pages: int | None = None) -> dict:
    """Walk all pages of one category, with fill passes if coverage is short."""
    seen: set[str] = set()
    passes: list[dict] = []
    nb_hits = 0
    bands: list[Slice] = []
    cap = cfg.crawl.max_pages_per_search

    for i, sort in enumerate([cfg.crawl.main_sort, *cfg.crawl.fill_sorts]):
        if i > 0 and nb_hits and len(seen) / nb_hits >= cfg.crawl.target_coverage:
            break
        if i > 0:
            log.info("%s/%s: coverage %d/%d (%.1f%%) below target, fill pass sort=%s",
                     snap.city.key, cat.key, len(seen), nb_hits, 100 * len(seen) / nb_hits, sort)
        t0 = time.monotonic()
        if i == 0:
            nb_hits, leaves = plan_slices(cfg, client, snap, cat, sort)
            bands = [sl for sl, _ in leaves]
        else:   # fill passes reuse the bands found in the main pass
            leaves = [(sl, fetch_page(cfg, client, snap, cat, sort, 1, sl)) for sl in bands]

        before = len(seen)
        tasks: list[tuple[Slice, int]] = []
        for sl, first in leaves:
            seen.update(str(h["externalID"]) for h in first["hits"])
            last = min(first.get("nb_pages") or 0, cap, max_pages or cap)
            tasks += [(sl, p) for p in range(2, last + 1)]
        total_pages = len(tasks) + len(leaves)
        log.info("%s/%s sort=%s: Zameen reports %d listings; fetching %d pages in %d band(s)",
                 snap.city.key, cat.key, sort, nb_hits, total_pages, len(leaves))

        failed: list[str] = []
        done = len(leaves)
        # The pool is just a work queue; the AdaptiveLimiter inside the client
        # decides how many requests are actually in flight.
        with ThreadPoolExecutor(max_workers=cfg.http.max_concurrency) as pool:
            futures = {pool.submit(fetch_page, cfg, client, snap, cat, sort, p, sl): (sl, p)
                       for sl, p in tasks}
            pending = set(futures)
            while pending:
                finished, pending = wait(pending, timeout=30, return_when=FIRST_EXCEPTION)
                for fut in finished:
                    sl, p = futures[fut]
                    try:
                        rec = fut.result()
                    except BlockedError:
                        for f in pending:
                            f.cancel()
                        raise
                    except Exception as e:          # one bad page shouldn't sink the run
                        log.error("%s page %d failed: %s", sl.tag, p, e)
                        failed.append(f"{sl.tag}:{p}")
                        continue
                    seen.update(str(h["externalID"]) for h in rec["hits"])
                    done += 1
                if finished and (done % 50 < len(finished) or not pending):
                    log.info("  %s/%s sort=%s: %d/%d pages, %d unique listings, concurrency %d",
                             snap.city.key, cat.key, sort, done, total_pages, len(seen),
                             int(client.limiter.limit))
        passes.append({"sort": sort, "pages": total_pages, "failed_pages": failed,
                       "new_listings": len(seen) - before, "seconds": round(time.monotonic() - t0, 1)})
        if max_pages:
            break   # test runs: one pass only, coverage is meaningless

    info = {
        "reported_total": nb_hits,
        "unique_listings": len(seen),
        "coverage": round(len(seen) / nb_hits, 4) if nb_hits else None,
        "price_bands": [sl.tag for sl in bands],
        "passes": passes,
        "complete": max_pages is None,
    }
    snap.manifest["categories"][cat.key] = info
    snap.save_manifest()
    log.info("%s/%s done: %d unique of %d reported (%.2f%%)", snap.city.key, cat.key,
             len(seen), nb_hits or 0, 100 * (info["coverage"] or 0))
    return info


def crawl_city(cfg: Config, city: City, categories: list[Category], client: Client,
               max_pages: int | None = None, force_new: bool = False) -> Snapshot:
    snap = open_snapshot(cfg, city, force_new=force_new)
    snap.manifest["config_categories"] = [c.key for c in categories]
    snap.save_manifest()
    try:
        for cat in categories:
            crawl_category(cfg, client, snap, cat, max_pages=max_pages)
    except BlockedError:
        if not any(snap.dir.rglob("*.json.gz")):
            # Refused before a single page was saved: an empty snapshot would
            # only clutter data/raw, so drop it (build ignores it either way).
            shutil.rmtree(snap.dir, ignore_errors=True)
            log.info("removed empty snapshot %s", snap.id)
        else:
            snap.manifest["status"] = "blocked"
            snap.save_manifest()
        raise
    except BaseException:
        snap.manifest["status"] = "interrupted"
        snap.save_manifest()
        raise
    snap.manifest["status"] = "finished" if max_pages is None else "partial"
    snap.manifest["finished_at"] = utcnow().isoformat()
    snap.manifest["http_stats"] = dict(client.stats)
    snap.save_manifest()
    return snap
