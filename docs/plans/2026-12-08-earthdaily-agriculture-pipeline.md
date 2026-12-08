# Plan: switch the NDVI data pipeline from CDSE to `earthdaily-agriculture`

Date: 2026-12-08
Status: implemented as a **dual pipeline** (branch `feat/earthdaily-agriculture-source`).

> **Revision, same day.** CDSE is kept unchanged and EarthDaily is added as an optional second
> source with a comparison view, instead of replacing CDSE. Decisions: install from a wheel,
> Sentinel-2 only, and the interval setting is disabled for EarthDaily (it stays for CDSE). Step 5
> (remove CDSE) and the sentinelhub removal in step 6 are therefore dropped. See MEMORY.md.

## Goal

Swap the Sentinel-2 NDVI source in `cropwater_rs.py` from the Copernicus Data Space
Ecosystem (sentinelhub-py, Statistical API) to the `earthdaily.agriculture` package.
Everything after NDVI retrieval stays as it is: temporal reconstruction, Kc, ETc/CWR,
IWR, QUANT, plots and exports.

## What depends on CDSE today

All of it is in `cropwater_rs.py`:

| Area | Location | Notes |
|---|---|---|
| Imports | ~L35 `from sentinelhub import ...` | `SHConfig`, `SentinelHubStatistical`, `DataCollection`, `Geometry`, `CRS` |
| Constants | ~L189–240 | `CDSE_BASE_URL`, `CDSE_TOKEN_URL`, `NDVI_EVALSCRIPT` (SCL mask 0,1,3,8,9,10,11) |
| UI card "2. Copernicus Data Space" | ~L1421–1460 | Client ID / Secret fields, env `CDSE_CLIENT_ID` / `CDSE_CLIENT_SECRET` |
| Config | `_make_config`, `configure_cdse` ~L4620 | builds `SHConfig` |
| Worker | `_run_all_ndvi_worker` ~L4695 | one Statistical API request per parcel, 3 retries |
| Parser | `_stats_response_to_df` ~L4879 | turns the response into the per-parcel DataFrame |
| Labels / metadata | `_update_info` ~L5493, `_build_run_metadata` ~L5611, `_ndvi_error`, comments ~L4308, ~L5052 | mention "CDSE", "P50", "SCL" |
| Deps / docs | `requirements.txt`, `pyproject.toml`, `environment.yml`, `README.md`, `docs/INSTALLATION.md`, `docs/METHODOLOGY.md`, `USER_GUIDE.md` | |

### The contract to keep

The rest of the app reads `self.ndvi_results[parcel_id]`, a DataFrame with these columns:

`date_start, date_end, ndvi_mean, ndvi_stdev, ndvi_min, ndvi_max, ndvi_p25, ndvi_p50,
ndvi_p75, sample_count, no_data_count, valid_fraction_pct, parcel_id, crop, accepted`

The downstream code mainly uses `date_start`, `ndvi_p50`, `valid_fraction_pct` and
`accepted` (see `_process_one_temporal_series` ~L5040 and `_plot_ndvi`). If the new
source fills these columns, nothing downstream has to change.

## Which extractor to use

Use **`MRTSExtractor`** (`earthdaily.agriculture.extractors.VTS_functions`) with:

```python
mrts.setup_mrts_parameters(
    start_date=start, end_date=end,
    sensors=["Sentinel_2"],          # keep the Sentinel-2-only science; open question 2
    vegetation_index="NDVI",
    aggregation="median",            # closest to the current P50
    smoothing_method="None",
    apply_denoiser=False,
    apply_end_of_curve=False,
    mode="raw",                      # CropWater-RS does its own reconstruction
    clear_cover_min=0,               # filter locally with the existing "valid %" slider
    mask="Auto",
    compute_temporal_consistency=False,
    extract_raw_datasets=True,
)
```

Why MRTS and not the others:

- `VegationTsExtractor` returns an already smoothed and extrapolated daily series. That
  would make CropWater-RS's own Linear, Whittaker, SG and Kalman reconstruction meaningless.
- `CoverageExtractor` returns image availability and coverage, not parcel NDVI values.
- MRTS in `raw` mode returns one row per acquisition: `date, raw_value, noised,
  temporalConsistencyCheck, mask, coveragePercent, image_id`. That matches the current
  "one statistic per acquisition" model.

Input per parcel: a dict with `id`, `geometry` (WKT in EPSG:4326), `start_date` and
`end_date`. `crop` is optional for MRTS.

### Column mapping (MRTS raw → CropWater-RS)

| CropWater-RS | From MRTS | Comment |
|---|---|---|
| `date_start`, `date_end` | `date` | both set to the acquisition date, as naive datetimes |
| `ndvi_p50` | `raw_value` | median aggregation; it is still labelled "P50" in the UI, see Risks |
| `ndvi_mean` | `raw_value` | only if aggregation is `average`; otherwise NaN |
| `ndvi_p25`, `ndvi_p75`, `ndvi_stdev`, `ndvi_min`, `ndvi_max` | not available | NaN |
| `valid_fraction_pct` | `coveragePercent` | clear-pixel % under the EarthDaily mask |
| `sample_count`, `no_data_count` | not available | NaN |
| `accepted` | `valid_fraction_pct >= valid_min` and `not noised` | same rule as now, plus the denoiser flag |
| new: `image_id`, `mask_type`, `sensor` | `image_id`, `mask` | keep for traceability |

