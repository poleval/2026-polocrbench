"""PolOCRBench: eksport kanonu wydania do układu AmuEval i powrót zgłoszenia (Apache-2.0).

Kanon (jedyne źródło): plan buildu wydania, data/<split>/metadata.jsonl + refs/<split>/<page_id>.json.
AmuEval to eksport z kanonu, nie druga konwencja; ocena zawsze idzie przez ocen_zgloszenie.py (te same miary).

eksport: kanon → KATALOG/{in.tsv, expected.tsv} + in-header.tsv / out-header.tsv:
  wiersz = (strona, podzadanie) w kolejności metadata.jsonl, podzadania strony w kolejności A, B, C;
  in.tsv: PageId<TAB>Subtask<TAB>DocType<TAB>Image (Image = data/<split>/<file_name>); expected.tsv tylko z jawnym
  --z-expected (domyślnie bez referencji, żeby zapomniana flaga nie publikowała Testu B): jedna kolumna,
  wartość JSON jak w ocen_zgloszenie (A: md, B: tabele złączone "\\n", C: kie). Split Testu B (nazwa bez „-” / „_”
  zawiera „testb”) = odmowa --z-expected zawsze; referencje B są tylko w repo zapory i ocenia je ocen_zgloszenie.py.
  Test A: --z-expected dopiero przy publikacji po fazie A. Wynik deterministyczny (sort_keys, \\n), SHA256SUMS w katalogu.
powrot: in.tsv + out.tsv (wiersz w wiersz) → katalog zgłoszenia out_A.tsv / out_B.tsv / out_C.tsv (page_id<TAB>JSON);
  liczba wierszy out.tsv ≠ in.tsv = błąd (rc 2); wiersz pusty albo null = brak wyjścia strony (strona pominięta).

Użycie: python eksport_amueval.py eksport --wydanie DIR --split test_a --cel DIR [--z-expected]
        python eksport_amueval.py powrot --in in.tsv --out out.tsv --zgloszenie DIR
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from ocen_zgloszenie import POLE, metadane

KOLUMNY_IN = ("PageId", "Subtask", "DocType", "Image")


def _wiersze(path):
    t = Path(path).read_text(encoding="utf-8")
    t = t[:-1] if t.endswith("\n") else t
    return t.split("\n") if t else []


def _pisz(path, rows):
    Path(path).write_text("".join(r + "\n" for r in rows), encoding="utf-8", newline="\n")


def czy_test_b(split):
    return "testb" in split.lower().replace("-", "").replace("_", "")


def eksport(wydanie, split, cel, z_expected=False):
    if z_expected and czy_test_b(split):
        raise SystemExit(f"STOP: split {split} = Test B, expected.tsv nie wychodzi poza repo zapory")
    cel = Path(cel)
    cel.mkdir(parents=True, exist_ok=False)
    meta = metadane(wydanie, split)
    ins, exp = [], []
    for m in meta:
        ref = json.loads((Path(wydanie) / "refs" / split / f"{m['page_id']}.json").read_text(encoding="utf-8"))
        obraz = "/".join(x for x in ("data", split, m["_katalog"], m.get("file_name", m["page_id"])) if x)
        for s in sorted(m["subtasks"]):
            v = ref[POLE[s]]
            ins.append("\t".join([m["page_id"], s, (m.get("doc_type") or "") if s == "C" else "", obraz]))
            exp.append(json.dumps("\n".join(v) if s == "B" else v, ensure_ascii=False, sort_keys=True))
    _pisz(cel / "in.tsv", ins)
    if z_expected:
        _pisz(cel / "expected.tsv", exp)
    _pisz(cel / "in-header.tsv", ["\t".join(KOLUMNY_IN)])
    _pisz(cel / "out-header.tsv", ["Output"])
    pliki = sorted(p for p in cel.iterdir() if p.is_file())
    _pisz(cel / "SHA256SUMS", [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in pliki])
    return len(ins)


def powrot(in_path, out_path, zgloszenie):
    ins = [w.split("\t") for w in _wiersze(in_path)]
    outs = _wiersze(out_path)
    if len(outs) != len(ins):
        print(f"out.tsv ma {len(outs)} wierszy, in.tsv {len(ins)}: wiersz w wiersz, puste wiersze dla stron bez wyjścia",
              file=sys.stderr)
        raise SystemExit(2)
    z = Path(zgloszenie)
    z.mkdir(parents=True, exist_ok=False)
    po = {}
    for (pid, sub, *_), v in zip(ins, outs):
        if v.strip() and v.strip() != "null":
            po.setdefault(sub, []).append(f"{pid}\t{v}")
    for sub, rows in po.items():
        _pisz(z / f"out_{sub}.tsv", rows)
    return sorted(po)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    e = sp.add_parser("eksport")
    e.add_argument("--wydanie", required=True)
    e.add_argument("--split", required=True)
    e.add_argument("--cel", required=True)
    e.add_argument("--z-expected", action="store_true")
    p = sp.add_parser("powrot")
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--zgloszenie", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "eksport":
        print(json.dumps({"wierszy": eksport(a.wydanie, a.split, a.cel, a.z_expected)}))
    else:
        print(json.dumps({"podzadania": powrot(a.inp, a.out, a.zgloszenie)}))


if __name__ == "__main__":
    main()
