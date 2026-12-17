# Sample and template guide

**The TonneTrace small sample is entirely synthetic, not measured plant data.**

- [Download the existing upload template](/api/template.csv).
- [Download the seven-day TonneTrace sample](/api/samples/tonnetrace_sample).
- Repository sample: [`backend/data/tonnetrace_sample_upload.csv`](../backend/data/tonnetrace_sample_upload.csv).
- [Example files and API commands](../examples/README.md).
- [Report computed from the sample](../examples/TonneTrace_Example_Report.md).

## Upload

On **Plant**, choose the sample CSV and **Maharashtra (MH)**, then run analysis. To reproduce the example report, enter monthly value added of **30 lakh INR**. The app does not infer a real plant identity from this file. The one-click demo is a separate dataset.

Use the exact template header:

```csv
timestamp,kwh,kvarh,power_factor,diesel_litres,tonnes_produced,shift,load_type
```

| Column | Meaning |
| --- | --- |
| `timestamp` | Local interval start, e.g. `2026-11-02 00:00`; regular 15-minute or hourly spacing. |
| `kwh` | Grid electricity consumed in that interval, not a cumulative register or kW. |
| `kvarh` | Lagging reactive energy in that interval. |
| `power_factor` | Fraction 0–1, consistent with `kwh / sqrt(kwh² + kvarh²)`. |
| `diesel_litres` | Diesel burned in the interval; zero when DG is off. |
| `tonnes_produced` | Metric tonnes produced in the interval; zero when idle. |
| `shift` | Sample uses A (06–14), B (14–22), C (22–06). |
| `load_type` | `Light`, `Medium`, or `Maximum`, representing the scheduled load. |

Keep values numeric, nonnegative, and complete; include nonzero energy and production. The sample has 168 hourly rows covering all of 2–8 November 2026, no missing/duplicate intervals, two inserted idle waste windows, daytime work, four DG intervals, and mathematically reconciled PF/reactive energy. It uploads without warnings.

## Read results honestly

Monthly values extrapolate using **30.4375 days/month**. The seven-day sample is sufficient to exercise the workflow, not to establish a reliable seasonal baseline. Analysis completed live, but its holdout R² was only **0.1298**; anomaly findings are review prompts, not confirmed waste.

The reported kWh/tonne includes grid kWh **plus assumed DG electricity at 3.5 kWh/litre**. Scope 1 covers diesel and Scope 2 covers purchased grid electricity; other fuels, process/precursor emissions and Scope 3 are outside this sample. Bill estimates use the selected tariff model and omit some real invoice charges. Do not treat synthetic results as an audit, verified carbon footprint, or savings guarantee.
