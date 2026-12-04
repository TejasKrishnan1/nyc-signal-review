# NYC Signal Review

NYC Signal Review brings 311 traffic-signal complaints and NYPD crash records together so you can review a reported Manhattan intersection. The bundled data contains **469,213 records** from July 2012 through October 2026.

This is Tejas Krishnan’s follow-up to **NYC in Motion**, which placed third at the Rutgers Data Science Club Datathon 2026. Tejas built the original project with Satvik Singaraju and Samuel Haque. [Original team project](https://github.com/satviks05/datathon-2026)

## Why it matters

Before a field visit, a transportation analyst can compare complaint descriptions and crash records, see which locations are unclear, and leave notes for the next person. At Spring Street and Sullivan Street, for example, the workbench shows two signal controller complaints on the same day and a separate crash report earlier that month with one recorded injury. The analyst can save what needs checking and export a short case summary with links to the records. A signal fault still needs field confirmation.

## What we found

The original project used Poisson regression to predict weekly crash counts in 500 m grid cells. Adding 311 complaints slightly lowered the average prediction error, from 0.845 to 0.842 crashes per cell per week. The 50 highest-ranked cells each week covered 5.25% of mapped citywide crashes after adding complaints, down from 5.51%. [Original study](docs/original-study.md)

The follow-up compared three ways to shortlist the same Manhattan locations over 199 weeks, with 50 locations selected per week.

| Ranking rule | Recorded crashes within the shortlists |
| --- | ---: |
| Average crash count over the previous eight weeks | **1,541** |
| Eight-week average plus recent 311 complaint increases | 1,159 |
| Previous week’s crash count | 899 |

Eight weeks of crash history gave the best shortlist in this test. Complaint records help explain what was reported at a location once it comes up for review. [Data and evaluation methods](docs/methods.md)

## How to run it

From the repository folder, run this with Python 3.12.

```sh
python3.12 -m workbench.serve
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) and search for **Spring Street Sullivan Street**. Open an event to view the original record, use **Review notes** to save a follow-up, or select **Download case summary**. Notes stay on your computer.

The first launch unpacks the bundled data. There’s no API key or extra Python package needed on macOS or Linux. On Windows, use `py -3.12 -m workbench.serve` and install `tzdata` if Python cannot find the New York time zone. [Data refresh instructions](docs/methods.md#refresh)
