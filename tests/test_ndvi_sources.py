import numpy as np
import pandas as pd
import pytest

import earthdaily_source as eds
import ndvi_compare as cmp


# ---------------------------------------------------------------- EarthDaily mapping

def _mrts_raw():
    return pd.DataFrame(
        {
            "entity_id": ["p1", "p1", "p1"],
            "date": ["2026-05-11T00:00:00Z", "2026-05-01T00:00:00Z", "2026-05-06T00:00:00Z"],
            "raw_value": [0.61, 0.42, np.nan],
            "noised": [False, False, True],
            "mask": ["Native", "Native", "ML"],
            "coveragePercent": [100.0, 55.0, 90.0],
            "image_id": ["img3", "img1", "img2"],
        }
    )


def test_mrts_mapping_contract_and_order():
    df = eds.mrts_to_ndvi_df(_mrts_raw())
    assert list(df.columns) == eds.NDVI_COLUMNS
    assert df["date_start"].dt.tz is None
    assert list(df["date_start"].dt.strftime("%Y-%m-%d")) == ["2026-05-01", "2026-05-06", "2026-05-11"]
    assert df["ndvi_p50"].iloc[0] == pytest.approx(0.42)
    assert df["valid_fraction_pct"].tolist() == [55.0, 90.0, 100.0]
    assert df["ndvi_p25"].isna().all() and df["ndvi_mean"].isna().all()
    assert df["image_id"].tolist() == ["img1", "img2", "img3"]


def test_mrts_mapping_empty_and_none():
    for value in (None, pd.DataFrame(), pd.DataFrame({"raw_value": [0.5]})):
        df = eds.mrts_to_ndvi_df(value)
        assert df.empty
        assert list(df.columns) == eds.NDVI_COLUMNS


def test_mrts_mapping_handles_missing_optional_columns():
    df = eds.mrts_to_ndvi_df(pd.DataFrame({"date": ["2026-06-01"], "raw_value": ["0.5"]}))
    assert df["ndvi_p50"].iloc[0] == pytest.approx(0.5)
    assert df["noised"].tolist() == [False]
    assert np.isnan(df["valid_fraction_pct"].iloc[0])


def test_accepted_mask_uses_threshold_only_noise_is_informational():
    df = eds.mrts_to_ndvi_df(_mrts_raw())
    # coverage sorted by date: 55, 90 (noised), 100
    assert eds.accepted_mask(df, 60).tolist() == [False, True, True]
    assert eds.accepted_mask(df, 50).tolist() == [True, True, True]


def test_accepted_mask_without_noised_column_matches_cdse_rule():
    df = pd.DataFrame({"valid_fraction_pct": [10.0, 80.0, np.nan]})
    assert eds.accepted_mask(df, 70).tolist() == [False, True, False]


class _FakeExtractor:
    def __init__(self, result):
        self.result = result
        self.params = None
        self.entity = None

    def setup_mrts_parameters(self, **kwargs):
        self.params = kwargs

    def process_single_entity_mrts(self, entity):
        self.entity = entity
        return self.result


def _client_with(result):
    client = eds.EarthDailyNdviClient(env="prod")
    client.extractor = _FakeExtractor(result)
    return client


def _mrts_full():
    """Full mode: raw rows merged with daily smoothed rows on date (outer join)."""
    raw = _mrts_raw()
    smoothed = pd.DataFrame(
        {
            "date": pd.date_range("2026-05-01", "2026-05-11", freq="D").strftime("%Y-%m-%dT00:00:00Z"),
            "smoothed_value": np.linspace(0.40, 0.60, 11),
        }
    )
    return pd.merge(raw, smoothed, on="date", how="outer")


def test_full_mode_keeps_only_acquisitions_as_observations():
    df = eds.mrts_to_ndvi_df(_mrts_full())
    assert len(df) == 3
    assert df["image_id"].tolist() == ["img1", "img2", "img3"]


def test_smoothed_series_extraction():
    sm = eds.mrts_smoothed_series(_mrts_full())
    assert len(sm) == 11
    assert sm["date"].dt.tz is None
    assert sm["ndvi_smoothed"].iloc[0] == pytest.approx(0.40)
    assert sm["ndvi_smoothed"].iloc[-1] == pytest.approx(0.60)
    assert eds.mrts_smoothed_series(_mrts_raw()).empty
    assert eds.mrts_smoothed_series(None).empty


