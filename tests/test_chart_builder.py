"""Tests for low-confidence handling in the trend chart."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from meal_planner.reports import chart_builder
from meal_planner.reports.chart_builder import ChartBuilder

PERIOD = [{"start": date(2025, 1, 4), "end": date(2025, 1, 5)}]


@pytest.fixture
def build(tmp_path, monkeypatch):
    """Build a chart and return the (daily, ma) calories that were plotted."""
    monkeypatch.setattr(chart_builder.webbrowser, "open", lambda *_: None)
    captured = {}
    original = ChartBuilder._create_chart

    def spy(self, daily_df, ma_df, *args, **kwargs):
        captured["result"] = (daily_df["cal"].tolist(), ma_df["cal"].tolist())
        return original(self, daily_df, ma_df, *args, **kwargs)

    monkeypatch.setattr(ChartBuilder, "_create_chart", spy)

    def _build(cals, **kwargs):
        df = pd.DataFrame({
            "date": pd.date_range("2025-01-01", periods=len(cals)).strftime("%Y-%m-%d"),
            "cal": cals,
        }).dropna()
        ChartBuilder(tmp_path / "c.jpg").build_from_dataframe(df, window=3, **kwargs)
        return captured.get("result")

    return _build


CALS = [10, 20, 30, 900, 900, 60, 70, 80]
NAN = np.nan


def test_default_keeps_low_confidence_days(build):
    daily, ma = build(CALS, low_confidence_periods=PERIOD)
    assert daily == CALS
    np.testing.assert_allclose(ma, pd.Series(CALS).rolling(3).mean())


def test_hidden_days_are_gaps_and_ma_uses_remaining_days(build):
    daily, ma = build(CALS, low_confidence_periods=PERIOD, hide_low_confidence=True)
    np.testing.assert_allclose(daily, [10, 20, 30, NAN, NAN, 60, 70, 80])
    np.testing.assert_allclose(ma, [NAN, NAN, 20, 25, 30, 60, 65, 70])


def test_unlogged_days_still_blank_the_average(build):
    cals = [10, NAN, 30, 900, 900, 60, 70, 80]
    _, ma = build(cals, low_confidence_periods=PERIOD, hide_low_confidence=True)
    np.testing.assert_allclose(ma, [NAN, NAN, NAN, NAN, 30, 60, 65, 70])


def test_all_days_hidden_builds_no_chart(build, capsys):
    period = [{"start": date(2025, 1, 1), "end": date(2025, 12, 31)}]
    assert build(CALS, low_confidence_periods=period, hide_low_confidence=True) is None
    assert "every day in range is low confidence" in capsys.readouterr().out
