"""PolOCRBench: skrypt oceny (licencja Apache-2.0).

Format (propozycja, do uzgodnienia z organizatorami pod AmuEval): TSV bez nagłówka, wiersz = `page_id<TAB>wartość_JSON`.
  A: wartość = napis (Markdown strony).   B: napis HTML z jedną lub wieloma <table>.
  C: wartość = dokument KIE w formacie schematów KIE (z `doc_type`); --schema = katalog schematów JSON
     (`schemas/` wydania), scorer `kie_score.py` (x-field-type / x-match); --forms = katalog słowników szablonów
     formularzy (`<form_code>.fields.json`): typy pól formularza (data, kwota, PESEL…) według słownika szablonu
     z referencji.
Łączenie po page_id (kolejność wierszy bez znaczenia); strona bez wiersza w out = puste wyjście; page_id spoza
expected → błąd (rc 2). Wynik: JSON na stdout, sort_keys, 6 miejsc, nagłówek pochodzenia (sha modułów, expected,
out i manifestu).
CI 95%: bootstrap po stronach (B = 1000, ziarno stałe); ta sama próba stron dla wszystkich metryk.
A: wynik główny = 1 − CER na tekście bez znaczników (cer_ext.plain_text: Markdown / HTML / DocTags zdjęte symetrycznie,
wzory LaTeX znormalizowane; numery i myślniki z druku zostają), bo strukturę liczy osobno md_struct, a znaczniki
w CER karałyby ją drugi raz (PolOCRBench). WER na tym samym tekście. CER pełnego wyjścia ze
znacznikami zostaje w ext (cer_full_markup).
A dodatkowo (`cer_ext.py`, karta benchy OCR v0.1): CER na diakrytykach, fałszywe diakrytyki,
CER dopasowanych linii, znaki linii bez pary, CER bez kolejności; każda z CI z tej samej próby stron.
--manifest: TSV `page_id<TAB>warstwa` (bez JSON), musi pokrywać dokładnie strony expected; wynik i CI per warstwa.

Użycie: python polocr_eval.py --subtask A|B|C --expected expected.tsv --out out.tsv [--schema KATALOG_SCHEMATÓW]
                              [--forms KATALOG_SŁOWNIKÓW] [--manifest manifest.tsv]
"""
import argparse
import hashlib
import json
import random
import sys
from importlib.metadata import version
from pathlib import Path

import numpy as np

import cer_ext
from kie_score import Schemas, f1, form_types, load_forms, pair
from md_struct import md_struct_score
from normalize_pl import NORM_VERSION, norm_text, wer_corpus
from teds import split_tables, teds_page

HERE = Path(__file__).resolve().parent
MODULES = ("polocr_eval.py", "normalize_pl.py", "teds.py", "kie_score.py", "md_struct.py", "cer_ext.py")
DEPS = ("apted", "lxml", "scipy", "numpy", "rapidfuzz")
N_BOOT, SEED = 1000, 20261013


def sha8(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:8]


def read_tsv(path):
    rows = {}
    for ln, line in enumerate(Path(path).read_text(encoding="utf-8").split("\n"), 1):   # nie splitlines: U+2028 itp.
        if not line.strip():
            continue
        pid, sep, val = line.partition("\t")
        if not sep:
            raise SystemExit(f"{path}:{ln}: brak tabulatora")
        if pid in rows:
            raise SystemExit(f"{path}:{ln}: powtórzony page_id {pid}")
        try:
            rows[pid] = json.loads(val)
        except json.JSONDecodeError:
            rows[pid] = val          # niepoprawny JSON w out: dla C = puste wyjście (kie_counts), dla A/B = surowy tekst
    return rows


def read_manifest(path, exp):
    """page_id → warstwa; strony manifestu muszą być dokładnie stronami expected (inaczej rc 2)."""
    lay = {}
    for ln, line in enumerate(Path(path).read_text(encoding="utf-8").split("\n"), 1):
        if not line.strip():
            continue
        pid, sep, name = line.partition("\t")
        if not sep or not name.strip() or pid in lay:
            print(f"{path}:{ln}: zły wiersz manifestu", file=sys.stderr)
            raise SystemExit(2)
        lay[pid] = name.strip()
    if set(lay) != set(exp):
        print(f"manifest ≠ expected: brak {sorted(set(exp) - set(lay))[:5]}, nadmiar {sorted(set(lay) - set(exp))[:5]}",
              file=sys.stderr)
        raise SystemExit(2)
    return lay


def _txt(o):
    return o if isinstance(o, str) else ""


