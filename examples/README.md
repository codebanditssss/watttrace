# TonneTrace examples

**Synthetic examples, not measured plant data.** The small upload below is generated deterministically for learning and testing. It is not the UCI-backed one-click demo and must not be used as evidence of a real plant's performance.

## Files

| File | Purpose |
| --- | --- |
| [`../backend/data/tonnetrace_sample_upload.csv`](../backend/data/tonnetrace_sample_upload.csv) | Complete, readable seven-day hourly upload: 168 intervals from 2–8 November 2026. All electricity, reactive energy, diesel and production values are synthetic. |
| [`TonneTrace_Example_Report.md`](TonneTrace_Example_Report.md) | Consumption report with actual backend results for that synthetic CSV, Maharashtra tariff, and explicit estimation caveats. |
| `TonneTrace_Consumption_Report.pdf` | Separate downloadable-report example generated from the one-click demo, not this small CSV. Its source is the UCI electricity profile with synthetic diesel/production and an Indian tariff overlay. |

The PDF is generated separately during feature integration. See [`../docs/SAMPLE_DATA.md`](../docs/SAMPLE_DATA.md) for the upload guide.

## Try the small CSV

1. With the app/backend running, download [the sample](/api/samples/tonnetrace_sample), or use the repository CSV linked above.
2. On **Plant**, upload it as a CSV (do not select the one-click demo). Set state to **Maharashtra (MH)**. For the documented example, use plant name `Synthetic Example Works (not measured)`, location `Pune, Maharashtra (illustrative)`, product `Illustrative forged components`, and monthly value added of `30` lakh INR.
3. Run analysis, then open **Consumption report**. Monthly figures extrapolate the seven days; they are not a measured calendar-month bill.

API equivalent, run from the repository root:

```sh
curl --fail-with-body http://127.0.0.1:8010/api/upload \
  -F file=@backend/data/tonnetrace_sample_upload.csv \
  -F 'plant_name=Synthetic Example Works (not measured)' \
  -F 'location=Pune, Maharashtra (illustrative)' \
  -F 'product=Illustrative forged components' \
  -F state=MH -F value_added_lakh_per_month=30

# Substitute the upload_id returned above:
curl --fail-with-body -X POST \
  http://127.0.0.1:8010/api/analyze/UPLOAD_ID \
  -H 'Content-Type: application/json' -d '{"state":"MH"}'
```

## Exact upload schema

```csv
timestamp,kwh,kvarh,power_factor,diesel_litres,tonnes_produced,shift,load_type
```

Each row records **interval totals**, not cumulative meter readings. Timestamps are local interval-start times (`YYYY-MM-DD HH:MM`); `kwh` is purchased grid electricity, `kvarh` is lagging reactive energy, `power_factor` is a fraction from 0 to 1, diesel is litres, and production is metric tonnes. Shifts are A (06–14), B (14–22), C (22–06); load labels are `Light`, `Medium`, `Maximum`. At least seven complete days on a 15-minute or hourly grid are required.

The sample has weekday production 06–22 and reduced weekend production 06–14, including load during 10–16. This is a solar-*window* scheduling example, not measured solar generation. Two idle equipment windows are inserted on 4 November 02–04 and 7 November 20–22. DG support occurs on 3 November 11–13 and 6 November 18–20; recorded grid kWh excludes the assumed DG contribution. The model may flag additional windows; inserted events are not guaranteed detection ground truth.

For every row, `power_factor = kwh / sqrt(kwh² + kvarh²)`, within rounding (maximum error below 0.000001). No random seed, external data, or hidden measured readings are used.
