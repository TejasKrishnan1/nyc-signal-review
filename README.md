# NYC Signal Review

Look up a Manhattan intersection, read its 311 signal complaints and NYPD collision records, and save a case summary for a field visit or follow-up.

This is Tejas Krishnan’s personal continuation of **NYC in Motion**, which placed third at the Rutgers Data Science Club Datathon 2026. Satvik Singaraju and Samuel Haque helped build the original project. The [team repository](https://github.com/satviks05/datathon-2026), [original study](docs/original-study.md), and Git history record the team’s work.

## Start here

Run this from the repository root with Python 3.12.

```sh
python3.12 -m workbench.serve
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) and search for **Spring Street Sullivan Street**. Open a timeline entry to see the source fields and record link. Use **Review notes** to save a decision or follow-up, then **Download case summary** for recent source records and the latest notes. The timeline also includes **Download full evidence** for a complete record.

Search accepts street names, case IDs, and NYC source IDs. An exact source ID can open an unresolved record from the default view. The location filter also lists ambiguous, unmatched, and saved cases. Notes and analyst statuses are stored in `data/workbench/local/analyst.sqlite`. Stop the workbench before copying that file for backup.

The workbench runs locally without JavaScript, API keys, or third-party Python packages on macOS and Linux. The 28 MiB starter archive expands into a SQLite database of about 450 MiB on first launch. Allow about 1 GiB of free disk space for a refresh. On Windows, use `py -3.12` in place of `python3.12` and install `tzdata` if the system lacks the New York time zone.

## What changed

| Change | What it adds |
| --- | --- |
| Street-level cases | The original study forecasts counts in 500 m grid cells. A case lets an analyst read the actual records associated with a reported street pair and flag an address that still needs checking. |
| Review notes and downloads | An analyst can record the reason for a field check, share the evidence, and see earlier review decisions. Notes stay local and public 311 status stays on the source ticket. |
| Longer data coverage | The bundled Manhattan snapshot has 469,213 records from July 2012 through October 2026. A refresh checks the new data before swapping it in. |
| A second benchmark | The follow-up tests a location-ranking rule on the same 199 weeks and 50-location weekly budget as both baselines. |

The simplified workbench uses ordinary page links and forms, so case links can be bookmarked and the browser Back button works across case views. The bundled records and study results are the same as in the previous version. The smaller download rebuilds its search indexes on first launch.

## Results

In the original study, adding complaint counts to a Poisson model reduced average error from 0.845 to 0.842 collisions per cell-week. The top 50 cells’ share of mapped citywide collisions fell from 5.51% to 5.25%.

In the follow-up, eight-week collision history captured **1,541** recorded collisions in the weekly shortlists. Adding recent complaint changes captured **1,159**. Using the previous week alone captured **899**. The workbench queue shows recently reported evidence. Field confirmation is needed to establish a signal problem.

[Data sources, matching rules, refresh instructions, and study methods](docs/methods.md) · [Original Streamlit dashboard and model reproduction](docs/original-study.md)
