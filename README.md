# NYC Signal Review

NYC Signal Review is a local workbench for reviewing traffic-signal complaints and crash records at reported Manhattan intersections. It brings both sources into one case file so a transportation analyst can check the underlying records, plan a field visit, and hand off follow-up.

## How a case review works

1. **Find a location.** Search by street name, case ID, or the ID from a 311 or NYPD record.
2. **Inspect the evidence.** The timeline shows complaint descriptions, public 311 ticket status, and reported crash injuries and fatalities. Each event links to its source.
3. **Record the review.** Save analyst notes and download a short case brief or the complete evidence file. Analyst notes stay on the local computer in a separate SQLite database.

For example, the Spring Street and Sullivan Street case shows two 311 controller complaints on October 31, 2026 and a separate crash earlier that month with one reported injury. The timeline lets an analyst see what was reported and decide what to check in the field. A suspected signal fault still requires field confirmation.

## Data and location matching

The bundled snapshot contains **469,213 Manhattan records** from July 2012 through October 2026.

| Source | Records |
| --- | ---: |
| [NYC 311 traffic-signal complaints, 2012–2019](https://data.cityofnewyork.us/d/76ig-c548) | 61,740 |
| [NYC 311 traffic-signal complaints, 2020–October 2026](https://data.cityofnewyork.us/d/erm2-nwe9) | 50,322 |
| [NYPD motor vehicle crashes](https://data.cityofnewyork.us/d/h9gi-nx95) | 357,151 |

Cases group records using the street names published by each source. Records with incomplete or conflicting location information are flagged as ambiguous or unmatched and stay searchable. The extract covers records tagged Manhattan in the source data. [Matching rules and data limitations](docs/methods.md#coverage)

## Evaluation

The ranking study asked whether a recent rise in 311 complaints would improve a weekly list of locations to review. Each rule selected **50 locations per week** from the same **3,272 eligible locations** over **199 historical weeks**. Scores used events from before each test week.

| Ranking rule | Recorded crashes in the selected locations |
| --- | ---: |
| Average crash count over the previous eight weeks | **1,541** |
| Eight-week average plus a boost for recent increases in 311 complaints | 1,159 |
| Previous week’s crash count | 899 |

Eight weeks of crash history produced the strongest shortlist. Adding complaint changes captured **382 fewer crashes** than that baseline. Complaint records still provide useful context once a location is under review. [Evaluation methods and limitations](docs/methods.md#shortlist-study) · [Weekly results](data/workbench/evaluation.json)

The original **NYC in Motion** benchmark used Poisson regression to forecast weekly crash counts in 500 m grid cells. Adding complaint counts slightly lowered average forecast error, while the top 50 cells covered a smaller share of mapped citywide crashes. [Original forecasting study](docs/original-study.md)

## Run locally

From the repository folder, run this with Python 3.12.

```sh
python3.12 -m workbench.serve
```

The workbench runs at `http://127.0.0.1:8765`. The first launch unpacks the bundled snapshot. On Windows, use `py -3.12 -m workbench.serve` and install `tzdata` if Python cannot find the New York time zone.

### Refresh and verify

```sh
python3.12 -m workbench.refresh
python3.12 -m unittest discover -s tests/workbench -v
```

The refresh requires internet access and `curl`. It checks source counts and records before replacing the snapshot. If the checks fail, the previous snapshot remains available. The **Data & results** page shows coverage, source dates, and a downloadable record of where the data came from. [Refresh and study reproduction instructions](docs/methods.md)