def test_smoothed_on_daily_grid_interpolates_and_fills_edges():
    sm = pd.DataFrame({"date": pd.to_datetime(["2026-05-03", "2026-05-05"]), "ndvi_smoothed": [0.2, 0.4]})
    grid = pd.date_range("2026-05-01", "2026-05-07", freq="D")
    out = eds.smoothed_on_daily_grid(sm, grid)
    assert out.tolist() == pytest.approx([0.2, 0.2, 0.2, 0.3, 0.4, 0.4, 0.4])
    with pytest.raises(ValueError):
        eds.smoothed_on_daily_grid(None, grid)


def test_client_sends_sentinel2_smoothed_request():
    client = _client_with({"data": _mrts_full(), "error": None})
    df, sm = client.fetch_parcel("p1", "POLYGON ((0 0, 1 0, 1 1, 0 0))", "2026-05-01", "2026-06-01")
    p = client.extractor.params
    assert p["sensors"] == ["Sentinel_2"]
    assert p["mode"] == "full" and p["smoothing_method"] == "Whittaker"
    assert p["apply_end_of_curve"] is False
    assert len(sm) == 11
    assert p["start_date"] == "2026-05-01" and p["end_date"] == "2026-06-01"
    assert client.extractor.entity["id"] == "p1"
    assert len(df) == 3


def test_client_no_data_returns_empty_frame():
    client = _client_with({"data": None, "error": {"message": "No MRTS data found", "entity_id": "p1"}})
    df, sm = client.fetch_parcel("p1", "POLYGON EMPTY", "2026-05-01", "2026-06-01")
    assert df.empty and sm.empty


def test_client_other_error_raises():
    client = _client_with({"data": None, "error": {"message": "HTTP 401", "entity_id": "p1"}})
    with pytest.raises(RuntimeError, match="HTTP 401"):
        client.fetch_parcel("p1", "POLYGON EMPTY", "2026-05-01", "2026-06-01")


def test_unknown_environment_rejected():
    with pytest.raises(ValueError):
        eds.EarthDailyNdviClient(env="staging")


# ---------------------------------------------------------------- comparison

def _ndvi(dates, values, accepted=None):
    return pd.DataFrame(
        {
            "date_start": pd.to_datetime(dates),
            "ndvi_p50": values,
            "accepted": accepted if accepted is not None else [True] * len(dates),
        }
    )


def test_pairing_same_day_and_metrics():
    a = _ndvi(["2026-05-01", "2026-05-06", "2026-05-11", "2026-05-16"], [0.2, 0.4, 0.6, 0.8])
    b = _ndvi(["2026-05-01", "2026-05-06", "2026-05-11", "2026-05-21"], [0.3, 0.5, 0.7, 0.9])
    pairs = cmp.pair_observations(a, b)
    assert len(pairs) == 3
    m = cmp.agreement_metrics(pairs)
    assert m["bias"] == pytest.approx(0.1)
    assert m["rmse"] == pytest.approx(0.1)
    assert m["pearson_r"] == pytest.approx(1.0)


def test_pairing_tolerance_and_tz_aware_input():
    a = _ndvi(["2026-05-01"], [0.5])
    a["date_start"] = a["date_start"].dt.tz_localize("UTC")
    b = _ndvi(["2026-05-02"], [0.6])
    assert cmp.pair_observations(a, b, tolerance_days=0).empty
    pairs = cmp.pair_observations(a, b, tolerance_days=1)
    assert pairs["lag_days"].tolist() == [1]


def test_pairing_ignores_rejected_when_requested():
    a = _ndvi(["2026-05-01", "2026-05-06"], [0.5, 0.6], accepted=[True, False])
    b = _ndvi(["2026-05-01", "2026-05-06"], [0.5, 0.6])
    assert len(cmp.pair_observations(a, b, accepted_only=True)) == 1
    assert len(cmp.pair_observations(a, b, accepted_only=False)) == 2


def test_compare_parcels_includes_pooled_row_and_missing_parcels():
    ra = {"p1": _ndvi(["2026-05-01"], [0.5]), "p2": _ndvi(["2026-05-01"], [0.4])}
    rb = {"p1": _ndvi(["2026-05-01"], [0.55])}
    metrics, pairs = cmp.compare_parcels(ra, rb)
    assert metrics["parcel_id"].tolist() == ["p1", "p2", "ALL"]
    p2 = metrics.set_index("parcel_id").loc["p2"]
    assert p2["n_pairs"] == 0 and p2["n_b"] == 0
    assert metrics.set_index("parcel_id").loc["ALL", "n_pairs"] == 1
    assert len(pairs) == 1
