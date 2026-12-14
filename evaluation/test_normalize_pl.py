"""Testy reguł normalizacji PolOCRBench. Oczekiwane wartości zapisane PRZED implementacją (bramka 2)."""
import random

import pytest

from normalize_pl import (cer_corpus, levenshtein, norm_amount, norm_date, norm_nip, norm_pesel, norm_text, wer_corpus,
                          valid_nip, valid_pesel)


def lev_ref(a, b) -> int:
    """Levenshtein w czystym Pythonie: wzorzec, z którym musi się zgadzać levenshtein (rapidfuzz)."""
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def test_levenshtein_matches_pure_reference_on_strings_and_token_lists():
    rng = random.Random(11)
    alpha = "abcąćęłńóśźż \n"
    for _ in range(500):
        a = "".join(rng.choice(alpha) for _ in range(rng.randrange(0, 40)))
        b = "".join(rng.choice(alpha) for _ in range(rng.randrange(0, 40)))
        assert levenshtein(a, b) == lev_ref(a, b)
        assert levenshtein(list(a), list(b)) == lev_ref(a, b)          # TEDS: treść komórki jako lista znaków
        wa, wb = a.split(), b.split()
        assert levenshtein(wa, wb) == lev_ref(wa, wb)                  # WER: listy słów


@pytest.mark.parametrize("raw,exp", [
    ("Zażółć\u00a0gęślą  jaźń", "Zażółć gęślą jaźń"),          # NBSP i podwójna spacja
    ("„Cytat” i «inny» oraz ‚pojedynczy’", '"Cytat" i "inny" oraz \'pojedynczy\''),
    ("a – b — c", "a - b - c"),                                  # półpauza / pauza
    ("e\u0301", "é"),                                             # NFD → NFC
    ("linia 1  \r\nlinia 2\t\t", "linia 1\nlinia 2"),             # CRLF, spacje końcowe, tabulatory
])
def test_norm_text(raw, exp):
    assert norm_text(raw) == exp


@pytest.mark.parametrize("raw,exp", [
    ("13.10.2026", "2026-10-13"),
    ("13 października 2026", "2026-10-13"),
    ("13 października 2026 r.", "2026-10-13"),
    ("1 X 2026", "2026-10-01"),
    ("2026-10-13", "2026-10-13"),
    ("13-10-2026", "2026-10-13"),
    ("13/10/2026", "2026-10-13"),
    ("5.1.2026", "2026-01-05"),
    ("31 grudnia 1899 r.", "1899-12-31"),
    ("kiedyś", "kiedyś"),                                         # nierozpoznane → bez zmian
    ("30.02.2026", "30.02.2026"),                                 # nieistniejąca data → bez zmian
])
def test_norm_date(raw, exp):
    assert norm_date(raw) == exp


@pytest.mark.parametrize("raw,exp", [
    ("1 234,50 zł", "1234.50"),
    ("1\u00a0234,5 PLN", "1234.50"),
    ("1.234,50", "1234.50"),
    ("1234.5", "1234.50"),
    ("12 złotych", "12.00"),
    ("-15,00 zł", "-15.00"),
    ("0,99", "0.99"),
    ("brak", "brak"),                                             # nierozpoznane → bez zmian
])
def test_norm_amount(raw, exp):
    assert norm_amount(raw) == exp


@pytest.mark.parametrize("raw,exp", [
    ("123-456-32-18", "1234563218"),
    ("PL 123 456 32 18", "1234563218"),
    ("PL1234563218", "1234563218"),
    ("123-45-63-218", "1234563218"),
    ("12345", "12345"),                                           # za krótki → same cyfry, bez zgadywania
])
def test_norm_nip(raw, exp):
    assert norm_nip(raw) == exp


def test_valid_nip():
    assert valid_nip("1234563218") is True                        # suma kontrolna poprawna
    assert valid_nip("1234563219") is False


@pytest.mark.parametrize("raw,exp", [("440514 01359", "44051401359"), ("44051401359", "44051401359")])
def test_norm_pesel(raw, exp):
    assert norm_pesel(raw) == exp


