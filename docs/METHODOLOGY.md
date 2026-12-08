# Methodology

## NDVI
`NDVI = (B08 - B04) / (B08 + B04)`

Sentinel-2 L2A parcel statistics are obtained through the CDSE Statistical API. The principal parcel statistic is NDVI P50.

The default SCL mask excludes classes 0, 1, 3, 8, 9, 10 and 11.

### Optional second pipeline: EarthDaily Agriculture (MRTS)

When the optional `earthdaily-agriculture` package and credentials are available, parcel NDVI can
also be retrieved from the EarthDaily Agriculture Medium Resolution Time Series service, using these settings:
Sentinel-2 only, `aggregation=median`, `mode=full`, Whittaker smoothing with denoiser, no end-of-curve
extrapolation, and the EarthDaily `Auto` cloud mask. Two series are returned:

- **Raw observations**, one per acquisition, with the parcel median NDVI and clear-coverage %. These are
  used for QA, plotting and the CDSE comparison. The CDSE aggregation interval does not apply.
- **The EarthDaily smoothed daily series** (server-side Whittaker + denoiser). Selecting the
  temporal method **EarthDaily smoothed (MRTS)** (the default when the EarthDaily source is active)
  uses it directly as the daily reconstruction for Kc, ETc/CWR, IWR and QUANT. Days between samples are
  interpolated linearly and edges are held constant. CropWater-RS's own methods (Linear, Whittaker,
  Savitzky-Golay, Kalman) remain available on the raw observations.

Acceptance of raw observations uses the same rule for both sources: valid/clear % ≥ the user threshold.
EarthDaily's per-acquisition `noised` flag is exported for information but does not reject
observations. In practice it flags many clear-sky acquisitions, and its effect is already in the
smoothed series.

The two pipelines differ in ways that affect results:

| | CDSE | EarthDaily MRTS |
|---|---|---|
| Parcel statistic | pixel P50 (P25/P75 also reported) | parcel median only |
| Cloud/quality mask | SCL classes 0,1,3,8,9,10,11 | EarthDaily Auto (Native / ML) |
| `valid_fraction_pct` | valid-pixel ratio from `dataMask` | clear-coverage % reported by the API |
| Temporal step | P1D / P5D / P10D intervals | per acquisition |
| Reconstruction | local (Linear / Whittaker / SG / Kalman) | EarthDaily smoothed (default) or local |

Each source keeps its own results. Temporal processing, Kc, water and QUANT always run on the
*active* source and are reset when the source changes. `Compare CDSE vs EarthDaily…` pairs
observations by acquisition day (with an optional tolerance). It reports, per parcel and pooled,
the number of pairs, the bias (EarthDaily − CDSE), the MAE, the RMSE and Pearson r, and exports
them as CSV.

## Temporal reconstruction
Raw observations, Linear interpolation, Whittaker smoothing, Savitzky-Golay smoothing and Kalman reconstruction are supported.

## Crop coefficient
Direct relationships use `Kc = a × NDVI + b`. Kcb-only relationships are excluded from the direct Kc catalogue.

## Water requirements
`ETc = Kc × ETo`

`CWR = ETc`

`IWRnet,d = max(ETc,d - Pe,d, 0)`

The net IWR implementation is intentionally simplified and is not a full soil-water balance.

## Spatial outputs
Spatial maps represent parcel-level summaries.
