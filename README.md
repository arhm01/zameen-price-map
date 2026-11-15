# Zameen Price Map

A fast, resumable scraper that collects **every active for-sale listing** for a city on
[Zameen.com](https://www.zameen.com), Pakistan's largest property portal, and turns them into
**price per marla by area**, with houses and residential plots kept separate. The results are published
as a **portfolio write-up with dashboards and a live price map** ([`site/`](site/), see
[The write-up and the map](#the-write-up-and-the-map)).

Cities so far: **Faisalabad, Lahore, Islamabad and Karachi**. Adding another city, or commercial property, is a config
change (see [Adding cities and categories](#adding-cities-and-categories)).

Every design decision is explained, both here and in comments in the code, because this is also a learning
project.

> **Status (15 November 2026): scraping is paused by Zameen.** Zameen now answers scripted clients on every
> page, including the homepage, with HTTP 401 and a checkbox/CAPTCHA bot check
> (`www-authenticate: hb-interstitialCheckbox, hb-interstitialCaptcha`). The search pages are still allowed by
> robots.txt, but a challenge meant for a human is a clear "no", so the scraper doesn't try to get around it.
> It stops after the first challenged request (no retries), deletes the empty snapshot and leaves everything
> else as it was. All data, aggregates and the site come from the **11 November 2026** snapshot
> (124,521 listings). Re-run `python -m zameen run` later: if Zameen lifts the check, it carries on as normal.

> **Data notice.** Listing-level data is **not** in this repository. It is Zameen's content. Seller
> names and phone numbers are never stored at all. The repo has the code and the **per-area aggregate
> tables** (`aggregates/`), which are what the map needs. See [Data use](#data-use).

---

## Results at a glance

Snapshots of 11 November 2026. Houses and residential plots, for sale:

| City | Type | On Zameen | Scraped | Used for pricing | **Median / marla** | Mean / marla | Middle 50% | Main areas 5+ | Sub-areas 5+ | Exact GPS |
|---|---|---:|---:|---:|---:|---:|---|---:|---:|---:|
| Faisalabad | Houses | 794 | 794 (100.00%) | 675 | **46.0 lakh** | 45.4 lakh | 35.7 lakh – 53.8 lakh | 23 | 15 | 98.9% |
| Faisalabad | Plots | 1,750 | 1,750 (100.00%) | 1,114 | **11.8 lakh** | 14.0 lakh | 8.2 lakh – 19.9 lakh | 18 | 48 | 99.5% |
| Lahore | Houses | 25,013 | 25,006 (99.97%) | 16,208 | **45.8 lakh** | 48.7 lakh | 37.5 lakh – 55.6 lakh | 167 | 247 | 98.3% |
| Lahore | Plots | 32,391 | 32,389 (99.99%) | 16,494 | **16.2 lakh** | 17.8 lakh | 11.0 lakh – 23.0 lakh | 134 | 258 | 96.8% |
| Islamabad | Houses | 10,847 | 10,847 (100.00%) | 7,739 | **57.8 lakh** | 68.0 lakh | 44.7 lakh – 84.4 lakh | 77 | 125 | 99.1% |
| Islamabad | Plots | 30,286 | 30,286 (100.00%) | 14,672 | **15.5 lakh** | 19.4 lakh | 10.0 lakh – 23.0 lakh | 94 | 199 | 99.5% |
| Karachi | Houses | 12,055 | 12,055 (100.00%) | 7,909 | **62.5 lakh** | 70.9 lakh | 45.8 lakh – 85.0 lakh | 46 | 174 | 99.2% |
| Karachi | Plots | 11,394 | 11,394 (100.00%) | 6,506 | **18.2 lakh** | 27.3 lakh | 8.5 lakh – 36.0 lakh | 36 | 168 | 99.3% |

| Crawl | Snapshot | Listings scraped / on Zameen | Requests | Time | Retries | Blocks |
|---|---|---:|---:|---:|---:|---:|
| Faisalabad | `20261111T014934Z` | 2,544 / 2,544 | 98 | 33 s | 0 | 0 |
| Lahore | `20261111T020818Z` | 57,395 / 57,404 | 2,319 | 7.1 min | 0 | 0 |
| Islamabad | `20261111T024010Z` | 41,133 / 41,133 | 1,663 | 4.7 min | 0 | 0 |
| Karachi | `20261111T024456Z` | 23,449 / 23,449 | 948 | 2.6 min | 0 | 0 |
| **All four** | | **124,521 / 124,530 (99.99%)** | 5,028 | | 0 | 0 |

Most and least expensive main areas (median per marla; Faisalabad areas with 5+ listings, the others 20+):

| City | Type | Top 3 | Cheapest |
|---|---|---|---|
| Faisalabad | Houses | Canal Garden (58.3 lakh), Canal Road (57.3 lakh), Four Season Housing (55.0 lakh) | Khayaban Colony 2 (25.2 lakh) |
| Faisalabad | Plots | Canal Road (24.3 lakh), Eden Valley (24.3 lakh), Four Season Housing (23.9 lakh) | FDA City (4.5 lakh) |
| Lahore | Houses | Gulberg (68.7 lakh), Cavalry Extension (60.0 lakh), Shadman (60.0 lakh) | Lahore Motorway City (17.1 lakh) |
| Lahore | Plots | Model Town (51.1 lakh), Johar Town (31.2 lakh), EME Society (27.5 lakh) | Bedian Road (2.8 lakh) |
| Islamabad | Houses | E-7 (175.0 lakh), F-6 (145.0 lakh), F-7 (139.8 lakh) | Bhara kahu (21.1 lakh) |
| Islamabad | Plots | F-11 (75.0 lakh), D-12 (68.1 lakh), G-13 (52.5 lakh) | E-19 (2.6 lakh) |
| Karachi | Houses | Navy Housing Scheme Karsaz (171.4 lakh), Hill Park (129.2 lakh), KDA Scheme 1 (113.4 lakh) | Bahria Town Karachi (27.6 lakh) |
| Karachi | Plots | Jamshed Town (69.4 lakh), DHA Defence (62.5 lakh), Gulshan-e-Iqbal Town (62.3 lakh) | Bahria Town Karachi (6.6 lakh) |

Full tables, coverage and data-quality numbers per city: [`reports/`](reports/) (e.g.
[`reports/lahore_summary.md`](reports/lahore_summary.md)). Machine-readable per-area tables:
[`aggregates/<city>/price_per_marla_latest.csv`](aggregates/).

**Things worth knowing before reading these numbers:**

- **A house's price per marla is about 3–4x a plot's** in the same city (Faisalabad 3.9x, Lahore 2.8x,
  Islamabad 3.7x, Karachi 3.4x). That gap is the construction, and it is why houses and plots are never
  averaged together.
- **City medians compare listings, not whole markets.** What gets listed differs by city. Faisalabad's Zameen
  listings sit mostly in its premium planned societies, so its houses look as expensive per marla as
  Lahore's (the parity holds even for same-size houses: 5 marla, 45.0 vs 47.8 lakh). Islamabad's plot median
  (15.5 lakh) is below Lahore's because thousands of its plot ads are in private schemes far outside the
  sectors (PECHS alone has 292 at about 4 lakh), while sector plots run 40–75 lakh.
- **Karachi has the widest plot spread** (middle 50%: 8.5 to 36.0 lakh): DHA City and Bahria Town Karachi
  (about 7 lakh) against DHA Defence (62.5 lakh).
- **Karachi prices in square yards.** 1 marla = 25 sq yd (Zameen's 225 sq ft marla), so divide any
  per-marla figure by 25: Karachi's 62.5 lakh/marla median house is about 2.5 lakh per sq yd.
- **Big names hide wide ranges.** "DHA Defence" in Lahore is one main area with 4,814 house listings, and its
  phases (level 4) differ a lot. The map should use level 4 wherever there are enough listings.

---

## The write-up and the map

[`site/`](site/) is a static site with no build step. To run it:

```bash
python3 -m http.server 8766 --directory site     # then open http://localhost:8766
```

- **`index.html`, the write-up** ("What a marla costs"). It has headline numbers, the live map embedded, and
  seven findings, each with a chart:
  1. **City ranking:** Karachi asks the most for houses and for plots.
  2. **Distance:** the location premium lives in the land. Islamabad plots fall about 21x from Blue Area
     to the edge, houses about 5x.
  3. **Size:** inside the same neighbourhood a 1-kanal plot asks about 21% less per marla than a 5-marla one.
  4. **Brands:** DHA and Bahria Town prices follow distance from the centre, not the brand.
  5. **Spread:** how far apart the priciest and cheapest neighbourhoods are, as an interactive ranking.
  6. **Budget tool:** what a given budget buys, by type and size, in every city.
  7. **Who sells:** agency share, repeat ads, and plot-to-house mix.

  It ends with how the data was built, and its caveats. Every number in the text is computed in the browser
  from `site/data/insights.json` (`python -m zameen map` writes it from the listing data, see
  `zameen/insights.py`), so a re-scrape updates text and charts together. Charts use
  [Observable Plot](https://observablehq.com/plot/), with hover tooltips, light/dark themes and phone layouts.
- **`map.html`, the live map**, described below. It is embedded in the write-up and also works full screen.

- **City switcher and Houses / Plots toggle.** The headline shows the city median and the middle half of listings.
- **Named areas:** one circle per Zameen location at its centre. Colour = median price per marla,
  size = number of listings, hollow dashed circle = fewer than 5 listings. Hover for the price; click for
  median, mean, middle-half range, comparison with the city median, and the typical plot/house.
- **Detail follows zoom:** main areas (Gulberg, DHA Defence) when zoomed out, sub-areas (DHA Phase 6),
  then societies/blocks as you zoom in. Places Zameen never subdivides stay visible at every level.
  "Main / Sub-area / Society" pins one level.
- **Grid:** hexagons of ~0.74 km² ([H3](https://h3geo.org) resolution 8) with the median of the listings
  inside. Zameen publishes points, not area boundaries, so this is the only honest way to show prices as a
  continuous surface. Cells need 3+ listings.
- **Units:** per marla, per sq ft, or per sq yd (how Karachi prices land).
- **Ranked list:** every area at the current detail level, priciest first, with search. Clicking one flies there.
- **Shareable state:** the URL hash holds city, type, layer, detail and unit
  (`#city=karachi&cat=residential_plots&layer=grid&unit=sqyd`).
- Works on phones (the panel becomes a bottom sheet) and follows the system light/dark theme.

**Colour.** One blue, light to dark, in 5 classes, with breaks at the city's **quintiles** of listing prices.
So each colour holds a fifth of that city's listings, and the full range is used in every city. Colours
are relative to the city, so the same shade does not mean the same price in Lahore and Faisalabad (the
legend shows the numbers). Five classes is as many as one hue can hold while neighbouring steps stay
distinguishable. The ramp was checked with a palette validator for monotone lightness, visible gaps
between steps, and contrast of the lightest step, in both light and dark mode. In dark mode the ramp
flips, so the most expensive class is always the highest-contrast one.

**Map data** (`python -m zameen map`, also run by `run` and `build`) is written to `site/data/<city>.json`.
It contains only aggregates: per-area statistics and grid cells with 3+ listings. Basemap: Esri gray
canvas (keyless).

---

## Quick start

```bash
cd zameen-price-map
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python -m zameen run                       # scrape + build every enabled city
.venv/bin/python -m zameen scrape --max-pages 2      # 2-page smoke test per category
.venv/bin/python -m zameen build                     # rebuild tables + map data from saved pages (no network)
.venv/bin/python -m zameen map                       # re-export only the map data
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
                                 mapdata.py ──► site/data/<city>.json (areas + hex grid)       (committed)
                                insights.py ──► site/data/insights.json (write-up numbers)     (committed)
                                                   └─► site/index.html (write-up) + map.html (map)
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
  missed. Faisalabad never needs this (70 pages at most). The big cities do: Lahore houses were split into 5
  price bands and plots into 7, Islamabad plots into 8, and Karachi and Islamabad houses into 2 each. Every
  category still reached 99.97–100% of Zameen's total.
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

| # | Flag | Rule |
|---|---|---|
| 1 | `missing_price` / `missing_area` | no price or area (0 rows in every city so far) |
| 2 | `area_too_small` / `area_too_large` | under 1 marla or over 400 marla (20 kanal) |
| 3 | `ppm_out_of_bounds` | under PKR 50,000 or over 10 crore per marla |
| 4 | `installment_plan` | instalment ads: the price is often the total paid over years, not a cash price |
| 5 | `probable_duplicate` | same category, location, price, area and rooms as an older ad |
| 6 | `ppm_outlier` | at least 2x off its own society's median **and** robust z > 3.5 |
| 7 | `wrong_category` | filed under the wrong type: a "house" whose title is about a plot or shop and never mentions a house, or a "plot" whose title describes a house (not building one) |

Rule 7 came from the data. DHA Phase 4 Islamabad's houses first came out at 16 lakh/marla, a third of the going
rate. Half its "houses" were plot ads ("Residential Plot Available For Sale", 0 rooms). With the rule, that
area reads 47.5 lakh.

Rows flagged, by city:

| City | Type | 2 too small / large | 3 out of bounds | 4 instalment | 5 duplicate | 6 outlier | 7 wrong category | Median: without vs with duplicates |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Faisalabad | Houses | 0 / 0 | 0 | 0 | 113 | 4 | 2 | 46.0 lakh vs 47.5 lakh |
| Faisalabad | Plots | 0 / 1 | 1 | 16 | 617 | 7 | 1 | 11.8 lakh vs 11.0 lakh |
| Lahore | Houses | 0 / 1 | 1 | 402 | 8,553 | 86 | 69 | 45.8 lakh vs 46.7 lakh |
| Lahore | Plots | 0 / 38 | 2 | 377 | 15,559 | 165 | 34 | 16.2 lakh vs 15.6 lakh |
| Islamabad | Houses | 1 / 2 | 1 | 37 | 2,934 | 56 | 88 | 57.8 lakh vs 58.0 lakh |
| Islamabad | Plots | 0 / 33 | 4 | 111 | 15,360 | 153 | 19 | 15.5 lakh vs 16.1 lakh |
| Karachi | Houses | 1 / 0 | 0 | 57 | 4,014 | 52 | 37 | 62.5 lakh vs 64.3 lakh |
| Karachi | Plots | 0 / 6 | 0 | 48 | 4,778 | 63 | 14 | 18.2 lakh vs 19.1 lakh |

**Rule 5 (duplicates) is the big one, and a judgement call.** In new societies the same plot is often
posted by 4–6 agencies (in Citi Housing Samundri Road, Faisalabad, one 5 marla plot at 42.5 lakh appears as 12 identical ads from
6 agencies; in Etihad Town Phase 4, Lahore, one 5 marla plot at 59 lakh appears **80 times from 24
agencies**), or one agent
re-posts it. Counting each ad would let the most heavily advertised society dominate the city figure, so
each distinct (location, size, price) counts once. The effect is visible, not hidden: the tables also carry
`median_ppm_incl_duplicates`. City-wide the effect is modest: the last column of the table above shows
the median moves by at most about 7% (Faisalabad plots) and usually 2–5%.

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
  which is why only 23 main areas have 5+ house listings. Lahore is far better covered (167), but its
  walled city and older central areas are still thin compared with DHA and Bahria. On the map, blank space
  means "no listings", not "no value", and areas with under 5 listings are drawn hollow.
- **Zameen's city lines are its own.** "Islamabad" includes Bahria Town, DHA and other schemes along the GT
  Road toward Rawalpindi, so Islamabad's map reaches well past the sectors.
- **Area centres are approximate.** A named area's circle sits at the median GPS point of its listings,
  not at an official centre. Zameen's coordinates are sometimes society-level rather than plot-level.
- **Asking prices for plots sold as "files"** (allocation rights before a plot number exists) are a
  separate Zameen category and are not included.
- **One snapshot so far.** `price_per_marla_history.csv` builds trends only once the scraper runs regularly.
- **Some agents enter a corner or park-facing premium,** or round areas ("5 marla" for 4.8). The median per
  area absorbs this, but individual rows can be off by 5–10%.

---

## Adding cities and categories

Cities and categories live in [`config.yaml`](config.yaml). Faisalabad, Lahore, Islamabad and Karachi are
enabled. Rawalpindi and Multan are already there with their Zameen IDs (checked 11 Nov 2026) and
`enabled: false`. Commercial
plots, shops, offices and flats are there too, also off.

- **New city:** search it on zameen.com, copy `<Slug>-<id>` from the URL (`/Houses_Property/Faisalabad-16-1.html`
  gives slug `Faisalabad`, id `16`), add an entry and set `enabled: true`.
- **Commercial:** set `enabled: true` on `commercial_plots` / `shops` / `offices`. They come out with
  `segment: commercial`, so the map can show them as a separate layer.

Sizes (houses + residential plots, 11 Nov 2026). Once the client reaches full speed it does about
5.4 pages/second (Lahore: 2,319 requests in 7.1 min):

| City | Listings | Pages | Time |
|---|---:|---:|---:|
| Faisalabad | 2,544 | 102 | 0.5 min (measured) |
| Lahore | 57,404 | 2,319 | 7.1 min (measured) |
| Islamabad | 41,133 | 1,663 | 4.7 min (measured) |
| Karachi | 23,449 | 948 | 2.6 min (measured) |
| Multan | 5,553 | ~225 | ~1 min |
| Rawalpindi | 6,611 | ~265 | ~1 min |

---

## Tests

`pytest -q` runs 16 tests on synthetic pages: JSON extraction, removal of personal data, marla maths,
location levels, every cleaning rule (including the wrong-category rule), aggregation, URL building, price-band splitting and the map's
colour breaks. Fixtures are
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
  mapdata.py           aggregates + H3 hex grid -> site/data/<city>.json
  insights.py          the write-up's analyses -> site/data/insights.json
  __main__.py          CLI
site/                  index.html + story.js/css (write-up), map.html + map.js/css (live map), data/
aggregates/<city>/     per-area price tables (committed)
reports/               per-city summary
tests/
data/, logs/           raw pages and listing-level data (git-ignored)
```

## Data use

This is a personal, non-commercial analytics project. The scraper requests only public search pages that
`robots.txt` allows (`/Houses_Property/...`, `/Residential_Plots/...`), identifies itself in its
User-Agent, slows down by itself when the site struggles, and stops when blocked. Seller names and phone
numbers are dropped before anything is written to disk. Only aggregate figures are published: per-area
statistics, and grid cells with at least 3 listings, so no single listing can be picked out.
