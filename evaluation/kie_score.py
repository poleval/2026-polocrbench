"""KIE-F1 PolOCRBench według schematów JSON (licencja Apache-2.0).

Jedyny scorer KIE. Schematy
(`x-field-type`, `x-match`) są w katalogu schematów wydania (`schemas/`); reguły normalizacji = `normalize_pl.NORM`.

Spłaszczenie wg schematu: liść z `x-field-type` → (typ, wartość po normalizacji); tablice wg `x-match`:
klucz pola (np. `line_no` / `role` / `vat_rate`): pozycje parowane po kluczu, kolejność bez znaczenia; `order`: po indeksie;
`set`: zbiór wartości; `key`: słownik pól formularza (typ ze słownika szablonu).
F1 na parach ścieżka → wartość: ref ≠ null i pred zgodne z ref → TP; ref ≠ null i pred niezgodne → FN (+ FP, gdy pred ≠ null);
ref == null i pred ≠ null → FP. Zły `doc_type` w predykcji → wszystkie pola ref = FN. Wynik per typ pola.
Zgodne = równe po NORM; dla typów text / name / legal_ref z referencją > 40 znaków po NORM także znormalizowana odległość
edycyjna ≤ 0,1 przy identycznym ciągu cyfr (literówka w słowie przechodzi, zła liczba nie); amount_in_words zawsze
dokładnie (literówka nie może kosztować więcej niż brak pola, a liczba słownie omija bezpiecznik cyfr).
Elementy zbiorów (x-match set, np. legal_basis) bez dokładnej pary: parowanie węgierskie po tej samej regule
, więc zamieniona kolejność i literówka w nazwie ustawy = TP, inny numer artykułu = FN + FP.
"""
import json
import os
import re
from functools import lru_cache

from normalize_pl import NORM, levenshtein

DLUGIE_TYPY = ("text", "name", "legal_ref")
DLUGIE_MIN = 40
DLUGIE_PROG = 0.1
ZAWSZE_DOKLADNIE = frozenset({"amount_in_words"})
_NIE_CYFRA = re.compile(r"\D")


@lru_cache(maxsize=4096)
def _cyfry(s):
    return _NIE_CYFRA.sub("", s)


def odleglosc(path, ft, r, q):
    """Znormalizowana odległość edycyjna, gdy para może być zgodna progowo (typ, długość, cyfry, różnica długości),
    inaczej None. Liczona raz na parę (zgodne() i parowanie zbiorów)."""
    if (ft not in DLUGIE_TYPY or not isinstance(r, str) or not isinstance(q, str) or len(r) <= DLUGIE_MIN
            or r.startswith("\x00") or q.startswith("\x00") or path.rsplit(".", 1)[-1] in ZAWSZE_DOKLADNIE):
        return None
    if _cyfry(r) != _cyfry(q):
        return None
    n = max(len(q), len(r))
    if abs(len(q) - len(r)) > DLUGIE_PROG * n:                     # odległość ≥ różnica długości: bez liczenia
        return None
    return levenshtein(q, r) / n


def zgodne(path, ft, r, q):
    """Czy predykcja q liścia o ścieżce path i typie ft zalicza się jako referencja r (obie po NORM)."""
    if q == r:
        return True
    d = odleglosc(path, ft, r, q)
    return d is not None and d <= DLUGIE_PROG


class Schemas:
    def __init__(self, d):
        self.d, self.cache = d, {}

    def file(self, f):
        if f not in self.cache:
            self.cache[f] = json.load(open(os.path.join(self.d, f), encoding="utf-8"))
        return self.cache[f]

    def resolve(self, node, base):
        while "$ref" in node:
            f, _, frag = node["$ref"].partition("#")
            f = f or base
            tgt = self.file(f)
            for k in frag.strip("/").split("/") if frag else []:
                tgt = tgt[k]
            extra = {k: v for k, v in node.items() if k != "$ref"}
            node, base = {**tgt, **extra}, f
        return node, base


