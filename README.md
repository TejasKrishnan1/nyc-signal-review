# NYC Signal Review

A local workbench for reviewing NYC 311 traffic-signal complaints and NYPD crash records at reported Manhattan intersections. The bundled dataset contains **469,213 records** from July 2012 through October 2026.

## Case review

- Search by street name, case ID, or source record ID. Ambiguous and unmatched locations are flagged for review.
- Open a timeline entry to see the original complaint or crash record.
- Save analyst notes and download a short case summary for a field visit or handoff. Public 311 ticket status appears in the evidence timeline.
- Refresh the official data using a validation process that keeps the previous snapshot if the new data fails its checks.

The workbench helps analysts decide what to verify during a field visit. Confirming a signal fault requires independent verification.

## Evaluation

Three rules were compared over **199 historical weeks**. Each selected **50 locations per week** from the same set of Manhattan locations.

| Ranking rule | Recorded crashes in the selected locations |
| --- | ---: |
| Average crash count over the previous eight weeks | **1,541** |
| Eight-week average plus weekly increases in 311 complaints | 1,159 |
| Previous week’s crash count | 899 |

Eight weeks of crash history produced the strongest shortlist in this test. Complaint records provide context for reviewing a location and planning a field visit. [Evaluation and limitations](docs/methods.md#shortlist-study) · [Original NYC in Motion forecasting benchmark](docs/original-study.md)

## Run locally

From the repository folder, run this with Python 3.12.

```sh
python3.12 -m workbench.serve
```

The workbench runs at `127.0.0.1:8765`. The first launch unpacks the bundled data. On Windows, use `py -3.12 -m workbench.serve` and install `tzdata` if Python cannot find the New York time zone. [Data refresh instructions](docs/methods.md#refresh)
