# Part of a modified version of CropWater-RS (c) Alexey Valero-Jorge, licensed GPL-3.0-only.
# Added 2026-12-08 (optional EarthDaily Agriculture NDVI pipeline). See LICENSE and CHANGELOG.md.

"""Sentinel-2 parcel NDVI retrieval through the ``earthdaily.agriculture`` package.

This module replaces the former Copernicus Data Space (sentinelhub Statistical API)
pipeline. It uses the EarthDaily Agriculture Medium Resolution Time Series (MRTS)
service in *full* mode, restricted to Sentinel-2. It returns both the raw per-acquisition
parcel NDVI (kept for QA, plotting and the CDSE comparison) and EarthDaily's server-side
smoothed daily series (Whittaker + denoiser). The smoothed series can be used directly as
the temporal reconstruction ("EarthDaily smoothed (MRTS)").

The ``earthdaily.agriculture`` package (distributed as a wheel) is imported lazily
inside :class:`EarthDailyNdviClient`. The pure helpers below can therefore be
imported and unit-tested without the package or any credentials.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

SOURCE_NAME = "EarthDaily Agriculture — MRTS (raw + smoothed), Sentinel-2"
SMOOTHED_METHOD = "EarthDaily smoothed (MRTS)"
ENVIRONMENTS = ("prod", "preprod")

# Fixed MRTS request parameters.
# - mode="full" returns raw observations *and* the smoothed daily series.
# - Whittaker + denoiser are EarthDaily's standard smoothing; noisy observations
#   are flagged (``noised``) and excluded from the local QA as well.
# - apply_end_of_curve=False: no extrapolation beyond the last observation, so
#   water calculations are not driven by forecast NDVI.
# - clear_cover_min=0 returns every acquisition; the raw observations are
#   filtered locally with the user's threshold so it can change without a new
#   request. The server-side smoothing uses EarthDaily's own quality filtering.
MRTS_PARAMS = {
    "vegetation_index": "NDVI",
    "sensors": ["Sentinel_2"],
    "aggregation": "median",
    "smoothing_method": "Whittaker",
    "apply_denoiser": True,
    "apply_end_of_curve": False,
    "clear_cover_min": 0,
    "mask": "Auto",
    "output_saturation": False,
    "extract_raw_datasets": True,
    "compute_temporal_consistency": False,
    "mode": "full",
    "use_cache": False,
}

# Internal per-parcel NDVI frame contract consumed by the rest of the app.
NDVI_COLUMNS = [
    "date_start",
    "date_end",
    "ndvi_mean",
    "ndvi_stdev",
    "ndvi_min",
    "ndvi_max",
    "ndvi_p25",
    "ndvi_p50",
    "ndvi_p75",
    "sample_count",
    "no_data_count",
    "valid_fraction_pct",
    "noised",
    "mask_type",
    "image_id",
]

# Message returned by MRTSExtractor when the API answered but had no data.
_NO_DATA_MESSAGES = ("no mrts data found",)


def parcel_geometry_to_wkt(geometry, crs) -> str:
    """Reproject one parcel geometry to EPSG:4326 and return it as WKT."""
    import geopandas as gpd

    geom_wgs84 = gpd.GeoSeries([geometry], crs=crs).to_crs(4326).iloc[0]
    return geom_wgs84.wkt


def _to_naive_day(values) -> pd.Series:
    """Parse dates to tz-naive calendar days (the daily grid downstream is naive)."""
    parsed = pd.to_datetime(pd.Series(values), utc=True, errors="coerce")
    return parsed.dt.tz_convert(None).dt.normalize()


def empty_ndvi_df() -> pd.DataFrame:
    """An empty frame with the NDVI contract columns and stable dtypes."""
    df = pd.DataFrame({col: pd.Series(dtype="float64") for col in NDVI_COLUMNS})
    for col in ("date_start", "date_end"):
        df[col] = pd.Series(dtype="datetime64[ns]")
    for col in ("mask_type", "image_id"):
        df[col] = pd.Series(dtype="object")
    df["noised"] = pd.Series(dtype="bool")
    return df


def mrts_to_ndvi_df(df_mrts: pd.DataFrame | None) -> pd.DataFrame:
    """Map an MRTS raw-mode DataFrame to the CropWater-RS NDVI contract.

    MRTS raw columns: ``date, raw_value, noised, temporalConsistencyCheck, mask,
    coveragePercent, image_id`` (plus optional ``entity_id`` / metadata).

    ``ndvi_p50`` carries the parcel median NDVI (MRTS ``aggregation="median"``).
    Statistics MRTS does not provide (mean, stdev, min, max, P25, P75, pixel
    counts) are left as NaN. ``valid_fraction_pct`` is the clear-coverage
    percentage reported for the parcel under the EarthDaily cloud mask.
    """
    if df_mrts is None or df_mrts.empty or "date" not in df_mrts.columns:
        return empty_ndvi_df()

    src = df_mrts
    # In full mode raw and smoothed rows are merged on date; keep acquisitions only.
    if "raw_value" in src.columns:
        raw = pd.to_numeric(src["raw_value"], errors="coerce")
        has_image = src["image_id"].notna() if "image_id" in src.columns else False
        src = src.loc[raw.notna() | has_image]
    if src.empty:
        return empty_ndvi_df()
    src = src.reset_index(drop=True)
    n = len(src)
    nan = np.full(n, np.nan)

    def col(name, default=np.nan):
        if name in src.columns:
            return src[name]
        return pd.Series([default] * n)

    dates = _to_naive_day(src["date"])
    ndvi = pd.to_numeric(col("raw_value"), errors="coerce").astype("float64")
    coverage = pd.to_numeric(col("coveragePercent"), errors="coerce").astype("float64")
    noised = col("noised", False).fillna(False).astype(bool)

    out = pd.DataFrame(
        {
            "date_start": dates,
            "date_end": dates,
            "ndvi_mean": nan,
            "ndvi_stdev": nan,
            "ndvi_min": nan,
            "ndvi_max": nan,
            "ndvi_p25": nan,
            "ndvi_p50": ndvi.to_numpy(),
            "ndvi_p75": nan,
            "sample_count": nan,
            "no_data_count": nan,
            "valid_fraction_pct": coverage.to_numpy(),
            "noised": noised.to_numpy(),
            "mask_type": col("mask", None).to_numpy(dtype=object),
            "image_id": col("image_id", None).to_numpy(dtype=object),
        }
    )
    out = out.loc[out["date_start"].notna()]
    return out.sort_values("date_start").reset_index(drop=True)[NDVI_COLUMNS]


def mrts_smoothed_series(df_mrts: pd.DataFrame | None) -> pd.DataFrame:
    """Extract EarthDaily's smoothed daily NDVI series: columns ``date``, ``ndvi_smoothed``."""
    empty = pd.DataFrame(
        {"date": pd.Series(dtype="datetime64[ns]"), "ndvi_smoothed": pd.Series(dtype="float64")}
    )
    if df_mrts is None or df_mrts.empty or "smoothed_value" not in df_mrts.columns:
        return empty
    out = pd.DataFrame(
        {
            "date": _to_naive_day(df_mrts["date"]).to_numpy(),
            "ndvi_smoothed": pd.to_numeric(df_mrts["smoothed_value"], errors="coerce").to_numpy(),
        }
    ).dropna()
    if out.empty:
        return empty
    return (
        out.groupby("date", as_index=False)["ndvi_smoothed"].mean()
        .sort_values("date")
        .reset_index(drop=True)
    )


