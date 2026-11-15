"""Command line.

  python -m zameen run                      # scrape + build every enabled city
  python -m zameen scrape --city faisalabad # just download pages
  python -m zameen build  --city faisalabad # just rebuild data from saved pages
  python -m zameen map                      # just re-export the web map's data (site/data/)
  python -m zameen scrape --max-pages 2     # quick smoke test (2 pages per category)

Options:
  --city KEY          only this city (default: every enabled city in config.yaml)
  --category KEY      only this category (repeatable; default: every enabled one)
  --new               start a fresh snapshot even if a recent one is unfinished
  --config PATH       another config file
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

from zameen.build import build_snapshot
from zameen.config import DEFAULT_CONFIG, load_config
from zameen.crawl import crawl_city
from zameen.fetch import BlockedError, ChallengeError, Client
from zameen.insights import export_insights
from zameen.mapdata import export_map
from zameen.report import write_report

log = logging.getLogger("zameen")


def setup_logging(log_dir) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in (logging.StreamHandler(sys.stdout),
              logging.FileHandler(log_dir / f"run_{time.strftime('%Y%m%d')}.log", encoding="utf-8")):
        h.setFormatter(fmt)
        root.addHandler(h)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m zameen", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["run", "scrape", "build", "map"])
    ap.add_argument("--city")
    ap.add_argument("--category", action="append")
    ap.add_argument("--max-pages", type=int)
    ap.add_argument("--new", action="store_true")
    ap.add_argument("--snapshot", help="build: a specific snapshot id")
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    setup_logging(cfg.log_dir)

    if args.city:
        if args.city not in cfg.cities:
            ap.error(f"unknown city {args.city!r}; known: {', '.join(cfg.cities)}")
        cities = [cfg.cities[args.city]]
    else:
        cities = cfg.enabled_cities()
    if args.category:
        unknown = [c for c in args.category if c not in cfg.categories]
        if unknown:
            ap.error(f"unknown category {unknown}; known: {', '.join(cfg.categories)}")
        categories = [cfg.categories[c] for c in args.category]
    else:
        categories = cfg.enabled_categories()

    client = Client(cfg.http)
    for city in cities if args.command != "map" else []:
        if args.command in ("run", "scrape"):
            t0 = time.monotonic()
            try:
                snap = crawl_city(cfg, city, categories, client, max_pages=args.max_pages,
                                  force_new=args.new)
            except ChallengeError as e:
                log.error("%s: %s", city.key, e)
                log.error("zameen.com is asking automated clients to pass a bot check (checkbox/CAPTCHA). "
                          "Nothing new was scraped; the existing data, aggregates and site are unchanged. "
                          "This scraper won't try to get around it: re-run later to see if it has been lifted.")
                return 2
            except BlockedError as e:
                log.error("%s: %s. Pages saved so far are kept; re-run later to resume.", city.key, e)
                return 2
            mins = (time.monotonic() - t0) / 60
            st = client.stats
            log.info("%s scraped in %.1f min: %d requests, %d retries, %d blocks, %.0f MB of HTML (gzipped on the wire)",
                     city.key, mins, st["requests"], st["retries"], st["blocks"], st["bytes"] / 1e6)
        if args.command in ("run", "build"):
            result = build_snapshot(cfg, city, snapshot_id=args.snapshot)
            path = write_report(cfg, city, result)
            log.info("report: %s", path)
    if args.command in ("run", "build", "map"):
        export_map(cfg, cities)
        # The write-up compares cities, so it always uses every city that has data.
        export_insights(cfg, list(cfg.cities.values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
