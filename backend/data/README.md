# Demo data and attribution

## Real meter readings

`raw/Steel_industry_data.csv` comes from the **Steel Industry Energy Consumption**
dataset, UCI Machine Learning Repository, dataset 851. The plant is DAEWOO Steel
Co. Ltd in Gwangyang, South Korea; this is not an Indian plant dataset.

> V E, S., Shin, C., & Cho, Y. (2021). *Steel Industry Energy Consumption*
> [Dataset]. UCI Machine Learning Repository.
> https://doi.org/10.24432/C52G8C

- Dataset: https://archive.ics.uci.edu/dataset/851/steel+industry+energy+consumption
- License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/)
- Creators: Sathishkumar V E, Changsun Shin, and Yongyun Cho.

## Transformations and generated samples

`app/demo_data.py` converts the meter readings to interval-start timestamps,
normalizes the load labels, derives power factor, and adds seeded synthetic diesel
and production series. The source dataset's CO2 column is not used.

- `sample_diesel_log.csv`: synthetic generator fuel log.
- `sample_production_sheet.csv`: synthetic production by day and shift.
- `carbontrace_template.csv`: the first 14 days of the transformed demo, supplied
  as an upload example; production and diesel are synthetic.

These are illustrative additions by CarbonTrace, not measurements supplied by the
dataset creators. Indian tariffs and grid factors are a separate modelling overlay;
their assumptions and sources are documented in the root README and `research/`.
Dataset attribution does not imply endorsement by its creators.

## Local-only files

SQLite databases, uploaded CSVs, trained model artifacts, and generated PDFs are
excluded from Git. The backend creates its runtime directories on startup.
Never publish a plant's private readings, production records, or credentials.