def test_valid_pesel():
    assert valid_pesel("44051401359") is True
    assert valid_pesel("44051401358") is False


def test_cer_sanity():
    assert cer_corpus(["abc", "Zażółć"], ["abc", "Zażółć"]) == 0.0
    assert cer_corpus([""], ["abcd"]) == 1.0                      # puste wyjście
    assert cer_corpus(["abxd"], ["abcd"]) == pytest.approx(0.25)
    assert cer_corpus(["a", "abcd"], ["b", "abcd"]) == pytest.approx(1 / 5)   # korpusowo: suma edycji / suma długości
    assert cer_corpus(["xxxxxxxx"], ["ab"]) == 1.0                # clip do 1


def test_wer_sanity():
    assert wer_corpus(["ala ma kota"], ["ala ma kota"]) == 0.0
    assert wer_corpus(["ala ma psa"], ["ala ma kota"]) == pytest.approx(1 / 3)
    assert wer_corpus(["ala ma kota."], ["ala ma kota ."]) == 0.0  # interpunkcja odklejona


# Testy akceptacyjne normalizacji KIE: oczekiwania zapisane przed porównaniem z tą implementacją;
# klucz = x-field-type ze schematów KIE.
KIE_ACCEPT_26 = [
    ("date", "13.10.2026", "2026-10-13"), ("date", "13 października 2026 r.", "2026-10-13"), ("date", "1 X 2026", "2026-10-01"),
    ("date", "2026/10/13", "2026-10-13"), ("amount", "1 234,50 zł", "1234.50"), ("amount", "1.234,5", "1234.50"),
    ("amount", "1,234.50 PLN", "1234.50"), ("amount", "-12,00", "-12.00"), ("amount", "1.234", "1234.00"),
    ("amount", "12,345", "12345.00"), ("quantity", "2,000 szt.", "2"), ("quantity", "0,50", "0.5"), ("vat_rate", "23%", "23"),
    ("vat_rate", "ZW", "zw"), ("vat_rate", "zw.", "zw"), ("nip", "PL 000-123-45-62", "0001234562"),
    ("krs", "99999999", "0099999999"), ("iban", "94 0000 0000 1234 5678 9012 3456", "PL94000000001234567890123456"),
    ("postal_code", "00950", "00-950"), ("case_ref", "gk. 6740 . 12 / 2026", "GK.6740.12/2026"),
    ("name", "ACME Spółka z ograniczoną odpowiedzialnością", "acme sp. z o.o."), ("name", "ACME SP. Z O. O.", "acme sp. z o.o."),
    ("address", "ul. Marszałkowska", "marszałkowska"), ("text", "„Cytat”  –  test", '"Cytat" - test'),
    ("legal_ref", "Art.61 §4 KPA", "art. 61 § 4 k.p.a."), ("currency", "zł", "PLN"),
]


@pytest.mark.parametrize("ftype,raw,exp", KIE_ACCEPT_26)
def test_kie_norm_acceptance(ftype, raw, exp):
    from normalize_pl import NORM
    assert NORM[ftype](raw) == exp


def test_legal_ref_abbreviations_only_as_separate_words():
    from normalize_pl import NORM
    assert NORM["legal_ref"]("art. 6k ust.1 ustawy o podatkach") == "art. 6k ust. 1 ustawy o podatkach"
    assert NORM["legal_ref"]("ustawy") != NORM["legal_ref"]("ust. awy")
    assert NORM["legal_ref"]("lit.a artykułu 5") == "lit. a artykułu 5"


def test_norm_none_and_unknown():
    from normalize_pl import NORM
    assert all(NORM[t](None) is None for t in ("text", "date", "amount", "nip", "iban", "name"))
    assert NORM["date"]("30.02.2026") == "30.02.2026"           # nieistniejąca data dalej bez zmian (różnica wobec v0.1)
    assert NORM["amount"]("brak") == "brak"
