"""Bramka 1 (sanity) skryptu PolOCRBench: ref = wyjście, puste wyjście, permutacja wierszy, obce page_id."""
import json
import os

import pytest

from polocr_eval import evaluate

MD = {"p1": "# Faktura nr 1\n\nSprzedawca: Firma „Test”", "p2": "Zażółć gęślą jaźń", "p3": "linia\ndruga linia"}
TB = {"p1": "<table><tr><td>a</td><td>1 234,50</td></tr></table>",
      "p2": "<p>x</p><table><tr><td>b</td></tr></table><table><tr><td>c</td><td>d</td></tr></table>"}
KIE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kie")
_EX = lambda n: json.load(open(os.path.join(KIE_DIR, "examples", n), encoding="utf-8"))   # noqa: E731


def tsv(tmp_path, name, rows, order=None):
    p = tmp_path / name
    keys = order or sorted(rows)
    p.write_text("".join(f"{k}\t{json.dumps(rows[k], ensure_ascii=False)}\n" for k in keys), encoding="utf-8")
    return p


@pytest.fixture
def kie():
    return (os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "schemas"),
            {"p1": _EX("invoice_ref.json"), "p2": _EX("contract_ref.json")})


def test_identity(tmp_path, kie):
    ra = evaluate("A", tsv(tmp_path, "ea", MD), tsv(tmp_path, "oa", MD))
    assert (ra["score"], ra["aux"]) == (1.0, {"wer": 0.0, "md_struct": 1.0})
    rb = evaluate("B", tsv(tmp_path, "eb", TB), tsv(tmp_path, "ob", TB))
    assert (rb["score"], rb["aux"]["teds_struct"]) == (1.0, 1.0)
    sch, docs = kie
    rc = evaluate("C", tsv(tmp_path, "ec", docs), tsv(tmp_path, "oc", docs), sch)
    assert rc["score"] == 1.0 and set(rc["aux"]["per_type_f1"].values()) == {1.0}


def test_wrong_identifier_lowers_only_identifier_group(tmp_path, kie):
    sch, docs = kie
    zly = json.loads(json.dumps(docs))
    zly["p1"]["seller"]["nip"] = "0001234563"                   # jedna cyfra; NIP z urzędem 000 = syntetyczny
    aux = evaluate("C", tsv(tmp_path, "ec", docs), tsv(tmp_path, "oc", zly), sch)["aux"]
    assert aux["f1_reszta"] == 1.0 and 0.0 < aux["f1_identyfikatory"] < 1.0


def test_empty_output(tmp_path, kie):
    empty = tmp_path / "empty"
    empty.write_text("", encoding="utf-8")
    ra = evaluate("A", tsv(tmp_path, "ea", MD), empty)
    assert (ra["score"], ra["missing_pages"]) == (0.0, 3)
    assert evaluate("B", tsv(tmp_path, "eb", TB), empty)["score"] == 0.0
    sch, docs = kie
    assert evaluate("C", tsv(tmp_path, "ec", docs), empty, sch)["score"] == 0.0


def test_row_permutation_invariant(tmp_path):
    hyp = dict(MD, p2="Zazolc gesla jazn")
    a = evaluate("A", tsv(tmp_path, "e", MD), tsv(tmp_path, "o1", hyp, ["p1", "p2", "p3"]))
    b = evaluate("A", tsv(tmp_path, "e", MD), tsv(tmp_path, "o2", hyp, ["p3", "p1", "p2"]))
    assert a["score"] == b["score"] and a["ci95"] == b["ci95"] and a["score"] < 1.0


def test_unknown_page_id_rejected(tmp_path):
    with pytest.raises(SystemExit) as e:
        evaluate("A", tsv(tmp_path, "e", MD), tsv(tmp_path, "o", dict(MD, p9="x")))
    assert e.value.code == 2
