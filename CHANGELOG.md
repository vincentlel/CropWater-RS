# Changelog

## [Unreleased]

Modified version of CropWater-RS 1.0.1 (Valero-Jorge, 2026). Modified 2026-12-08.

### Added
- Optional second NDVI pipeline through the `earthdaily-agriculture` package (EarthDaily Agriculture
  MRTS, Sentinel-2, raw per-acquisition median NDVI): `earthdaily_source.py`.
- NDVI source selector. Per-source results are kept side by side; downstream processing runs on the active source.
- `Compare CDSE vs EarthDaily…` window and `ndvi_compare.py`: per-parcel and pooled bias, MAE, RMSE,
  Pearson r, with CSV export.
- EarthDaily requests use MRTS `full` mode. The server-side smoothed daily series is available as
  the temporal method `EarthDaily smoothed (MRTS)`, which is the default for that source.
- Preferences remembered between sessions in `~/.cropwater_rs/settings.json` (no credentials):
  EarthDaily environment and `.env` path, last parcel file, ID/crop field choice, labelling mode.
  New *File → Reopen last parcel file*.
- Run metadata records the NDVI source, statistic, mask and package version.
- Tests for the EarthDaily mapping and the comparison metrics.

### Changed
- The CDSE pipeline is unchanged. The valid-threshold recalculation now applies to all stored sources.

## [1.0.1] - 2026-09-14

### Fixed
- Fixed Matplotlib colormap compatibility with recent Matplotlib versions.
- Improved Savitzky-Golay temporal reconstruction robustness and output validation.
- Improved meteorological CSV parsing for ISO (`YYYY-MM-DD`) and European (`DD/MM/YYYY`) date formats.
- Improved compatibility with comma- and semicolon-separated meteorological files.

## [1.0.0] — 2026-09-11

First stable public release.

### Included
- Manual and attribute-based crop labelling.
- Batch parcel workflows.
- CDSE Sentinel-2 L2A parcel NDVI retrieval.
- Linear, Whittaker, Savitzky-Golay and Kalman temporal processing.
- Direct Kc–NDVI library and custom model manager.
- ETc/CWR and simplified net IWR.
- Parcel-wise QUANT phenology.
- QUANT phase water summaries.
- Spatial parcel results.
- Previous/Next parcel navigation.
- CSV, metadata and GeoPackage exports.
- Persistent logging.
- Official CropWater-RS visual identity.
