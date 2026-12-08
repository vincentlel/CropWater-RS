# Part of a modified version of CropWater-RS (c) Alexey Valero-Jorge, licensed GPL-3.0-only.
# Added 2026-12-08 (optional EarthDaily Agriculture NDVI pipeline). See LICENSE and CHANGELOG.md.

"""Compare parcel NDVI observations from two retrieval pipelines (e.g. CDSE vs EarthDaily).

Observations are paired by acquisition day, optionally within a small tolerance.
Agreement statistics are computed on the pairs. The convention is
``difference = b - a``, so with ``a`` = CDSE and ``b`` = EarthDaily a positive
bias means EarthDaily reads higher.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

PAIR_COLUMNS = ["date_a", "date_b", "ndvi_a", "ndvi_b", "difference", "lag_days"]
METRIC_KEYS = ["n_a", "n_b", "n_pairs", "bias", "mae", "rmse", "pearson_r"]


def _observations(df: pd.DataFrame | None, accepted_only: bool) -> pd.DataFrame:
    if df is None or df.empty or "ndvi_p50" not in df.columns:
        return pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]"), "ndvi": pd.Series(dtype="float64")})
    obs = df
    if accepted_only and "accepted" in obs.columns:
        obs = obs.loc[obs["accepted"].fillna(False).astype(bool)]
    out = pd.DataFrame(
        {
            "date": pd.to_datetime(obs["date_start"], utc=True).dt.tz_convert(None).dt.normalize(),
            "ndvi": pd.to_numeric(obs["ndvi_p50"], errors="coerce"),
        }
    ).dropna()
    # One value per day (several tiles / intervals can share a day).
    return out.groupby("date", as_index=False)["ndvi"].median().sort_values("date").reset_index(drop=True)


def pair_observations(
    df_a: pd.DataFrame | None,
    df_b: pd.DataFrame | None,
    tolerance_days: int = 0,
    accepted_only: bool = True,
) -> pd.DataFrame:
    """Pair each observation of ``a`` with the nearest observation of ``b`` within tolerance."""
    a = _observations(df_a, accepted_only)
    b = _observations(df_b, accepted_only)
    if a.empty or b.empty:
        return pd.DataFrame({c: pd.Series(dtype="float64") for c in PAIR_COLUMNS})

    merged = pd.merge_asof(
        a.rename(columns={"ndvi": "ndvi_a"}).assign(date_a=a["date"]),
        b.rename(columns={"ndvi": "ndvi_b"}).assign(date_b=b["date"]),
        on="date",
        direction="nearest",
        tolerance=pd.Timedelta(days=int(tolerance_days)),
    ).dropna(subset=["ndvi_b"])

    # Keep a one-to-one match: if several a-dates hit the same b-date, keep the closest.
    merged["lag_days"] = (merged["date_b"] - merged["date_a"]).dt.days
    merged = (
        merged.assign(_abs=merged["lag_days"].abs())
        .sort_values(["date_b", "_abs"])
        .drop_duplicates("date_b", keep="first")
        .sort_values("date_a")
    )
    merged["difference"] = merged["ndvi_b"] - merged["ndvi_a"]
    return merged[PAIR_COLUMNS].reset_index(drop=True)


def agreement_metrics(pairs: pd.DataFrame, n_a: int = 0, n_b: int = 0) -> dict:
    """Bias, MAE, RMSE and Pearson r of paired observations (NaN when undefined)."""
    n = int(len(pairs))
    metrics = {"n_a": int(n_a), "n_b": int(n_b), "n_pairs": n,
               "bias": np.nan, "mae": np.nan, "rmse": np.nan, "pearson_r": np.nan}
    if n == 0:
        return metrics
    d = pairs["difference"].to_numpy(dtype=float)
    metrics["bias"] = float(np.mean(d))
    metrics["mae"] = float(np.mean(np.abs(d)))
    metrics["rmse"] = float(np.sqrt(np.mean(d ** 2)))
    if n >= 3:
        a = pairs["ndvi_a"].to_numpy(dtype=float)
        b = pairs["ndvi_b"].to_numpy(dtype=float)
        if np.std(a) > 0 and np.std(b) > 0:
            metrics["pearson_r"] = float(np.corrcoef(a, b)[0, 1])
    return metrics


def compare_parcels(
    results_a: dict,
    results_b: dict,
    tolerance_days: int = 0,
    accepted_only: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare every parcel present in either result set.

    Returns ``(metrics_df, pairs_df)``. ``metrics_df`` has one row per parcel plus
    an ``ALL`` row computed on the pooled pairs.
    """
    rows, pair_frames = [], []
    for parcel_id in sorted(set(results_a) | set(results_b), key=str):
        df_a, df_b = results_a.get(parcel_id), results_b.get(parcel_id)
        pairs = pair_observations(df_a, df_b, tolerance_days, accepted_only)
        n_a = len(_observations(df_a, accepted_only))
        n_b = len(_observations(df_b, accepted_only))
        rows.append({"parcel_id": str(parcel_id), **agreement_metrics(pairs, n_a, n_b)})
        if not pairs.empty:
            pair_frames.append(pairs.assign(parcel_id=str(parcel_id)))

    pairs_all = (
        pd.concat(pair_frames, ignore_index=True)
        if pair_frames
        else pd.DataFrame({c: pd.Series(dtype="float64") for c in ["parcel_id", *PAIR_COLUMNS]})
    )
    if rows:
        pooled = agreement_metrics(
            pairs_all,
            sum(r["n_a"] for r in rows),
            sum(r["n_b"] for r in rows),
        )
        rows.append({"parcel_id": "ALL", **pooled})
    metrics = pd.DataFrame(rows, columns=["parcel_id", *METRIC_KEYS])
    return metrics, pairs_all[["parcel_id", *PAIR_COLUMNS]]
