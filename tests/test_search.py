"""
Tests for CodeMatcher (plan search --codes / top --match).
"""
from types import SimpleNamespace

from meal_planner.utils.search import CodeMatcher


class FakeMaster:
    cols = SimpleNamespace(code="code", option="option", section="section")
    _rows = {
        "MT.10": {"code": "MT.10", "option": "Deli turkey slices", "section": "Meat"},
        "MT.20": {"code": "MT.20", "option": "Turkey sausage, bfast", "section": "Meat"},
        "MT.22": {"code": "MT.22", "option": "Bacon, bfast", "section": "Meat"},
        "EG.1": {"code": "EG.1", "option": "Egg, large", "section": "Eggs"},
        "VE.12": {"code": "VE.12", "option": "Green beans", "section": "Vegetables"},
    }

    def lookup_code(self, code):
        return self._rows.get(code.upper())


def _m(expr):
    return CodeMatcher(FakeMaster(), expr)


def test_code_prefix_and_glob():
    assert _m("mt.").matches("MT.10")
    assert not _m("mt.").matches("EG.1")
    assert _m("mt.2?").matches("MT.22")
    assert not _m("mt.2?").matches("MT.10")
    # a dotted term is a code prefix only, never text
    assert not _m("ve.").matches("EG.1")


def test_text_terms_match_name_and_section():
    assert _m("bfast").matches("MT.22")
    assert _m("eggs").matches("EG.1")            # section text
    assert _m('"green beans"').matches("VE.12")  # quoted phrase


def test_item_level_boolean():
    m = _m("mt. bfast")
    assert m.matches("MT.20") and m.matches("MT.22")
    assert not m.matches("MT.10")
    m = _m("bfast not bacon")
    assert m.matches("MT.20") and not m.matches("MT.22")
    m = _m("egg or bacon")
    assert m.matches("EG.1") and m.matches("MT.22") and not m.matches("MT.20")


def test_meal_level_terms_may_match_different_items():
    m = _m("mt.10 and eg.1")
    assert m.matches_any(["MT.10", "EG.1", "VE.12"])
    assert not m.matches_any(["MT.10", "VE.12"])
    assert not _m("eg. not bacon").matches_any(["EG.1", "MT.22"])


def test_unknown_code_only_matches_by_code():
    assert _m("xx.").matches("XX.1")
    assert not _m("turkey").matches("XX.1")