def missing(subtask, got, pid):
    """Strona bez wyjścia: brak wiersza albo (A / B) wartość JSON nie-napis (liczba, null), liczona jako puste wyjście."""
    return pid not in got or (subtask in "AB" and not isinstance(got[pid], str))


def per_page(subtask, exp, out, schemas, pids, forms=None):
    """Statystyki per strona, z których metryka korpusowa składa się addytywnie (pod bootstrap)."""
    stats = []
    for pid in pids:
        e, o = exp[pid], out.get(pid, "")
        if subtask == "A":
            h, r = cer_ext.score_text(_txt(o)), cer_ext.score_text(e)
            stats.append((cer_ext.distance(h, r), len(r)))
        elif subtask == "B":
            stats.append(teds_page(split_tables(_txt(o)), split_tables(e)))
        else:
            stats.append(pair(None, e, o if o != "" else {}, forms=form_types(forms, e), sch=schemas))
    return stats


def metric(subtask, stats):
    if subtask == "A":
        n = sum(s[1] for s in stats)
        return 1.0 - (min(1.0, sum(s[0] for s in stats) / n) if n else 0.0)    # 1 − CER (clip)
    if subtask == "B":
        return sum(stats) / len(stats)
    tp = sum(s[0][0] for s in stats)
    fp = sum(s[0][1] for s in stats)
    fn = sum(s[0][2] for s in stats)
    return f1(tp, fp, fn) if (tp + fp + fn) else 1.0


def draws(k, groups=None):
    """Indeksy stron dla N_BOOT losowań (bez bloków ta sama sekwencja co wcześniejsza wersja: ziarno, randrange(k) × k).
    groups = lista list indeksów stron: losujemy bloki ze zwracaniem, strony bloku wchodzą w całości."""
    rng = random.Random(SEED)
    if not groups:
        return [[rng.randrange(k) for _ in range(k)] for _ in range(N_BOOT)]
    g = len(groups)
    return [[i for _ in range(g) for i in groups[rng.randrange(g)]] for _ in range(N_BOOT)]


def ci(vals):
    """Percentyle 2,5 / 97,5 (indeksy jak w v0.2); None-y (pusty mianownik w losowaniu) pomijane."""
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return None
    return [round(vals[int(0.025 * len(vals))], 6), round(vals[int(0.975 * len(vals)) - 1], 6)]


def a_ext(exp, got, pids, idx):
    """Miary cer_ext z CI (te same losowania stron co wynik główny; sumy liczników per losowanie = krotności @ liczniki)."""
    pc = [cer_ext.page_counts(_txt(got.get(p, "")), exp[p]) for p in pids]
    point = cer_ext.metrics(cer_ext.sum_counts(pc))
    mat = np.array([[c[k] for k in cer_ext.KEYS] for c in pc], dtype=np.int64)
    w = np.zeros((len(idx), len(pids)), dtype=np.int64)
    for b, d in enumerate(idx):
        np.add.at(w[b], d, 1)
    boot = [cer_ext.metrics(dict(zip(cer_ext.KEYS, map(int, row)))) for row in w @ mat]
    return {name: {"value": None if v is None else round(v, 6), "ci95": ci(m[name] for m in boot)}
            for name, v in point.items()}


# Typy pól identyfikatorów ): w C syntetyczne z przestrzeni nieprzydzielonej (PESEL z miesiącem 13–20,
# NIP z urzędem 000, NRB z bankiem 00000000, KRS 0099999999), ocena = dokładne przepisanie; F1 osobno, kolumna opisowa.
TYPY_IDENTYFIKATOROW = frozenset({"pesel", "nip", "regon", "krs", "iban", "vat_eu"})


def aux(subtask, exp, got, schemas, forms=None):
    """Metryki pomocnicze (bez CI): A → WER, struktura Markdown; B → TEDS-struct; C → F1 per reguła (typ pola) oraz
    F1 identyfikatorów i reszty pól (liczniki zsumowane w grupie)."""
    pids = sorted(exp)
    txt = [_txt(got.get(p, "")) for p in pids]
    if subtask == "A":
        return {"wer": round(wer_corpus([cer_ext.plain_text(h) for h in txt], [cer_ext.plain_text(exp[p]) for p in pids]), 6),
                "md_struct": round(sum(md_struct_score(h, exp[p]) for h, p in zip(txt, pids)) / len(pids), 6)}
    if subtask == "B":
        s = sum(teds_page(split_tables(h), split_tables(exp[p]), structure_only=True) for h, p in zip(txt, pids))
        return {"teds_struct": round(s / len(pids), 6)}
    per = {}
    for (_, by_type) in per_page(subtask, exp, got, schemas, pids, forms):
        for k, (a, b, c) in by_type.items():
            t = per.setdefault(k, [0, 0, 0])
            t[0], t[1], t[2] = t[0] + a, t[1] + b, t[2] + c
    grupy = {"identyfikatory": [0, 0, 0], "reszta": [0, 0, 0]}
    for k, v in per.items():
        g = grupy["identyfikatory" if k in TYPY_IDENTYFIKATOROW else "reszta"]
        g[0], g[1], g[2] = g[0] + v[0], g[1] + v[1], g[2] + v[2]
    return {"per_type_f1": {k: round(f1(*v) if sum(v) else 1.0, 6) for k, v in sorted(per.items())},
            **{f"f1_{n}": (round(f1(*v), 6) if sum(v) else None) for n, v in grupy.items()}}