def smoothed_on_daily_grid(smoothed: pd.DataFrame | None, daily_index: pd.DatetimeIndex) -> pd.Series:
    """Place the smoothed series on the app's daily grid.

    Days between smoothed samples are interpolated linearly. Days outside the
    smoothed range are filled with the nearest edge value, the same way the
    app's linear baseline handles edges.
    """
    if smoothed is None or smoothed.empty:
        raise ValueError(
            "No EarthDaily smoothed series for this parcel. Re-run NDVI with the "
            "EarthDaily source."
        )
    series = pd.Series(
        smoothed["ndvi_smoothed"].to_numpy(dtype=float),
        index=pd.DatetimeIndex(smoothed["date"]),
    )
    series = series[~series.index.duplicated()].sort_index()
    union = series.index.union(daily_index)
    filled = series.reindex(union).interpolate(method="time", limit_direction="both")
    out = filled.reindex(daily_index)
    if not np.isfinite(out.to_numpy(dtype=float)).any():
        raise ValueError("The EarthDaily smoothed series does not overlap the selected period.")
    return out


def accepted_mask(df: pd.DataFrame, valid_min: float) -> pd.Series:
    """Acquisition acceptance rule, identical for both sources: valid/clear % >= threshold.

    The EarthDaily ``noised`` flag is kept as information only. Its denoiser flags
    many clear-sky acquisitions, and its effect is already in the server-side
    smoothed series. Also using it here would make the CDSE comparison unfair.
    """
    if df is None or df.empty:
        return pd.Series(dtype="bool")
    ok = df["valid_fraction_pct"] >= float(valid_min)
    return ok.fillna(False).astype(bool)


