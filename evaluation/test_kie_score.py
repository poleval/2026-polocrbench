"""Testy akceptacyjne scorera KIE: 4 pary z selftestu normalizacji KIE (oczekiwania zapisane przed implementacją), na
schematach i przykładach (dane fikcyjne, v0.1a)."""
import json
import os

from kie_score import Schemas, f1, pair

HERE = os.path.dirname(os.path.abspath(__file__))
SCH = os.path.join(HERE, "..", "schemas")
EX = os.path.join(HERE, "kie", "examples")


def ex(name):
    return json.load(open(os.path.join(EX, name), encoding="utf-8"))


def test_invoice_ref_vs_ref():
    ref = ex("invoice_ref.json")
    (tp, fp, fn), _ = pair(SCH, ref, ref)
    assert tp > 0 and (fp, fn) == (0, 0)


def test_invoice_perturbations():
    ref = ex("invoice_ref.json")
    (tp, _, _), _ = pair(SCH, ref, ref)
    pred = json.loads(json.dumps(ref))
    pred["line_items"] = list(reversed(pred["line_items"]))   # kolejność pozycji bez znaczenia (po line_no)
    pred["totals"]["gross_amount"] = "2 460,00 zł"              # inna forma tej samej kwoty
    pred["seller"]["nip"] = "PL 000-000-00-00"                 # zły NIP: FN + FP
    pred["buyer"]["address"]["unit_no"] = "7"                   # ref null: FP
    (tp2, fp2, fn2), _ = pair(SCH, ref, pred)
    assert (tp2, fp2, fn2) == (tp - 1, 2, 1)


def test_contract_parties_reversed_role_uppercase():
    c = ex("contract_ref.json")
    cp = json.loads(json.dumps(c))
    cp["parties"].reverse()
    cp["parties"][0]["role"] = cp["parties"][0]["role"].upper()
    assert pair(SCH, c, cp)[0][1:] == (0, 0)


def test_letter_legal_basis_other_form():
    lt = ex("official_letter_ref.json")
    lp = json.loads(json.dumps(lt))
    lp["legal_basis"] = ["Art.64 §2 KPA"]
    assert pair(SCH, lt, lp)[0][1:] == (0, 0)


def test_wrong_doc_type_and_invalid_json():
    ref = ex("invoice_ref.json")
    (tp, _, _), _ = pair(SCH, ref, ref)
    assert pair(SCH, ref, {"doc_type": "contract"})[0] == (0, 0, tp)
    assert pair(SCH, ref, "{nie json")[0] == (0, 0, tp)
    assert f1(0, 0, tp) == 0.0
