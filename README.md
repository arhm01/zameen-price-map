# Zameen Price Map

A fast, resumable scraper that collects **every active for-sale listing** for a city on
[Zameen.com](https://www.zameen.com), Pakistan's largest property portal, and turns them into
**price per marla by area**, with houses and residential plots kept separate. These per-area tables will
feed an interactive price map; that comes later. This repo is the data pipeline.

Faisalabad is the first city. Adding another city, or commercial property, is a config change
(see [Adding cities and categories](#adding-cities-and-categories)).

Every design decision is explained, both here and in comments in the code, because this is also a learning
project.

> **Data notice.** Listing-level data is **not** in this repository. It is Zameen's content. Seller
> names and phone numbers are never stored at all. The repo has the code and the **per-area aggregate
> tables** (`aggregates/`), which are what the map needs. See [Data use](#data-use).

---

## Results at a glance

Faisalabad, snapshot `20261111T014934Z` (11 November 2026):

| | Houses | Residential plots |
|---|---:|---:|
| Listings Zameen reports | 794 | 1,750 |
| Listings scraped | **794 (100%)** | **1,750 (100%)** |
| Usable for pricing (after cleaning) | 677 | 1,115 |
| **City-wide median price per marla** | **PKR 46.0 lakh** | **PKR 11.8 lakh** |
| Mean price per marla | 45.4 lakh | 14.0 lakh |
| Middle 50% of listings | 35.7 – 53.8 lakh | 8.3 – 20.0 lakh |
| Main areas with 5+ listings | 23 | 18 |
| Societies / sub-areas with 5+ listings | 15 | 48 |
| Listings with exact GPS | 98.9% | 99.5% |

The crawl took **33 seconds**: 98 requests, 0 retries, 0 blocks.

Most expensive main areas (median per marla, 5+ listings):

| Houses | | Plots | |
|---|---:|---|---:|
| Canal Garden | 58.3 lakh | Canal Road | 24.3 lakh |
| Canal Road | 57.3 lakh | Eden Valley | 24.3 lakh |
| Four Season Housing | 55.0 lakh | Four Season Housing | 23.9 lakh |
| Eden Valley | 55.0 lakh | Eden Gardens | 23.6 lakh |
| ... cheapest: Khayaban Colony 2 | 25.2 lakh | ... cheapest: FDA City | 4.5 lakh |

All areas, coverage and data-quality numbers: [`reports/faisalabad_summary.md`](reports/faisalabad_summary.md).
Machine-readable per-area table: [`aggregates/faisalabad/price_per_marla_latest.csv`](aggregates/faisalabad/price_per_marla_latest.csv).

A house's price per marla is about **4x a plot's** in the same city. That is the construction, and it is
why houses and plots are never averaged together.

---

## Quick start

```bash
cd zameen-price-map
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python -m zameen run                       # scrape + build every enabled city
.venv/bin/python -m zameen scrape --max-pages 2      # 2-page smoke test per category
.venv/bin/python -m zameen build                     # rebuild tables from saved pages (no network)
.venv/bin/python -m pytest -q                        # tests
```

Options: `--city faisalabad`, `--category houses` (repeatable), `--new` (fresh snapshot instead of
resuming), `--config other.yaml`.

Re-running within 12 hours resumes the same snapshot and skips pages already on disk. After 12 hours,
`run` starts a new snapshot. Each snapshot's area prices are appended to `price_per_marla_history.csv`,
so price trends build up automatically if you run it on a schedule.

---

## How it works

```
 config.yaml ─► crawl.py ──────────────► data/raw/<city>/<snapshot>/<category>/*.json.gz
                 (fetch.py: parallel,        (25 listings per page, personal data removed)
                  self-throttling)
                                   build.py ──► data/processed/<city>/listings_latest.parquet / .csv
                                            ──► aggregates/<city>/price_per_marla_latest.csv   (committed)
                                            ──► aggregates/<city>/price_per_marla_history.csv  (committed)
                                  report.py ──► reports/<city>_summary.md                      (committed)
```

**1. Search pages only, never ad pages.** Zameen's search pages are rendered on the server and embed their
data as JSON (`window.state`). Each page holds 25 complete listings with price, area, GPS coordinates and the
full location tree (city > main area > sub-area > society > block). So one request gives 25 listings, and
the whole of Faisalabad takes about 100 requests. Reading that JSON is also far sturdier than scraping HTML
cards, whose CSS classes change with every redesign.

**2. Fast, without getting blocked** ([`zameen/fetch.py`](zameen/fetch.py)):

- *Honest User-Agent.* Zameen shows a JavaScript "Security check" page to clients that pretend to be a
  browser, and serves normal pages to clients that say what they are. Faking a browser would get us
  blocked, not unblocked.
- *Parallel requests with automatic speed control (AIMD, the idea TCP uses).* It starts with 4 requests in
  flight and adds one after every 10 clean responses, up to 8. Any 429, 5xx or timeout halves the number
  and pauses all requests briefly. So it runs as fast as the site allows and slows down by itself when the
  site struggles. In the Faisalabad run it reached 8 in flight without a single error.
- *A hard rate ceiling.* There is at least 0.15 s between any two request starts, so never more than about
  6.7 requests per second.
- *Gzip.* Pages are 1.3 MB of HTML but about 200 KB on the wire.
- *Hard stop.* After 3 block responses in a row the run stops. Pages already saved are kept, and the next
  run resumes.

**3. Completeness** ([`zameen/crawl.py`](zameen/crawl.py)). The goal is *every* listing, so:

- Pages are walked **newest first** (`sort=date_desc`). If an ad is posted during the crawl, everything
  shifts down one slot. That can only cause a *duplicate* on the next page, never a missed listing.
- After the crawl, unique listings are compared with the total Zameen reports. If coverage is under 99.5%
  (for example, ads deleted mid-crawl shifted pages up), the crawler walks again sorted by price, which
  shuffles everything onto different pages, then by price descending.
- **Zameen serves at most 400 pages (10,000 listings) per search.** Page 401 returns HTTP 500. Any search
  bigger than that is split into **price bands** (`price_min`/`price_max`) until each band fits, and each
  band is crawled on its own. Both bounds are inclusive on Zameen, so neighbouring bands overlap at the
  boundary price. A listing priced exactly at the boundary is counted twice and de-duplicated, rather than
  missed. Faisalabad never needs this (70 pages at most), but Lahore houses (~25,000) and Islamabad plots
  (~30,000) do. Tested by forcing a 10-page cap on Faisalabad houses: 6 bands, 794/794 listings.
- Zameen silently redirects a wrong city slug/ID to another city (`Faisalabad-385` lands on Abbottabad).
  The crawler checks both the final URL and the city of the first listings, and stops if they don't match.

**4. Cleaning and aggregation** ([`zameen/build.py`](zameen/build.py)). See [Data quality](#data-quality).

---

## Output: the per-area table

`aggregates/<city>/price_per_marla_latest.csv` has one row per **(category, location)** at **every level of
the location tree**, so the map can zoom from the whole city down to individual societies:

| level | meaning | Faisalabad examples |
|---|---|---|
| 2 | whole city | Faisalabad |
| 3 | main area | Canal Road, Citi Housing, Satiana Road, Wapda City |
| 4 | sub-area / society | East Canal Road, Citi Housing Sargodha Road, Wapda City - Block K |
| 5–6 | society inside a sub-area / block | Abdullah Gardens, Citi Housing Sargodha Road - Block C |

Columns:

| Column | Meaning |
|---|---|
| `segment`, `category` | `residential` / `commercial`; `houses`, `residential_plots`, ... |
| `level`, `location_id`, `location_name`, `location_path`, `parent_id` | Zameen's location ID and tree (`parent_id` links a society to its main area) |
| `n_listings` | clean listings used |
| **`median_ppm`** | **median price per marla (PKR): the headline number** |
| `mean_ppm` | mean price per marla (the "average") |
| `p25_ppm`, `p75_ppm`, `min_ppm`, `max_ppm` | spread |
| `median_price`, `median_area_marla`, `median_price_per_sqft` | typical deal in that area |
| `lat`, `lng`, `n_geo` | area centre: median of the listings' exact GPS points, and how many there were |
| `n_ads_incl_duplicates`, `median_ppm_incl_duplicates` | the same numbers if repeated ads were counted (see rule 5) |
| `low_sample` | fewer than 5 listings. Show it, but don't trust it much |
| `newest_listing`, `snapshot_id` | freshness |

**Why the median is the headline.** One typo ("4.5 lakh" for "4.5 crore") can move a mean by millions.
It barely moves a median. The mean is kept because "average" is what people ask for. In clean areas
the two sit close together, and a big gap between them is a warning sign in itself.

**Why 1 marla = 225 sq ft.** Zameen stores every area in square metres, converted from whatever unit the
seller typed, and uses 225 sq ft per marla for that conversion ("5 marla" is stored as 104.5 m²). Some
Punjab revenue records use 272.25 sq ft, but dividing Zameen's numbers by anything other than 225 would
make every "5 marla" listing come out as 4.1 marla. `area_m2` and `price_per_sqft` are kept too, if you
prefer units that can't be argued about.

---

## Data quality

Rows are **flagged, never deleted** (`quality_flags`, `usable_for_pricing` in the listing table). The price
tables use only unflagged rows.

| # | Flag | Rule | Faisalabad houses | Faisalabad plots |
|---|---|---|---:|---:|
| 1 | `missing_price` / `missing_area` | no price or area | 0 | 0 |
| 2 | `area_too_small` / `area_too_large` | under 1 marla or over 400 marla (20 kanal) | 0 | 1 |
| 3 | `ppm_out_of_bounds` | under PKR 50,000 or over 10 crore per marla | 0 | 1 |
| 4 | `installment_plan` | instalment ads: the price is often the total paid over years, not a cash price | 0 | 16 |
| 5 | `probable_duplicate` | same category, location, price, area and rooms as an older ad | 113 | 617 |
| 6 | `ppm_outlier` | at least 2x off its own society's median **and** robust z > 3.5 | 4 | 7 |

**Rule 5 (duplicates) is the big one, and a judgement call.** In new societies the same plot is often
posted by 4–6 agencies (in Citi Housing Samundri Road, one 5 marla plot at 42.5 lakh appears as 12 identical ads from 6 agencies), or one agent
re-posts it. Counting each ad would let the most heavily advertised society dominate the city figure, so
each distinct (location, size, price) counts once. The effect is visible, not hidden: the tables also carry
`median_ppm_incl_duplicates`. City-wide it moves houses from 46.0 to 47.5 lakh and plots from 11.8 to
11.0 lakh.

**Rule 6 (outliers) compares each listing with its neighbours,** meaning its own society/sub-area, never
the whole main area. "Canal Road" covers gated societies at 60 lakh/marla and older schemes at 8 lakh, so
comparing at that level wrongly flagged entire cheaper societies. The rule also needs a price at least
**2x** off the local median: in a society where every plot is listed at the same rate, the spread is
almost zero, and a z-score alone would flag a normal 20% difference. Areas with fewer than 8 listings are
not tested. What it does catch: a 5 marla plot at 4 lakh/marla in a society whose median is 18 lakh, and a
200 marla "house" (really land) on Canal Road.

---

## Known limitations

- **Asking prices, not sale prices.** These are what sellers ask on Zameen. Actual deals usually close lower,
  and nobody publishes those.
- **Zameen is not the whole market.** In Faisalabad it is dominated by planned societies (Citi Housing,
  Wapda City, Eden, Canal Road schemes). Older inner-city neighbourhoods are thinly listed or missing,
  which is why only 23 main areas have 5+ house listings. The map should show `low_sample` areas
  differently, and say that blank areas mean "no listings", not "no value".
- **Asking prices for plots sold as "files"** (allocation rights before a plot number exists) are a
  separate Zameen category and are not included.
- **One snapshot so far.** `price_per_marla_history.csv` builds trends only once the scraper runs regularly.
- **Some agents enter a corner or park-facing premium,** or round areas ("5 marla" for 4.8). The median per
  area absorbs this, but individual rows can be off by 5–10%.

---

## Adding cities and categories

Cities and categories live in [`config.yaml`](config.yaml). Lahore, Karachi, Islamabad, Rawalpindi and
Multan are already there with their Zameen IDs (all checked, 11 Nov 2026) and `enabled: false`. Commercial
plots, shops, offices and flats are there too, also off.

- **New city:** search it on zameen.com, copy `<Slug>-<id>` from the URL (`/Houses_Property/Faisalabad-16-1.html`
  gives slug `Faisalabad`, id `16`), add an entry and set `enabled: true`.
- **Commercial:** set `enabled: true` on `commercial_plots` / `shops` / `offices`. They come out with
  `segment: commercial`, so the map can show them as a separate layer.

Rough sizes (houses + residential plots, 11 Nov 2026), at ~3 pages/second:

| City | Listings | Pages | Est. time |
|---|---:|---:|---:|
| Faisalabad | 2,544 | 102 | 0.5 min (measured) |
| Multan | 5,553 | 223 | ~1.5 min |
| Rawalpindi | 6,611 | 265 | ~1.5 min |
| Karachi | 23,449 | 939 | ~5 min |
| Islamabad | 41,135 | 1,646 | ~10 min |
| Lahore | 57,404 | 2,297 | ~13 min |

---

## Tests

`pytest -q` runs 12 tests on synthetic pages: JSON extraction, removal of personal data, marla maths,
location levels, every cleaning rule, aggregation, URL building and price-band splitting. Fixtures are
made up, so no real seller data is committed.

## Project structure

```
config.yaml            what to scrape and how fast (cities, categories, throttle, cleaning thresholds)
zameen/
  fetch.py             parallel HTTP client: AIMD concurrency, retries, block detection
  crawl.py             snapshots, pagination, price-band splitting, coverage check + fill passes
  parse.py             window.state JSON -> sanitized hits -> flat rows (marla maths here)
  build.py             cleaning flags, de-duplication, per-area aggregation
  report.py            markdown summary per city
  __main__.py          CLI
aggregates/<city>/     per-area price tables (committed; these feed the map)
reports/               per-city summary
tests/
data/, logs/           raw pages and listing-level data (git-ignored)
```

## Data use

This is a personal, non-commercial analytics project. The scraper requests only public search pages that
`robots.txt` allows (`/Houses_Property/...`, `/Residential_Plots/...`), identifies itself in its
User-Agent, slows down by itself when the site struggles, and stops when blocked. Seller names and phone
numbers are dropped before anything is written to disk. Only aggregate per-area figures are published.