def block(subtask, exp, got, schemas, pids, blk=None, forms=None):
    """Wynik główny + CI (+ rozszerzenia A) dla podzbioru stron; blk = page_id → blok (bootstrap po blokach)."""
    stats = per_page(subtask, exp, got, schemas, pids, forms)
    groups = None
    if blk:
        names = sorted({blk[p] for p in pids})
        groups = [[i for i, p in enumerate(pids) if blk[p] == b] for b in names]
    idx = draws(len(stats), groups)
    r = {"pages": len(stats), "missing_pages": sum(missing(subtask, got, p) for p in pids),
         "score": round(metric(subtask, stats), 6),
         "ci95": ci(metric(subtask, [stats[i] for i in d]) for d in idx)}
    if subtask == "A":
        r["ext"] = a_ext(exp, got, pids, idx)
    return r


def evaluate(subtask, expected, out, schema=None, manifest=None, bloki=None, forms=None):
    """forms: katalog słowników `<form_code>.fields.json` albo lista ich ścieżek (formularze w C)."""
    form_files = sorted(Path(forms).glob("*.fields.json")) if isinstance(forms, (str, Path)) else sorted(forms or [])
    form_map = load_forms(form_files)
    exp, got = read_tsv(expected), read_tsv(out)
    extra = sorted(set(got) - set(exp))
    if extra:
        print(f"page_id spoza expected: {extra[:5]}", file=sys.stderr)
        raise SystemExit(2)
    lay = read_manifest(manifest, exp) if manifest else None
    blk = read_manifest(bloki, exp) if bloki else None
    schemas = Schemas(schema) if schema else None
    pids = sorted(exp)
    res = {
        "provenance": {"modules": {m: sha8(HERE / m) for m in MODULES}, "norm_version": NORM_VERSION,
                       "line_max": cer_ext.LINE_MAX,
                       "expected_sha8": sha8(expected), "out_sha8": sha8(out),
                       "deps": {d: version(d) for d in DEPS},
                       "bootstrap": {"n": N_BOOT, "seed": SEED, "jednostka": "blok" if blk else "strona",
                                     **({"bloki_sha8": sha8(bloki), "bloki_n": len(set(blk.values()))} if blk else {})},
                       **({"manifest_sha8": sha8(manifest)} if manifest else {}),
                       **({"schemas_sha8": {f.name: sha8(f) for f in sorted(Path(schema).glob("*.json"))}}
                          if schema else {}),
                       **({"forms_sha8": {Path(f).name: sha8(f) for f in form_files}} if form_files else {})},
        "subtask": subtask, "metric": {"A": "1-CER", "B": "TEDS", "C": "F1"}[subtask],
        **block(subtask, exp, got, schemas, pids, blk, form_map),
        "aux": aux(subtask, exp, got, schemas, form_map),
    }
    if lay:
        res["layers"] = {name: block(subtask, exp, got, schemas, [p for p in pids if lay[p] == name], blk, form_map)
                         for name in sorted(set(lay.values()))}
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--subtask", required=True, choices="ABC")
    ap.add_argument("--expected", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--schema")
    ap.add_argument("--forms", help="katalog słowników szablonów formularzy <form_code>.fields.json (C)")
    ap.add_argument("--manifest")
    ap.add_argument("--bloki", help="TSV page_id<TAB>blok; bootstrap losuje bloki (np. utwór), nie wiersze")
    a = ap.parse_args(argv)
    if a.subtask == "C" and not a.schema:
        ap.error("C wymaga --schema")
    print(json.dumps(evaluate(a.subtask, a.expected, a.out, a.schema, a.manifest, a.bloki, a.forms),
                     ensure_ascii=False, sort_keys=True, indent=1))


if __name__ == "__main__":
    main()
