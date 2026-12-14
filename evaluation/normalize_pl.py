"""Reguły normalizacji i metryki tekstowe PolOCRBench (licencja Apache-2.0).

Każda reguła ma testy w test_normalize_pl.py (oczekiwania zapisane przed implementacją). Wersja reguł: NORM_VERSION.
Deterministyczne. Levenshtein z rapidfuzz (pin w requirements-lock.txt), z testem zgodności z implementacją w czystym
Pythonie (test_normalize_pl.lev_ref).
"""
import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation

from rapidfuzz.distance import Levenshtein

NORM_VERSION = "0.2"   # 0.2: typy pól KIE scalone tutaj jako jedyne źródło reguł

_QUOTES = {"„": '"', "”": '"', "“": '"', "«": '"', "»": '"', "‚": "'", "’": "'", "‘": "'"}
_DASHES = {"–": "-", "—": "-", "‑": "-", "−": "-"}
_SPACES = re.compile(r"[ \t\u00a0\u2009\u202f\u2007]+")


def norm_text(s: str) -> str:
    """NFC, cudzysłowy i myślniki → ASCII, spacje (w tym NBSP, wąskie) → jedna spacja, trim linii, \\n jako koniec linii."""
    s = unicodedata.normalize("NFC", s)
    s = "".join(_QUOTES.get(c, _DASHES.get(c, c)) for c in s)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    lines = [_SPACES.sub(" ", ln).strip() for ln in s.split("\n")]
    return "\n".join(lines).strip("\n")


_MONTHS = {"stycz": 1, "lut": 2, "mar": 3, "kwie": 4, "maj": 5, "czerw": 6, "lip": 7, "sierp": 8, "wrze": 9,
           "paźdz": 10, "pazdz": 10, "listop": 11, "grud": 12}   # rdzenie: pełne nazwy i skróty
_ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12}


def _iso(y, m, d):
    y = int(y)
    y = y + 2000 if y < 100 else y
    try:
        return date(y, int(m), int(d)).isoformat()
    except ValueError:
        return None