The `interval_var` setting ("P5D", "P10D"…) no longer drives the request. MRTS returns
every acquisition. Either hide it or apply it locally as a per-interval median
(open question 4).

## Implementation steps

1. **Add a data-source module** `cropwater_rs_sources/earthdaily_source.py`. It holds the
   pure functions so they can be tested without Tk:
   - `parcel_to_entity(row, crs, start, end) -> dict` (reproject to 4326, then WKT)
   - `mrts_to_ndvi_df(df_mrts, valid_min) -> pd.DataFrame` (the mapping above)
   - `EarthDailyNdviClient` wraps `WorkflowManager` and `MRTSExtractor`, and exposes
     `fetch(entity) -> pd.DataFrame`. It calls `process_single_entity_mrts(entity)`, which
     already retries with backoff, so the 3-attempt loop in the app goes away.
2. **Tests first** (`tests/test_earthdaily_source.py`): feed recorded MRTS JSON fixtures
   through `format_mrts_json` and `mrts_to_ndvi_df`, and assert the contract columns,
   dtypes, tz-naive dates and the `accepted` logic. Add a case with an empty or `None`
   `rawData`. Store the fixtures under `tests/fixtures/`, with no real customer geometries.
3. **Credentials UI**: replace the "Copernicus Data Space" card with an "EarthDaily
   Agriculture" card. Use the `.env` pattern the package already supports: `ENVIRONMENT`,
   `<ENV>_API_USERNAME/PASSWORD/CLIENT_ID/CLIENT_SECRET`, or `<ENV>_EDS_API_TOKEN`. Offer an
   environment selector (prod/preprod) and a "Test connection" button that calls
   `WorkflowManager(...).authenticate()`. Keep the rule that no secret is ever written to
   disk by the app.
4. **Worker**: rewrite `_run_all_ndvi_worker` to use `EarthDailyNdviClient`. Keep the
   per-parcel progress callbacks and per-parcel error isolation. Later, consider
   `process_mrts_bulk_parallel` for large layers; it needs progress hooks before it can
   replace the per-parcel loop.
5. **Remove CDSE**: delete `NDVI_EVALSCRIPT`, the CDSE constants, `_make_config`,
   `configure_cdse`, `_stats_response_to_df` and the sentinelhub imports. Rename
   `self.config_cdse`. Update the strings in `_update_info`, `_build_run_metadata`
   (`data_source`, `mask`, `aggregation`, package version) and the error dialogs.
6. **Dependencies**: remove `sentinelhub` from `requirements.txt`, `pyproject.toml` and
   `environment.yml`, and add `earthdaily-agriculture` (open question 1: where it gets
   installed from). Check that `build_windows.bat` / PyInstaller still bundles it, since
   the package has many submodules and a `.env` lookup.
7. **Docs**: update README (capabilities, credentials section), `docs/INSTALLATION.md`,
   `docs/METHODOLOGY.md` (mask and aggregation differences), `USER_GUIDE.md`, `CHANGELOG.md`
   (this is a breaking change, so v2.0.0), and `software_metadata.json`.
8. **Verify**: run `pytest`, then run the app end to end on `sample_data/parcels_example.gpkg`
   with `sample_data/meteorology_example.csv`. Compare NDVI curves and seasonal CWR totals
   against one CDSE run saved before the switch, to document the method change.

## Risks and method changes to document

- **Cloud mask**: the app moves from the SCL classes it excludes (0,1,3,8,9,10,11) to
  EarthDaily's `Auto` mask (Native, ACM or ML). The results will differ, and METHODOLOGY.md
  has to say so.
- **Statistic**: from a true pixel P50 to the API's `median` aggregation, with P25/P75 lost.
  Check whether any plot or export shows the P25–P75 band, and hide it when it is NaN.
- **`valid_fraction_pct` semantics**: it becomes the clear coverage % reported by the API,
  where it used to be the pixel count from `dataMask`/SCL. The default threshold may need
  re-tuning.
- **Licensing and openness**: CropWater-RS is GPL-3.0, public and has a Zenodo DOI. Today it
  runs on free CDSE accounts. EarthDaily needs commercial credentials. See open question 2.

## Open questions (need your decision)

1. **Package distribution**: should we install `earthdaily-agriculture` from public PyPI,
   from a private index, or from a wheel? This decides what goes in `requirements.txt`.
2. **Replace or add**: should we remove CDSE entirely, or keep it as a second, selectable
   source (a `source` dropdown) so public users without EarthDaily access can still run the
   tool? I recommend keeping both if this repo stays public upstream (avalero92), and a full
   replacement if this is an internal EarthDaily fork.
3. **Sensors**: should we stay Sentinel-2 only, which keeps the published method, or let
   MRTS add Landsat 8/9 for a denser series?
4. **Interval setting**: should we hide the aggregation interval, or apply it locally as a
   per-interval median?
