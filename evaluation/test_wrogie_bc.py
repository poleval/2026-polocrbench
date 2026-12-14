"""Podzadania B / C na wrogim wyjściu modelu (sprawdzone przed pierwszym biegiem tabel i KIE)."""
import json
import os
import time

import pytest

from kie_score import pair
from normalize_pl import norm_amount
from teds import split_tables, teds, teds_page
from polocr_agregat import agreguj


T_AB = "<table><tr><td>a</td><td>b</td></tr></table>"
KIE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kie")


def test_xml_declaration_and_unparsable_documents():
    assert teds('<?xml version="1.0" encoding="utf-8"?>' + T_AB, T_AB) == 1.0
    assert split_tables('<?xml version="1.0" encoding="utf-8"?>' + T_AB) == [T_AB]
    for bad in ("<table", "<table><!-- x -->", "\x00<table>"):
        split_tables(bad)                                   # bez wyjątku
        assert 0.0 <= teds(bad, T_AB) <= 1.0


def test_bad_span_attribute_counts_as_one():
    for cs, rs in (("x", "99999"), ("²", "1"), ("1", "٣"), ("9" * 5000, "1")):
        x = f"<table><tr><td colspan='{cs}' rowspan='{rs}'>a</td><td>b</td></tr></table>"
        assert teds(x, T_AB) == 1.0


def test_oversized_prediction_is_bounded_in_time():
    big = "<table>" + "<tr>" + "<td>z</td>" * 1500 + "</tr></table>"
    t = time.perf_counter()
    assert teds(big, T_AB) == 0.0
    many = [T_AB] * 200
    assert teds_page(many, [T_AB]) == pytest.approx(1 / 200)
    assert time.perf_counter() - t < 60                            # z limitami < 1 s bez obciążenia; bez nich minuty


def test_amount_beyond_decimal_precision_is_left_unchanged():
    s = "1" * 40 + ",00 zł"
    assert norm_amount(s) == s


def test_kie_wrong_nested_types_score_as_wrong_not_crash():
    ref = json.load(open(os.path.join(KIE, "examples", "invoice_ref.json"), encoding="utf-8"))
    sch = os.path.join(KIE, "..", "..", "schemas")
    (tp0, fp0, fn0), _ = pair(sch, ref, ref)
    bad = dict(ref, seller=["nie", "słownik"], line_items={"nie": "lista"}, number={"x": 1}, totals="napis")
    (tp, fp, fn), _ = pair(sch, ref, bad)
    assert tp < tp0 and fn > 0
    num = dict(ref, issue_place=123)                         # liczba zamiast napisu: porównana jako napis, bez wyjątku
    pair(sch, ref, num)


def test_aggregate_mean_and_partial_submission():
    def w(s, sc):
        return {"subtask": s, "metric": "m", "score": sc, "provenance": {"expected_sha8": "e"}}
    r = agreguj([w("A", 0.9), w("B", 0.6), w("C", 0.3)])
    assert r["srednia_zgloszonych"] == pytest.approx(0.6) and not r["czesciowe"]
    r = agreguj([w("A", 0.9)])
    assert r["czesciowe"] and r["brakujace"] == ["B", "C"]
    assert r["srednia_zgloszonych"] == 0.9 and r["srednia_braki_jako_0"] == pytest.approx(0.3)
    with pytest.raises(SystemExit):
        agreguj([w("A", 0.9), w("A", 0.8)])