def norm_date(s: str) -> str:
    """Daty PL → ISO YYYY-MM-DD (cyfry z . / - albo spacją, miesiące słownie i skrótem, rzymskie, rok 2-cyfrowy → 20xx);
    nierozpoznane albo nieistniejące (np. 30.02) → wejście bez zmian (dosłowne porównanie)."""
    t = norm_text(s).strip().casefold()
    t = re.sub(r"\s*(r\.?|roku)$", "", t).strip(" .")
    m = re.fullmatch(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", t)
    if m:
        return _iso(m.group(1), m.group(2), m.group(3)) or s
    m = re.fullmatch(r"(\d{1,2})[-./ ](\d{1,2})[-./ ](\d{2}|\d{4})", t)
    if m:
        return _iso(m.group(3), m.group(2), m.group(1)) or s
    m = re.fullmatch(r"(\d{1,2})\s+([^\W\d_]+)\.?\s+(\d{2}|\d{4})", t)
    if m:
        word = m.group(2)
        mon = _ROMAN.get(word.upper()) or next((n for k, n in _MONTHS.items() if word.startswith(k)), None)
        if mon:
            return _iso(m.group(3), mon, m.group(1)) or s
    return s


def _decimal(s, comma_is_decimal):
    """Liczba z zapisu PL / EN: oba separatory → ostatni jest dziesiętny; sam przecinek → dziesiętny, chyba że
    po nim są dokładnie 3 cyfry (tysiące); sama kropka z grupą 3 cyfr → tysiące (konwencja PL, gdy nie ilość)."""
    t = re.sub(r"(?i)(pln|zł|złotych|zl|eur|euro|usd|gbp|chf|[€$£])", "", s)
    neg = t.strip().startswith("-") or (t.strip().startswith("(") and t.strip().endswith(")"))
    t = re.sub(r"[^\d.,]", "", t)
    if not t:
        return None
    if "," in t and "." in t:
        dec = "," if t.rfind(",") > t.rfind(".") else "."
        t = t.replace("." if dec == "," else ",", "").replace(dec, ".")
    elif "," in t:
        parts = t.split(",")
        t = t.replace(",", ".") if (comma_is_decimal or len(parts) == 2 and len(parts[1]) != 3) else t.replace(",", "")
    elif t.count(".") > 1 or (not comma_is_decimal and re.fullmatch(r"\d{1,3}\.\d{3}", t)):
        t = t.replace(".", "")
    try:
        x = Decimal(t)
    except InvalidOperation:
        return None
    return -x if neg else x


def norm_amount(s: str) -> str:
    """Kwoty → Decimal z 2 miejscami ('1 234,50 zł' → '1234.50', '1.234' → '1234.00'); nierozpoznane → bez zmian."""
    x = _decimal(norm_text(s), comma_is_decimal=False)
    if x is None:
        return s
    try:
        return str(x.quantize(Decimal("0.01")))
    except InvalidOperation:      # > 26 cyfr całości: poza precyzją kontekstu → bez zmian
        return s


def norm_nip(s: str) -> str:
    """NIP → same cyfry (zdjęte PL, myślniki, spacje). Suma kontrolna osobno (valid_nip), nie zmienia porównania."""
    t = re.sub(r"^\s*PL", "", norm_text(s), flags=re.IGNORECASE)
    return re.sub(r"\D", "", t)


def valid_nip(d: str) -> bool:
    if not re.fullmatch(r"\d{10}", d):
        return False
    w = (6, 5, 7, 2, 3, 4, 5, 6, 7)
    return sum(int(c) * k for c, k in zip(d, w)) % 11 == int(d[9])


def norm_pesel(s: str) -> str:
    return re.sub(r"\D", "", norm_text(s))


_LEGAL_FORMS = [(r"sp(ółka|\.)?\s*z\s*o(graniczoną)?\.?\s*o(dpowiedzialnością)?\.?", "sp. z o.o."),
                (r"spółka akcyjna|s\.\s*a\.", "s.a."), (r"sp(ółka|\.)\s*k(omandytowa|\.)", "sp.k."),
                (r"sp(ółka|\.)\s*j(awna|\.)", "sp.j."), (r"s(półka|\.)\s*c(ywilna|\.)", "s.c.")]
_STREET_PREFIX = re.compile(r"^(ul\.?|ulica|al\.?|aleja|aleje|pl\.?|plac|os\.?|osiedle)\s+", re.I)


def norm_field_text(s: str) -> str:
    """Pole jednowierszowe KIE: norm_text + wszystkie białe znaki (też \\n) → jedna spacja. Wielkość liter bez zmian."""
    return re.sub(r"\s+", " ", norm_text(s)).strip()


def norm_name(s: str) -> str:
    t = norm_field_text(s).casefold()
    for pat, canon in _LEGAL_FORMS:
        t = re.sub(pat, canon, t)
    return re.sub(r"\s+", " ", t).strip(" ,")


def norm_quantity(s: str) -> str:
    t = norm_field_text(s)
    x = _decimal(re.sub(r"[a-zA-Ząćęłńóśźż.]+$", "", t.strip()) or t, comma_is_decimal=True)
    return s if x is None else format(x.normalize(), "f")


def norm_currency(s: str) -> str:
    u = norm_field_text(s).upper().strip(".")
    return {"ZŁ": "PLN", "ZL": "PLN", "ZŁOTYCH": "PLN", "€": "EUR", "EURO": "EUR", "$": "USD", "£": "GBP"}.get(u, u)


def norm_vat_rate(s: str) -> str:
    t = norm_field_text(s).casefold().replace("%", "").replace(" ", "").strip(".")
    t = {"zw": "zw", "zwol": "zw", "np": "np", "o.o": "oo", "oo": "oo"}.get(t, t)
    return re.sub(r"[.,]0+$", "", t)


def norm_krs(s: str) -> str:
    d = norm_pesel(s)
    return d.zfill(10) if d else s


def norm_iban(s: str) -> str:
    t = re.sub(r"[\s-]", "", norm_field_text(s)).upper()
    return "PL" + t if re.fullmatch(r"\d{26}", t) else t


def norm_postal_code(s: str) -> str:
    d = norm_pesel(s)
    return f"{d[:2]}-{d[2:]}" if len(d) == 5 else norm_field_text(s)


def norm_case_ref(s: str) -> str:
    return re.sub(r"\s*([/.\-,])\s*", r"\1", norm_field_text(s).upper())


def norm_address(s: str) -> str:
    t = _STREET_PREFIX.sub("", norm_field_text(s).casefold())
    t = re.sub(r"^(lok\.?|lokal|m\.|nr)\s*", "", t)
    return re.sub(r"\s+", " ", t).strip(" ,")


def norm_legal_ref(s: str) -> str:
    t = norm_field_text(s).casefold()
    t = re.sub(r"§\s*", "§ ", t)
    # skrót tylko jako osobne słowo (z kropką albo przed spacją / cyfrą / końcem): „ustawy” to nie „ust. awy”
    t = re.sub(r"\b(art|ust|pkt|lit|poz|nr|dz\.u|kpa|k\.p\.a)(?:\.|(?=[\s\d]|$))\s*", lambda m: m.group(1) + ". ", t)
    t = re.sub(r"\bkpa\.|\bk\.p\.a\.", "k.p.a.", t)
    return re.sub(r"(?<=\d)\.$", "", re.sub(r"\s+", " ", t).strip())


def _none_safe(f):
    return lambda v: None if v is None or (isinstance(v, str) and not v.strip()) else f(str(v))


# klucz = x-field-type ze schematów KIE (20 typów); enum / bool / int porównywane dosłownie
NORM = {k: _none_safe(f) for k, f in {
    "text": norm_field_text, "name": norm_name, "date": norm_date, "amount": norm_amount, "quantity": norm_quantity,
    "currency": norm_currency, "vat_rate": norm_vat_rate, "nip": norm_nip, "vat_eu": norm_case_ref, "pesel": norm_pesel,
    "regon": norm_pesel, "krs": norm_krs, "iban": norm_iban, "postal_code": norm_postal_code, "case_ref": norm_case_ref,
    "address": norm_address, "legal_ref": norm_legal_ref}.items()}
NORM.update({"enum": lambda v: v, "bool": lambda v: v, "int": lambda v: v})


def valid_pesel(d: str) -> bool:
    if not re.fullmatch(r"\d{11}", d):
        return False
    w = (1, 3, 7, 9, 1, 3, 7, 9, 1, 3)
    return (10 - sum(int(c) * k for c, k in zip(d, w)) % 10) % 10 == int(d[10])


def levenshtein(a, b) -> int:
    """Odległość edycyjna napisów albo list tokenów (rapidfuzz; zgodność z wersją w czystym Pythonie: test_normalize_pl).
    Czysty Python zajmował 95 % czasu TEDS na tabelach OOD (koszt zmiany nazwy komórki w APTED)."""
    return Levenshtein.distance(a, b)


def cer_corpus(hyps, refs) -> float:
    """CER korpusowy po norm_text: suma edycji / suma długości referencji, clip do [0, 1] (reguła do wyniku łącznego)."""
    assert len(hyps) == len(refs)
    e = n = 0
    for h, r in zip(hyps, refs):
        h, r = norm_text(h), norm_text(r)
        e += levenshtein(h, r)
        n += len(r)
    return min(1.0, e / n) if n else 0.0


_PUNCT = re.compile(r"([.,;:!?()\[\]\"'])")


def _words(s):
    return _PUNCT.sub(r" \1 ", norm_text(s)).split()


def wer_corpus(hyps, refs) -> float:
    """WER korpusowy po norm_text, interpunkcja odklejona od słów, wielkość liter zachowana; clip do [0, 1]."""
    assert len(hyps) == len(refs)
    e = n = 0
    for h, r in zip(hyps, refs):
        hw, rw = _words(h), _words(r)
        e += levenshtein(hw, rw)
        n += len(rw)
    return min(1.0, e / n) if n else 0.0
