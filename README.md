# NYC Signal Review

NYC Signal Review is a local workbench for reviewing Manhattan traffic-signal complaints alongside NYPD collision reports. Search by street, case ID, or source ID. Open a case to see the complaint and collision timeline, read the source record, review recorded injury and fatality counts, and compare recent complaint volume. Record your own review status and notes, then download the case evidence and review history as Markdown.

This is Tejas Krishnan’s personal continuation of **NYC in Motion**, which placed third at the Rutgers Data Science Club Datathon 2026. Credit for the datathon project goes to the original team, including Satvik Singaraju and Samuel Haque. The original [team repository](https://github.com/satviks05/datathon-2026), [study write-up](docs/original-study.md), and Git history record the team’s contributions. The workbench and longer-history comparison were developed after the datathon.

## Run locally

Use Python 3.12. On macOS or Linux, run this from the repository root.

```sh
python3.12 -m workbench.serve
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). The workbench needs no API key or Python packages to run on macOS and Linux. It expands the bundled official snapshot on first launch. Allow about 500 MB for the expanded snapshot and another 500 MB during a refresh. Windows users can run `py -3.12 -m workbench.serve` and install `tzdata` if the system does not provide the America/New_York time zone.

The default queue shows intersections with evidence from both sources, ordered by the date of the latest record. Use the location filter to see all grouped intersections, individually flagged ambiguous or unmatched records, and saved analyst reviews. In a case, expand an event to inspect its published location fields, description or severity, dates, and source ID. The source link queries NYC Open Data for that ID. The current public row can differ from the frozen copy.

Review notes and statuses form a local append-only history in `data/workbench/local/analyst.sqlite`. Stop the workbench before copying this file for a backup. The workbench binds to loopback and is designed for a single analyst. The Markdown case summary includes these notes. Check the contents before sharing it. If a later snapshot removes a reviewed location, its notes remain accessible in Saved analyst reviews.

## Coverage and location evidence

The bundled snapshot contains **469,213 records from July 1, 2012 through October 31, 2026**, captured December 1, 2026. It includes records whose published borough is Manhattan.

| Official input | Included records | Event coverage |
| --- | ---: | --- |
| [311 Service Requests from 2010 to 2019](https://data.cityofnewyork.us/d/76ig-c548) | 61,740 | Jul 2012–Dec 2019 |
| [311 Service Requests from 2020 to Present](https://data.cityofnewyork.us/d/erm2-nwe9) | 50,322 | Jan 2020–Oct 2026 |
| [NYPD Motor Vehicle Collisions — Crashes](https://data.cityofnewyork.us/d/h9gi-nx95) | 357,151 | Jul 2012–Oct 2026 |

| Records | Grouped | Ambiguous | Unmatched |
| --- | ---: | ---: | ---: |
| 311 Traffic Signal Condition | 99,769 | 11,514 | 779 |
| NYPD collisions | 238,448 | 42,136 | 76,567 |

311 location grouping uses the two explicit intersection-street fields. Crash grouping uses the reported on-street and named cross-street values. The current crash portal displays swapped labels for `cross_street_name` and `off_street_name` relative to the values observed in its API. This extract uses `cross_street_name` for values such as “LAFAYETTE STREET” accompanying “EAST HOUSTON STREET”, and retains `off_street_name` for addresses such as “133 W 126 ST”. A named cross street is location evidence and can refer to a nearby street. [Official example crash record](https://data.cityofnewyork.us/resource/h9gi-nx95.json?%24where=collision_id%3D%2793e46831a1d34a2f8637e07643972743%27)

Case keys use spelling and order normalization of the two street names. The visible label comes from the records. Unresolved rows keep their own IDs and available source names or addresses. Incomplete or repeated pairs are ambiguous. When two reported coordinates for a normalized pair differ by more than 220 m, the workbench flags the pair’s records individually. Rows without a usable pair remain unmatched. The process keeps missing coordinates visible and performs no coordinate-only join, address geocoding, fuzzy alias linking, or signal inventory lookup.

The charts and weekly differences count published records in the selected case. A 311 descriptor is the public complaint description, and the 311 source has no severity field. The workbench displays severity for crashes based on recorded person counts and distinguishes missing counts from zero. A public ticket status or closure can change and does not verify repair. A street grouping does not verify the presence or condition of a signal asset. The borough filter excludes records with an absent borough, so period totals are not all Manhattan crashes. Changes in reporting, source revisions, and missing locations limit comparisons across time.

## Refresh and audit

With internet access and `curl` installed, run the refresh from the repository root.

```sh
python3.12 -m workbench.refresh
# Repeat the bundled date query against today’s portal contents.
python3.12 -m workbench.refresh --end 2026-11-01
```

The refresh defaults to July 1, 2012 through the start of the current New York month (exclusive). It requests stable ordered pages, reconciles page sizes with API counts, checks dataset schema and publication dates before and after extraction, and checks IDs, date bounds, borough, severity values, and database integrity. A refresh that would narrow coverage or remove more than 10% of a previously captured source is rejected. Only a validated temporary database replaces the published snapshot. If a refresh fails, the previous snapshot stays available and the workbench shows the failed attempt on reload.

Data & methods shows the snapshot cutoff and capture time, each source’s publication time and newest included event, and location-quality counts. The freshness badge reflects the age of the event window. It changes to “Older evidence window” after 62 days. Download the provenance JSON there for exact query filters, requested fields, sort keys, date bounds, row counts, and SHA-256 hashes of the ordered source payloads. Sources can revise historical rows, so an identical query can produce fresh counts or hashes. The optional `NYC_OPEN_DATA_APP_TOKEN` environment variable can be set for API rate limits.

A successful refresh compares published complaint status, descriptor, resolution text, closure date, and latest resolution-action date to the previous capture. The Complaint changes view dates those differences by when the workbench observed them. The first bundled capture has no earlier version history. The timeline still shows the public closure and resolution dates for individual requests.

## Chronological shortlist comparison

The experiment freezes 3,272 eligible normalized pairs using evidence from Jan 3, 2022 through Jan 1, 2023. Every rule scores the same **651,128 location-weeks** over **199 holdout weeks** from Jan 2, 2023 through Oct 25, 2026. Each week uses only earlier events as score inputs and selects exactly 50 locations, with a stable case ID tie break. Pair eligibility and coordinate checks for the experiment use pre-holdout records.

| Rule | Collisions captured | Share of eligible collisions | Share of all in-scope collisions |
| --- | ---: | ---: | ---: |
| Persistence, previous week’s collision count | 899 | 3.57% | 1.78% |
| Rolling baseline, eight-week mean collision count | 1,541 | 6.11% | 3.05% |
| Rolling baseline plus 0.25 × positive weekly complaint change | 1,159 | 4.60% | 2.29% |

The complaint-change rule captured 382 fewer collisions than the rolling baseline, a drop of 0.76 percentage points as a share of all in-scope collisions. It captured 260 more than persistence. The eligible denominator is 25,201 collisions. The all-in-scope denominator is 50,550 Manhattan-tagged collisions, including unresolved and ineligible records. The rules are retrospective and use the most recently published versions available in the frozen capture. Earlier availability and revision times were not reconstructed. These counts do not establish causal effects, exposure-adjusted risk, or the efficacy of inspections. The workbench queue uses observation dates.

The complete [weekly results and snapshot hashes](data/workbench/evaluation.json) are included. Rerun against the bundled snapshot in a new directory to compare with the saved figures. The command below requires a new or empty temporary directory.

```sh
python3.12 -m workbench.evaluate --directory /tmp/nyc-signal-benchmark --output /tmp/nyc-signal-evaluation.json
```

### Original NYC in Motion benchmark

The original Streamlit dashboard, source snapshots, forecasting code, and saved outputs remain available. This study used 500 m NYC grid cells, August 2025 training and September 2025 evaluation. Its combined model slightly improved MAE compared with its collision-only model, from 0.845225 to 0.841684, while pooled top-50 coverage fell from 5.5107% to 5.2461%. The workbench’s longer study uses a different geography, target universe, and denominator. See the [original study and reproduction instructions](docs/original-study.md) and [original committed metrics](data/processed/metrics.csv).

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-model.txt -r ui/requirements.txt
.venv/bin/python -m streamlit run app.py
```

## Checks

```sh
python3.12 -m unittest discover -s tests/workbench -v
.venv/bin/python -m unittest discover -s tests/backend -v
.venv/bin/python -m unittest discover -s tests/ui -v
.venv/bin/python -m unittest experiments.complaint_change.test_experiment -v

# Browser flow with the bundled evidence, a temporary notes database, and installed Chrome.
.venv/bin/python -m pip install playwright
PYTHONPATH=. .venv/bin/python tests/workbench/browser_check.py
```

The workbench checks cover source IDs, location ambiguity, collision severity, snapshot preservation after failure, review and complaint history, and chronological eligibility. The browser check covers location and timeline filters, review saves and persistence, Markdown and provenance downloads, and the mobile layout.
