# Data and study methods

## Coverage

The bundled snapshot was captured December 1, 2026. It contains records dated July 1, 2012 through October 31, 2026 with Manhattan published as the borough. The 311 selection is restricted to Traffic Signal Condition.

| Source | Included records | Event coverage |
| --- | ---: | --- |
| [311 Service Requests from 2010 to 2019](https://data.cityofnewyork.us/d/76ig-c548) | 61,740 | Jul 2012–Dec 2019 |
| [311 Service Requests from 2020 to Present](https://data.cityofnewyork.us/d/erm2-nwe9) | 50,322 | Jan 2020–Oct 2026 |
| [NYPD Motor Vehicle Collisions — Crashes](https://data.cityofnewyork.us/d/h9gi-nx95) | 357,151 | Jul 2012–Oct 2026 |

| Record type | Grouped | Ambiguous | Unmatched |
| --- | ---: | ---: | ---: |
| 311 complaints | 99,769 | 11,514 | 779 |
| NYPD collisions | 238,448 | 42,136 | 76,567 |

311 grouping uses the two published intersection-street fields. Collision grouping uses the recorded on-street and named cross-street fields. In the bundled extract, `cross_street_name` held values such as “LAFAYETTE STREET”, and `off_street_name` held addresses such as “133 W 126 ST”. The portal displayed the two labels in reverse. A crash cross street may be a reference to a nearby location. [Example crash record](https://data.cityofnewyork.us/resource/h9gi-nx95.json?%24where=collision_id%3D%2793e46831a1d34a2f8637e07643972743%27)

A case label comes from the source records. The case key uses the two street names after basic spelling normalization, in alphabetical order. Incomplete or repeated pairs are ambiguous. If points for the same pair disagree by more than 220 m, the records are flagged individually. Records without a usable pair are unmatched. Missing coordinates remain visible. There is no address geocoding, fuzzy alias matching, or signal inventory lookup.

Complaint descriptions use the public 311 descriptor. Crash severity uses published injury and fatality counts, and missing values stay distinct from zero. Ticket closures and spatial matches provide context for field review. Neither source verifies an equipment fault or repair. Records with missing boroughs fall outside the extract. Updating records, changes in reporting, and missing locations limit comparisons across years.

## Refresh

Run with Internet access and `curl`.

```sh
python3.12 -m workbench.refresh
```

The default range begins July 1, 2012 and ends at the start of the current New York month. Use `--end 2026-11-01` to repeat the bundled date query. The portal can revise historical rows. Set `NYC_OPEN_DATA_APP_TOKEN` if you need an API token for rate limits.

The refresh checks source schemas and publication times, reconciles paged records with API counts and the latest reported event, and validates IDs, dates, boroughs, crash severity fields, and database integrity. It rejects a narrower coverage interval or a drop of over 10% in a previously captured source. The newest interval is checked with a second aggregate query. A disagreement triggers one retry from the start of that interval. A valid temporary database replaces the current snapshot atomically. If a refresh fails, the workbench still opens the previous snapshot and shows the failed attempt.

Each successful refresh compares published complaint status, descriptor, resolution text, closure date, and resolution-action date to the previous capture. The workbench records the date it observed each difference. The first capture contains the public dates included in the original rows. **Data & results** shows the capture, event window, source publication dates, and quality counts. Its provenance download includes query windows, requested fields, row counts, and source hashes. The page header marks the event window as older after 62 days.

Maintainers can package a validated local snapshot for offline use with `python3.12 -m workbench.seed`. The resulting ZIP contains JSON lines for the manifest, cases, source events, and observed complaint changes. Opening it never reads or packs the separate analyst notes database.

On December 2, 2026, the 311 API returned a page with 73 fewer rows than its count for the same interval. The failed refresh left the earlier snapshot readable. A later run retried the interval and published 471,342 records through the November 30 cutoff in a test directory. It recorded 12 changes to published 311 fields and preserved the saved review. The bundled October snapshot reproduces the study.

## Shortlist study

The study used Jan 3, 2022 through Jan 1, 2023 to fix the eligible set of 3,272 street pairs. It scores the same 651,128 location-weeks over 199 consecutive test weeks from Jan 2, 2023 through Oct 25, 2026. Each rule takes 50 locations per week using only events before that week for its score. Ties use the case ID. The coordinate checks and eligibility use pre-test evidence.

| Rule | Collisions captured | Share of eligible collisions | Share of all in scope |
| --- | ---: | ---: | ---: |
| Previous week’s collision count | 899 | 3.57% | 1.78% |
| Eight-week average collision count | 1,541 | 6.11% | 3.05% |
| Eight-week mean plus 0.25 × positive weekly complaint change | 1,159 | 4.60% | 2.29% |

The complaint-change rule captured 382 fewer collisions than the rolling baseline. The two denominators are 25,201 eligible and 50,550 in-scope collisions. The in-scope count includes unresolved and ineligible records. This is a retrospective ranking comparison. Publication-time versions were not reconstructed, and the analysis provides neither exposure-adjusted risk nor evidence of an effect from reviewing a location.

[Weekly results and source hashes](../data/workbench/evaluation.json) are saved in the repository and downloadable in the workbench. Recompute from the bundled snapshot in a new or empty directory.

```sh
python3.12 -m workbench.evaluate --directory /tmp/signal-review-check --output /tmp/signal-results.json
cmp data/workbench/evaluation.json /tmp/signal-results.json
```

## Checks

```sh
python3.12 -m unittest discover -s tests/workbench -v
```

For desktop and mobile browser checks, install Playwright in a virtual environment and use Chrome. The script starts an isolated workbench, exercises search, review, and downloads with JavaScript disabled, and checks the mobile layout.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install playwright
PYTHONPATH=. .venv/bin/python tests/workbench/browser_check.py
```

See [the original study](original-study.md) for the historical forecasting code, dashboard, and tests.