def load_forms(paths):
    """Słowniki szablonów formularzy (`<form_code>.fields.json`) → {form_code: {id pola: x-field-type}}: typy, których
    `flatten` używa dla kluczy "fields" formularza (checkboxy zostają z typem bool ze schematu). Ten sam kod w dwóch
    plikach z różnymi typami = błąd."""
    out = {}
    for p in sorted(paths):
        d = json.load(open(p, encoding="utf-8"))
        types = {k: v.get("x-field-type", "text") for k, v in d.get("fields", {}).items()}
        if d["form_code"] in out and out[d["form_code"]] != types:
            raise ValueError(f"formularz {d['form_code']}: dwa słowniki z różnymi typami pól ({p})")
        out[d["form_code"]] = types
    return out


def form_types(forms, ref):
    """Typy pól szablonu formularza z referencji; None dla innych typów dokumentu i nieznanego kodu."""
    if not forms or not isinstance(ref, dict) or ref.get("doc_type") != "form":
        return None
    return forms.get(ref.get("form_code"))


def _leaf(ft, val):
    """Wartość liścia: napis → NORM; liczba → NORM(str); inny typ (dict / lista / bool) z predykcji → napis JSON bez
    normalizacji (zawsze ≠ referencji, więc liczy się jako zła wartość, a nie wywraca oceny)."""
    if val is None:
        return None
    if isinstance(val, str):
        return NORM[ft](val)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return NORM[ft](str(val))
    return "\x00" + json.dumps(val, ensure_ascii=False, sort_keys=True)


def flatten(sch, node, base, val, path, out, forms=None):
    node, base = sch.resolve(node, base)
    if "x-field-type" in node and node.get("type") not in ("object", ["object", "null"]):
        ft = node["x-field-type"]
        out[path] = (ft, _leaf(ft, val))
        return
    if "const" in node:
        return
    match = node.get("x-match")
    if match == "key":
        for k, v in (val if isinstance(val, dict) else {}).items():
            ft = (forms or {}).get(k, node.get("additionalProperties", {}).get("x-field-type", "text"))
            out[f"{path}.{k}"] = (ft, _leaf(ft, v))
        return
    if match is not None:
        items, ibase = sch.resolve(node["items"], base)
        lst = val if isinstance(val, list) else []
        if match == "set":
            ft = items["x-field-type"]
            for v in lst:
                lv = _leaf(ft, v)
                out[f"{path}[{lv}]"] = (ft, True, path, lv)
            return
        seen = {}
        for i, it in enumerate(lst):
            if match == "order" or not isinstance(it, dict) or it.get(match) is None:
                key = f"#{i}"
            else:
                kn, _ = sch.resolve(items["properties"][match], ibase)
                kv = _leaf(kn.get("x-field-type", "text"), it[match])
                seen[kv] = seen.get(kv, 0) + 1
                key = f"{kv}" if seen[kv] == 1 else f"{kv}#{seen[kv]}"
            flatten(sch, items, ibase, it, f"{path}[{key}]", out, forms)
        return
    for k, sub in node.get("properties", {}).items():
        v = val.get(k) if isinstance(val, dict) else None
        flatten(sch, sub, base, v, f"{path}.{k}" if path else k, out, forms)


def _pary_zbioru(path, ft, rs, qs, alt=None):
    """Liczba par element referencji ↔ element predykcji w zbiorze (x-match set) spośród elementów bez dokładnej pary:
    parowanie węgierskie, koszt = znormalizowana odległość (wariant z kartki = 0), para dozwolona tylko gdy zgodna
    progowo (próg + cyfry) albo predykcja = wariant elementu."""
    alt = alt or {}
    d = [[0.0 if q in alt.get(f"{path}[{r}]", ()) else odleglosc(path, ft, r, q) for q in qs] for r in rs]
    ok = [[x is not None and x <= DLUGIE_PROG for x in w] for w in d]
    if not any(map(any, ok)):
        return 0
    from scipy.optimize import linear_sum_assignment
    duzy = len(rs) + len(qs) + 1.0
    koszt = [[d[i][j] if ok[i][j] else duzy for j in range(len(qs))] for i in range(len(rs))]
    wi, wj = linear_sum_assignment(koszt)
    return sum(1 for i, j in zip(wi, wj) if ok[i][j])


