"""
Tests for the top --by grid column helpers.
"""
from meal_planner.commands.top_command import _grid_headers, _natural_key


def test_natural_sort():
    codes = ["MT.20", "MT.5B", "MT.5", "MT.100"]
    assert sorted(codes, key=_natural_key) == ["MT.5", "MT.5B", "MT.20", "MT.100"]


def test_headers_drop_shared_prefix():
    assert _grid_headers(["MT.5B", "MT.20"]) == ["5B", "20"]


def test_headers_full_code_when_mixed():
    assert _grid_headers(["EG.1", "MT.4"]) == ["EG.1", "MT.4"]
    assert _grid_headers(["MT.4", "X1"]) == ["MT.4", "X1"]
