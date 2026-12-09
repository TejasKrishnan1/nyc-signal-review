# NYC Signal Review

NYC Signal Review brings NYC 311 traffic-signal complaints and NYPD crash records together for intersection reviews in Manhattan. I built it as a personal extension of **NYC in Motion**, which placed third at the Rutgers Data Science Club Datathon 2026. I worked on the forecasting backend for the original project, which I built with Satvik Singaraju and Samuel Haque. [Original team project](https://github.com/satviks05/datathon-2026)

## What I built

- **Intersection case files** with source-linked timelines for 311 complaints and crashes. Records with unclear locations are flagged for review.
- **A field review workflow** that lets analysts save notes and download a brief for a site visit or handoff. Local notes are stored separately from public 311 ticket status.
- **A repeatable data refresh** that checks the city’s records before replacing the saved snapshot. The bundled dataset contains **469,213 records** from July 2012 through October 2026. [Data sources and refresh checks](docs/methods.md)

At Spring Street and Sullivan Street, the workbench shows two 311 controller complaints on the same day and a separate crash earlier that month with one recorded injury. An analyst can compare the source records and document what to verify during a field visit. A suspected signal fault still requires field confirmation.

## Results

The original project used Poisson regression to forecast weekly crash counts in 500 m grid cells. Adding 311 complaint counts lowered mean absolute error from **0.845 to 0.842 crashes per cell per week**. The share of mapped citywide crashes in the 50 highest-ranked cells each week fell from **5.51% to 5.25%**. [Original study](docs/original-study.md)

I then compared three ways to shortlist Manhattan intersections over **199 weeks**, with each rule selecting **50 locations per week** from the same set.

| Ranking rule | Recorded crashes in the weekly shortlists |
| --- | ---: |
| Average crash count over the previous eight weeks | **1,541** |
| Eight-week average plus recent increases in 311 complaints | 1,159 |
| Previous week’s crash count | 899 |

Eight weeks of crash history gave the best shortlist in this test. The 311 records help explain what was reported once a location comes up for review. [Evaluation methods and limitations](docs/methods.md#shortlist-study)

## Run locally

From the repository folder, run this with Python 3.12.

```sh
python3.12 -m workbench.serve
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) and search for **Spring Street Sullivan Street**. Open an event to see its source, then try **Review notes** or **Download case summary**.

The first launch unpacks the bundled data. The app needs no API key or extra Python packages on macOS or Linux. On Windows, use `py -3.12 -m workbench.serve` and install `tzdata` if Python cannot find the New York time zone. [Data refresh instructions](docs/methods.md#refresh)
