"""KIE: długie pola i elementy zbiorów z literówką = TP, zła liczba = FN + FP,
kwota słownie dokładnie, forma z kartki z „_warianty” = TP."""
import json
import os

from kie_score import pair, score
from normalize_pl import NORM

PODSTAWA = "art. 207 § 1 ustawy z dnia 14 czerwca 1960 r. Kodeks postępowania administracyjnego"
SLOWNIE = "dwadzieścia pięć tysięcy trzysta złotych i pięćdziesiąt groszy"


def _wynik(path, ft, ref, pred):
    (tp, fp, fn), _ = score({path: (ft, NORM[ft](ref))}, {path: (ft, NORM[ft](pred))})
    return tp, fp, fn


def test_typo_in_word_of_long_field_counts_as_correct():
    assert _wynik("legal_basis", "text", PODSTAWA, PODSTAWA.replace("postępowania", "postępowanla")) == (1, 0, 0)


def test_changed_digit_in_long_field_is_wrong():
    assert _wynik("legal_basis", "text", PODSTAWA, PODSTAWA.replace("207", "201")) == (0, 1, 1)


def test_amount_in_words_is_always_exact():
    assert _wynik("totals.amount_in_words", "text", SLOWNIE, SLOWNIE.replace("pięć", "sześć", 1)) == (0, 1, 1)
    assert _wynik("totals.amount_in_words", "text", SLOWNIE, SLOWNIE.replace("groszy", "groszv")) == (0, 1, 1)


def test_short_field_and_far_edit_stay_exact():
    assert _wynik("subject", "text", "Wezwanie do zapłaty", "Wezwanie do zaplaty") == (0, 1, 1)
    assert _wynik("subject", "text", PODSTAWA, PODSTAWA[:40]) == (0, 1, 1)


def _zbior(elementy):
    out = {}
    for e in elementy:
        lv = NORM["legal_ref"](e)
        out[f"legal_basis[{lv}]"] = ("legal_ref", True, "legal_basis", lv)
    return out


USTAWY = ["art. 2 ust. 1 pkt 1 ustawy z dnia 12 stycznia 1991 r. o podatkach i opłatach lokalnych",
          "art. 104 § 1 ustawy z dnia 14 czerwca 1960 r. Kodeks postępowania administracyjnego"]


def test_legal_basis_set_pairs_typos_ignores_order_and_rejects_other_article():
    lit = [USTAWY[1], USTAWY[0].replace("podatkach", "podatkah")]          # kolejność zamieniona + literówka
    assert score(_zbior(USTAWY), _zbior(lit))[0] == (2, 0, 0)
    inny = [USTAWY[0].replace("art. 2", "art. 3"), USTAWY[1]]               # inny numer artykułu
    assert score(_zbior(USTAWY), _zbior(inny))[0] == (1, 1, 1)
    assert score(_zbior(USTAWY), _zbior(USTAWY[:1]))[0] == (1, 0, 1)        # pominięty element = samo FN


def test_printed_variant_counts_like_reference_regardless_of_name_length():
    here = os.path.dirname(os.path.abspath(__file__))
    kie = os.path.join(here, "kie")
    ref = json.load(open(os.path.join(kie, "examples", "official_letter_ref.json"), encoding="utf-8"))
    ref["appeal_body"] = "Samorządowe Kolegium Odwoławcze w Pile"                   # 38 znaków: poza progiem
    pred = dict(ref, appeal_body="Samorządowego Kolegium Odwoławczego w Pile")        # forma z pouczenia
    sch = os.path.join(here, "..", "schemas")
    bez = pair(sch, ref, pred)[0]
    ref["_warianty"] = {"Samorządowe Kolegium Odwoławcze w Pile": ["Samorządowego Kolegium Odwoławczego w Pile"]}
    z = pair(sch, ref, pred)[0]
    assert bez[1] == bez[2] == 1 and z[1] == z[2] == 0                              # FN + FP → TP
    inny = dict(ref, appeal_body="Samorządowe Kolegium Odwoławcze w Pucku")
    assert pair(sch, ref, inny)[0][1:] == (1, 1)                                     # wariant nie otwiera innych nazw
