# NYC Signal Review

## 1. Project Definition

Reviewing a possible traffic-signal issue can mean looking through 311 tickets, police crash reports, and notes from earlier reviews. The records are useful, but they leave two separate questions. **Which intersections should get a closer look, and what should an analyst verify once a location is selected?**

NYC Signal Review brings those records into a searchable case file for reported Manhattan intersections. An analyst can trace each event back to its source, record what needs checking, and export a brief for a field visit or handoff. A separate historical study tests whether rising 311 complaint counts improve a weekly review list built from crash history.

## 2. Novelty and Importance

New York City’s Vision Zero map shows where fatal and injury crashes occurred and where the city has made safety interventions. NYC Signal Review focuses on a different task within that broader work. It helps an analyst assemble the evidence needed to review one intersection. [NYC Vision Zero View](https://www.nyc.gov/site/nypd/stats/traffic-data/traffic-fatalities.page)

The original **NYC in Motion** project tested whether 311 complaints improved next-week crash forecasts in 500-meter grid cells. The follow-up brings the analysis down to reported street pairs, adds a case-review workflow, and tests a fixed budget of 50 locations per week. At Spring Street and Sullivan Street, for example, an analyst can review two 311 reports about signal-control equipment and a separate injury crash, then document what to verify in the field. [Original forecasting study](docs/original-study.md)

## 3. Data and Methodology

The bundled snapshot contains **469,213 Manhattan records** dated July 2012 through October 2026.

| Source | Records |
| --- | ---: |
| [NYC 311 traffic-signal complaints, 2012–2019](https://data.cityofnewyork.us/d/76ig-c548) | 61,740 |
| [NYC 311 traffic-signal complaints, 2020–October 2026](https://data.cityofnewyork.us/d/erm2-nwe9) | 50,322 |
| [NYPD motor vehicle crashes](https://data.cityofnewyork.us/d/h9gi-nx95) | 357,151 |

Street names are standardized before records are grouped into cases. Ambiguous and unmatched records stay searchable. Source IDs, dates, and reported injury counts are retained so readers can check the underlying records. [Matching rules and coverage](docs/methods.md#coverage)

The workbench uses **Python 3.12, SQLite, HTML, and CSS**. One SQLite database holds locations, source events, changes to 311 records, and snapshot metadata. A separate local database stores analyst notes and review history. The original forecasting dashboard uses **scikit-learn, Streamlit, and PyDeck**.

## 4. Implementation

- **SQL.** Indexed SQLite queries retrieve case timelines and source records. `GROUP BY` produces monthly event counts, and analyst notes are stored as dated review entries.
- **Data processing.** The refresh downloads official records, checks counts against the source, and validates IDs, dates, and coverage before replacing the local snapshot. If validation fails, the last valid snapshot remains available. [Refresh process](docs/methods.md#refresh)
- **Machine learning.** The original study used regularized **Poisson regression** to estimate next-week crash counts. It compared a model using the previous week’s crash count with a model that also used the previous week’s 311 complaint count. Training used August 2025 and evaluation used September 2025. [Model details](docs/original-study.md#main-forecasting-method)
- **Weekly ranking.** The follow-up aggregates prior events by intersection and week. It compares the previous week’s crash count, an eight-week average, and that same average with a small boost when 311 complaints increased. Each test week uses only earlier events to compute its scores. [Ranking methodology](docs/methods.md#shortlist-study)

Start the workbench from the repository folder with Python 3.12.

```sh
python3.12 -m workbench.serve
```

The workbench runs at `http://127.0.0.1:8765`. Search for **Spring Street Sullivan Street** to try a case review.

## 5. Results and Evaluation

**Original forecast.** Adding 311 complaints lowered mean absolute error from **0.845 to 0.842 crashes per grid cell per week**. The share of mapped citywide crashes covered by the model’s top 50 cells each week fell from **5.51% to 5.25%**. [Original results](docs/original-study.md#main-results)

**Intersection ranking.** All three rules selected 50 locations per week from the same set of 3,272 eligible intersections over 199 historical weeks. The comparison counts recorded crashes that occurred within the selected locations during each test week.

| Rule | Recorded crashes in the weekly shortlists | Share of in-scope crashes |
| --- | ---: | ---: |
| Eight-week average crash count | **1,541** | **3.05%** |
| Eight-week average plus a boost for rising 311 complaints | 1,159 | 2.29% |
| Previous week’s crash count | 899 | 1.78% |

Eight weeks of crash history gave the strongest starting list. The complaint boost captured **382 fewer crashes** than that baseline. Once a location is under review, the complaints can help an analyst decide what to verify in the field. [Weekly results](data/workbench/evaluation.json)

The original dashboard maps observed complaints and crashes. The new workbench shows the source-linked timeline for each intersection and compares the ranking results on its **Data & results** page.

## 6. Limitations

Using the same locations, test weeks, and review budget makes the ranking comparison easier to interpret. Keeping the original source IDs and a record of each data refresh also makes the results easier to audit.

The follow-up covers records tagged as Manhattan. Missing or ambiguous street information affects which events can be grouped, and both public sources can revise historical records. The study measures recorded crash counts and has no traffic-volume adjustment. Confirming a signal fault requires field verification. The workbench supports case review today, and running a live weekly shortlist would require prospective validation. [Data limitations and reproduction steps](docs/methods.md)
