"""PolOCRBench: ocena całego zgłoszenia na wydaniu w układzie buildu (Apache-2.0). Jedno polecenie od
katalogu zgłoszenia do wyniku łącznego; miary i reguły bez zmian: polocr_eval.py (A / B / C) + polocr_agregat.py.

Wydanie (plan buildu): data/<split>/metadata.jsonl (page_id, subtasks,
doc_type, …) i refs/<split>/<page_id>.json = {"md": …, "tables_html": [...], "kie": {...}} wg podzadań strony.
Słowniki szablonów formularzy: data/<split>/**/forms/<form_code>.fields.json (typy pól formularzy w C).
Expected per podzadanie: A = md, B = tabele strony złączone w jeden HTML (kolejność z refs; teds_page paruje tabele
węgierską metodą, więc kolejność nie wpływa na wynik), C = kie.
Zgłoszenie (format z 13.10, łączenie po page_id): katalog z out_A.tsv / out_B.tsv / out_C.tsv, wiersz
page_id<TAB>wartość JSON (A: napis Markdown, B: napis HTML, C: obiekt KIE). Brak pliku = podzadanie niezgłoszone;
brak strony w pliku = puste wyjście tej strony; page_id spoza podzadania = błąd (rc 2, jak polocr_eval).
Wynik: JSON (per podzadanie jak polocr_eval, łącznie jak polocr_agregat: srednia_zgloszonych, srednia_braki_jako_0,
czesciowe) na stdout.
Limity wejścia (przed oceną, bo dopasowanie bloków A i TEDS rosną z długością): plik out_X.tsv
> 50 MB = podzadanie odrzucone (liczone jak niezgłoszone); wiersz strony dłuższy niż 4 × najdłuższa referencja
podzadania (znaki JSON, min. 4000) albo z więcej niż 4 × najwięcej linii referencji (min. 200) = strona odrzucona,
czyli puste wyjście (CER 1 / TEDS 0 / F1 0). Odrzucenia z powodem w polu "odrzucone" wyniku.

Użycie: python ocen_zgloszenie.py --wydanie DIR --split test_a --zgloszenie DIR --schema DIR_SCHEMATÓW_KIE
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import polocr_agregat
import polocr_eval as pe

POLE = {"A": "md", "B": "tables_html", "C": "kie"}
LIMIT_PLIKU = 50 * 2 ** 20


def _przytnij(o, d, cel):
    """Kopia out_X.tsv bez stron ponad limit → (ścieżka albo None, gdy plik odrzucony, {page_id: powód})."""
    if o.stat().st_size > LIMIT_PLIKU:
        return None, {"*": f"plik {o.stat().st_size} B > {LIMIT_PLIKU} B"}
    ref = [json.dumps(v, ensure_ascii=False) for v in d.values()]
    max_zn = max(4000, 4 * max(map(len, ref)))
    max_lin = max(200, 4 * max(r.count("\\n") + 1 for r in ref))
    zostaw, odrz = [], {}
    for ln in o.read_text(encoding="utf-8").split("\n"):
        pid, _, v = ln.partition("\t")
        if len(v) > max_zn:
            odrz[pid] = f"{len(v)} znaków > {max_zn}"
        elif v.count("\\n") + 1 > max_lin:
            odrz[pid] = f"{v.count(chr(92) + 'n') + 1} linii > {max_lin}"
        else:
            zostaw.append(ln)
    cel.write_text("\n".join(zostaw), encoding="utf-8", newline="\n")
    return cel, odrz


def metadane(wydanie, split):
    """Wiersze wszystkich metadata.jsonl splitu: data/<split>/metadata.jsonl i podkatalogi partii (np. data/train/c_v1/;
    partie nie nadpisują sobie metadanych): najpierw plik w korzeniu splitu, potem partie w porządku ścieżek;
    pole _katalog = katalog pliku względem data/<split> (file_name jest względem niego, jak w imagefolder). Ten sam
    page_id w dwóch wierszach = STOP."""
    root = Path(wydanie) / "data" / split
    meta, widziane = [], set()
    for f in sorted(root.rglob("metadata.jsonl"), key=lambda p: (len(p.relative_to(root).parts), p.relative_to(root).as_posix())):
        kat = f.parent.relative_to(root).as_posix()
        for ln in f.read_text(encoding="utf-8").split("\n"):
            if ln.strip():
                m = json.loads(ln)
                if m["page_id"] in widziane:
                    raise SystemExit(f"STOP: page_id {m['page_id']} w dwóch wierszach metadanych splitu {split}")
                widziane.add(m["page_id"])
                meta.append(dict(m, _katalog="" if kat == "." else kat))
    if not meta:
        raise SystemExit(f"STOP: brak metadata.jsonl w {root}")
    return meta


def expected_z_wydania(wydanie, split):
    """{podzadanie: {page_id: wartość}} z metadanych splitu i refs/ (STOP, gdy strona podzadania nie ma referencji)."""
    meta = metadane(wydanie, split)
    out = {s: {} for s in POLE}
    for m in meta:
        ref = json.loads((Path(wydanie) / "refs" / split / f"{m['page_id']}.json").read_text(encoding="utf-8"))
        for s in m["subtasks"]:
            if POLE[s] not in ref:
                raise SystemExit(f"STOP: {m['page_id']} ma podzadanie {s}, a refs bez pola {POLE[s]}")
            v = ref[POLE[s]]
            out[s][m["page_id"]] = "\n".join(v) if s == "B" else v
    return {s: d for s, d in out.items() if d}


def ocen(wydanie, split, zgloszenie, schema=None):
    exp = expected_z_wydania(wydanie, split)
    wyniki, odrzucone = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        for s, d in exp.items():
            o = Path(zgloszenie) / f"out_{s}.tsv"
            if not o.exists():
                continue
            if s == "C" and not schema:
                raise SystemExit("C wymaga --schema")
            o, odrz = _przytnij(o, d, Path(tmp) / f"out_{s}.tsv")
            if odrz:
                odrzucone[s] = odrz
            if o is None:
                continue
            e = Path(tmp) / f"expected_{s}.tsv"
            e.write_text("".join(f"{p}\t{json.dumps(v, ensure_ascii=False)}\n" for p, v in sorted(d.items())),
                         encoding="utf-8", newline="\n")
            forms = sorted((Path(wydanie) / "data" / split).rglob("forms/*.fields.json")) if s == "C" else None
            wyniki.append(pe.evaluate(s, str(e), str(o), schema if s == "C" else None, forms=forms))
    if not wyniki:
        print(f"brak (przyjętych) out_A.tsv / out_B.tsv / out_C.tsv w {zgloszenie} dla podzadań splitu {sorted(exp)}; "
              f"odrzucone: {odrzucone}", file=sys.stderr)
        raise SystemExit(2)
    return {"split": split, "podzadania_splitu": sorted(exp), **polocr_agregat.agreguj(wyniki),
            "odrzucone": odrzucone, "szczegoly": {w["subtask"]: w for w in wyniki}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--wydanie", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--zgloszenie", required=True)
    ap.add_argument("--schema")
    a = ap.parse_args(argv)
    print(json.dumps(ocen(a.wydanie, a.split, a.zgloszenie, a.schema), ensure_ascii=False, sort_keys=True, indent=1))


if __name__ == "__main__":
    main()
