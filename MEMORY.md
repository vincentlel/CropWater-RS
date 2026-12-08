# MEMORY.md

Project memory: decisions, context and lessons that the code and git history don't show.
Newest first. Keep entries short and dated.

## Decisions

- **2026-12-08: dual pipeline, not replacement.** Keep CDSE unchanged. Add EarthDaily Agriculture
  as an optional second NDVI source so the two can be compared (`ndvi_compare.py`,
  "Compare CDSE vs EarthDaily…"). This supersedes an earlier same-day decision to replace CDSE.
- **2026-12-08: EarthDaily uses the smoothed series (user's choice, replacing raw-only).** `MRTSExtractor`
  `mode="full"`, `sensors=["Sentinel_2"]`, `aggregation="median"`, Whittaker + denoiser,
  `apply_end_of_curve=False` (no forecast NDVI in water calculations), `clear_cover_min=0`.
  The smoothed daily series is the temporal method "EarthDaily smoothed (MRTS)" (default for that
  source). Raw observations are kept for QA and comparison. The interval setting is CDSE-only.
- **2026-12-08: acceptance = clear % only, for both sources.** The MRTS denoiser flagged 85/105
  acquisitions on a 33 ha test field, including 24 of 36 clear-sky ones. Excluding `noised` would
  discard good data and bias the CDSE comparison.
- **2026-12-08: remembered preferences** in `~/.cropwater_rs/settings.json`: EarthDaily env and
  `.env` path, last parcel file, ID/crop field and labelling mode. Never credentials.
- **2026-12-08: distribution.** `earthdaily-agriculture` is installed from a wheel and is never
  committed or bundled (`*.whl` is gitignored; `build_windows.bat` excludes it). The import is
  lazy, so CI and public users run CDSE-only without it.
- **2026-12-08: EarthDaily logo** shown in the EarthDaily part of card 2 and in the comparison
  window, as data-source attribution only, not in the app header (`assets/earthdaily_logo_26.png`,
  `assets/earthdaily_logo_40.png`). It is a trademark and not covered by the GPL.

## Licensing context (not legal advice)

- CropWater-RS is GPL-3.0-only (author: A. Valero-Jorge, CITA Aragón; DOI 10.5281/zenodo.22746413).
  This repo is a fork: origin = vincentlel, upstream = avalero92.
- `earthdaily-agriculture` declares no licence, so treat it as proprietary. Don't distribute it
  combined with this GPL app (e.g. in a PyInstaller exe). Internal use is fine.
- Modified versions must carry dated modification notices (GPL §5a); see the CHANGELOG
  "Unreleased" entry. Keep the original copyright, licence and citation.

## Known method differences (CDSE vs EarthDaily)

- Cloud mask: SCL classes (0,1,3,8,9,10,11 excluded) vs EarthDaily `Auto` (Native/ML).
- Statistic: pixel P50 (with P25/P75) vs API parcel median, with no percentiles.
- `valid_fraction_pct`: valid-pixel ratio vs the API's `coveragePercent`.
- Temporal step: P1D/P5D/P10D intervals vs per acquisition.

## Lessons

- Source timestamps can be tz-aware (UTC). The daily grid is tz-naive, so normalise before matching
  or the reconstruction comes out empty.
- `earthdaily.agriculture` prints emoji during authentication. On a Windows cp1252 console this
  raises UnicodeEncodeError, so `earthdaily_source` sets stdout/stderr to `errors="backslashreplace"`.
- `sample_data/parcels_example.gpkg` is synthetic, at 0°N 0°E in the ocean, so EarthDaily returns no data for it.
  Use a real field to test live, e.g. a ~4 ha Ebro-valley polygon around -0.747, 41.737, which
  returned 90 S2 acquisitions for Apr–Sep 2025.
- Never test a DataFrame dict with `any(d.values())`. Use `not d.empty`.
