# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is

CropWater-RS is a Tkinter desktop app for parcel-level crop monitoring and irrigation-water
analysis:

`Sentinel-2 NDVI per parcel → temporal reconstruction → Kc (Kc–NDVI library) → ETc/CWR = Kc × ETo → optional net IWR = max(ETc − Pe, 0)`

There is also a separate QUANT phenology module (FAO-56-style phases from reconstructed
NDVI). It is a public, GPL-3.0 scientific tool with a Zenodo DOI. Its methodology is
documented in `docs/METHODOLOGY.md`, `docs/QUANT_METHOD.md` and `docs/KC_NDVI_LIBRARY.md`.

## Layout

- `cropwater_rs.py`: the whole app (~6.7k lines). The `CropWaterRSApp(tk.Tk)` class holds
  the UI, workers and science. The pure formulas (`calculate_linear_kc`, `calculate_etc`,
  `calculate_net_iwr`) sit at module level near the top.
- `config/kc_ndvi_library.json`, `kc_ndvi_library.json`: Kc–NDVI relationships.
- `software_metadata.json`, `config/software_metadata.template.json`: written into exports.
- `sample_data/`: an example parcels GeoPackage and a meteorology CSV for manual end-to-end runs.
- `tests/test_core_formulas.py`: pytest; CI is in `.github/workflows/tests.yml`.
- `build_windows.bat`: PyInstaller build.
- `earthdaily_source.py`, `ndvi_compare.py`: pure, Tk-free modules for the EarthDaily pipeline
  and the source comparison (tested in `tests/test_ndvi_sources.py`).
- `docs/plans/`: implementation plans. Read the newest one before large changes.

## Commands

```bash
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
python cropwater_rs.py        # run the app
pytest                         # run tests
```

## Key internal contract

Everything downstream of retrieval reads `self.ndvi_results[parcel_id]`, a DataFrame with
`date_start, date_end, ndvi_mean, ndvi_stdev, ndvi_min, ndvi_max, ndvi_p25, ndvi_p50,
ndvi_p75, sample_count, no_data_count, valid_fraction_pct, parcel_id, crop, accepted`.
The reconstruction uses `date_start` (tz-naive, normalised to the day), `ndvi_p50` and
`accepted`. Any data source must produce this frame. Don't change downstream code to fit
a new source.

`parcel_id` is the key of every result dict. Duplicates are rejected on import.

## NDVI data sources (two pipelines)

- **CDSE** (default): `sentinelhub` Statistical API, `NDVI_EVALSCRIPT`, SCL classes 0,1,3,8,9,10,11
  excluded, P1D/P5D/P10D intervals.
- **EarthDaily Agriculture** (optional): `earthdaily_source.py`, `MRTSExtractor` full mode,
  Sentinel-2 only, parcel median. Raw observations go to `ndvi_results_by_source["earthdaily"]`, and the
  server-smoothed daily series goes to `self.provider_smoothed` (temporal method "EarthDaily smoothed (MRTS)"). The package is installed from a
  wheel and imported lazily. Never import it at module top level, because CI doesn't have it.
- Results are kept per source in `self.ndvi_results_by_source`. `self.ndvi_results` is an alias to
  the active source. Changing source resets temporal, Kc, water and QUANT results.
- `ndvi_compare.py` pairs observations by day and computes bias (EarthDaily − CDSE), MAE, RMSE and r.
- EarthDaily credentials come from a `.env` file or environment variables (`ENVIRONMENT`,
  `<ENV>_API_USERNAME/PASSWORD/CLIENT_ID/CLIENT_SECRET` or `<ENV>_EDS_API_TOKEN`).

## Rules

- Never commit credentials (`.env`, client secrets) or the `earthdaily-agriculture` wheel, and never
  bundle that package in a distributed build. It is proprietary and the app is GPL-3.0-only.
- Keep the original author's copyright, licence and citation. Record modifications with dates in CHANGELOG.
- Network calls run in worker threads. UI updates from workers must go through
  `self.after(0, ...)`.
- Keep pure logic (parsing, mapping, formulas) out of the Tk class so it can be unit-tested.
- Any change that alters scientific output (mask, statistic, sensors, aggregation) must be
  reflected in `docs/METHODOLOGY.md`, `_build_run_metadata` and `CHANGELOG.md`.
- Use the `earthdaily-agriculture` skill / edagro MCP for package questions; don't guess
  extractor parameters.
- Record decisions and lessons in `MEMORY.md`.