def score(ref, pred, alt=None):
    """(tp, fp, fn), {typ: [tp, fp, fn]} dla spłaszczonych słowników ścieżka → (typ, wartość[, ścieżka zbioru, element]).
    alt: ścieżka → zbiór wariantów po NORM (formy z kartki, np. dopełniacz; liczone jak referencja).
    Elementy zbiorów bez dokładnej pary parowane potem progowo (_pary_zbioru), osobno w każdym zbiorze."""
    alt = alt or {}
    tp = fp = fn = 0
    per = {}
    luzne = {}
    for p in sorted(set(ref) | set(pred)):
        er, ep = ref.get(p), pred.get(p)
        ft = (er or ep)[0]
        r, q = er[1] if er else None, ep[1] if ep else None
        d = per.setdefault(ft, [0, 0, 0])
        if r is not None and q is not None and (zgodne(p, ft, r, q) or q in alt.get(p, ())):
            tp += 1
            d[0] += 1
        elif len(er or ep) == 4:                                   # element zbioru po jednej stronie
            g = luzne.setdefault(((er or ep)[2], ft), ([], []))
            (g[0] if er else g[1]).append((er or ep)[3])
        elif r is not None:
            fn += 1
            d[2] += 1
            if q is not None:
                fp += 1
                d[1] += 1
        elif q is not None:
            fp += 1
            d[1] += 1
    for (path, ft), (rs, qs) in sorted(luzne.items()):
        n = _pary_zbioru(path, ft, rs, qs, alt)
        d = per[ft]
        tp, fn, fp = tp + n, fn + len(rs) - n, fp + len(qs) - n
        d[0], d[2], d[1] = d[0] + n, d[2] + len(rs) - n, d[1] + len(qs) - n
    return (tp, fp, fn), per


def warianty(ref, R):
    """Pole referencji "_warianty": {wartość w referencji: [formy wydrukowane na stronie]} (nazwy
    w mianowniku, forma z kartki jako wariant) → {ścieżka: zbiór wariantów po NORM typu pola}. Klucz dopasowany po NORM
    do wartości liścia albo elementu zbioru. Brak pola = brak wariantów; zły kształt = STOP (to nasza referencja)."""
    w = ref.get("_warianty")
    if not w:
        return {}
    if not (isinstance(w, dict) and all(isinstance(k, str) and isinstance(v, list) and all(isinstance(x, str) for x in v)
                                        for k, v in w.items())):
        raise SystemExit("STOP: _warianty w referencji = {napis: [napisy]}")
    out = {}
    for p, e in R.items():
        ft, rv = e[0], (e[3] if len(e) == 4 else e[1])
        if isinstance(rv, str) and ft in NORM:
            s = {NORM[ft](x) for k, xs in w.items() if NORM[ft](k) == rv for x in xs}
            if s:
                out[p] = s
    return out


def f1(tp, fp, fn):
    return 0.0 if tp == 0 else 2 * tp / (2 * tp + fp + fn)


def pair(schema_dir, ref, pred, forms=None, sch=None):
    """Para referencja / predykcja jednego dokumentu → ((tp, fp, fn), per typ). pred nie-dict / zły JSON = pusty."""
    sch = sch or Schemas(schema_dir)
    if isinstance(pred, str):
        try:
            pred = json.loads(pred)
        except json.JSONDecodeError:
            pred = {}
    if not isinstance(pred, dict) or pred.get("doc_type") != ref["doc_type"]:
        pred = {"doc_type": ref["doc_type"]}
    root = f"{ref['doc_type']}.schema.json"
    R, P = {}, {}
    flatten(sch, sch.file(root), root, ref, "", R, forms)
    flatten(sch, sch.file(root), root, pred, "", P, forms)
    return score(R, P, warianty(ref, R))