def load_env_file(path: str | os.PathLike | None) -> None:
    """Load EarthDaily credentials from a .env file into the process environment."""
    if not path:
        return
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Credentials file not found: {p}")
    from dotenv import load_dotenv

    load_dotenv(p, override=True)


def _make_console_streams_tolerant() -> None:
    """earthdaily.agriculture prints emoji during authentication. On a Windows
    cp1252 console this raises UnicodeEncodeError, so replace unencodable
    characters instead of failing."""
    import sys

    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="backslashreplace")
            except Exception:
                pass


def package_version() -> str:
    try:
        from importlib.metadata import version

        return version("earthdaily-agriculture")
    except Exception:
        return "not installed"


class EarthDailyNdviClient:
    """Thin wrapper around ``WorkflowManager`` + ``MRTSExtractor``.

    Credentials are read by ``earthdaily.agriculture`` from the environment /
    ``.env`` file (``ENVIRONMENT``, ``<ENV>_API_USERNAME``, ``<ENV>_API_PASSWORD``,
    ``<ENV>_API_CLIENT_ID``, ``<ENV>_API_CLIENT_SECRET`` or ``<ENV>_EDS_API_TOKEN``).
    CropWater-RS never writes them to disk.
    """

    def __init__(self, env: str = "prod", work_dir: str | os.PathLike | None = None):
        if env not in ENVIRONMENTS:
            raise ValueError(f"Unknown EarthDaily environment {env!r}; use one of {ENVIRONMENTS}.")
        self.env = env
        self.work_dir = Path(work_dir) if work_dir else Path.home() / ".cropwater_rs" / "earthdaily"
        self.manager = None
        self.extractor = None

    def connect(self):
        """Authenticate and build the MRTS extractor. Raises on missing credentials."""
        try:
            from earthdaily.agriculture.services.workflow_manager import WorkflowManager
            from earthdaily.agriculture.extractors.VTS_functions import MRTSExtractor
        except ImportError as exc:
            raise RuntimeError(
                "The 'earthdaily-agriculture' package is not installed. Install the provided "
                "wheel: pip install earthdaily_agriculture-<version>-py3-none-any.whl"
            ) from exc

        _make_console_streams_tolerant()
        self.work_dir.mkdir(parents=True, exist_ok=True)
        manager = WorkflowManager(
            env=self.env,
            log_to_console=False,
            project_root=str(self.work_dir),
            storage="local",
        )
        if not getattr(manager, "bearer_token", None):
            manager.authenticate()

        extractor = MRTSExtractor(
            bearer_token=manager.bearer_token,
            token_expiration=manager.token_expiration,
            config=manager.config,
            workflow_ref=manager,
        )
        self.manager = manager
        self.extractor = extractor
        return self

    def fetch_parcel(
        self, parcel_id: str, wkt: str, start_date: str, end_date: str
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Return ``(observations, smoothed)`` for one parcel.

        ``observations`` follows the NDVI contract (without ``accepted``).
        ``smoothed`` has columns ``date`` and ``ndvi_smoothed``.
        """
        if self.extractor is None:
            self.connect()

        self.extractor.setup_mrts_parameters(
            start_date=start_date,
            end_date=end_date,
            **MRTS_PARAMS,
        )
        entity = {
            "id": str(parcel_id),
            "geometry": wkt,
            "start_date": start_date,
            "end_date": end_date,
        }
        result = self.extractor.process_single_entity_mrts(entity)
        error = (result or {}).get("error")
        data = (result or {}).get("data")

        if error:
            message = str(error.get("message", error)) if isinstance(error, dict) else str(error)
            if message.strip().lower() in _NO_DATA_MESSAGES:
                return empty_ndvi_df(), mrts_smoothed_series(None)
            raise RuntimeError(f"EarthDaily MRTS request failed: {message}")

        return mrts_to_ndvi_df(data), mrts_smoothed_series(data)
