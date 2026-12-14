"""Samokontrola formatu out_C.tsv dla formularzy PolOCRBench (Test B). Nie zna referencji, sprawdza tylko format.

Użycie (z katalogu głównego repozytorium): python data/test_b/sprawdz_out_c.py out_C.tsv data/test_b
"""
import glob
import json
import os
import sys

TOP = {"doc_type", "form_code", "form_title", "form_version", "filled_by_hand", "fields", "checkboxes",
       "signature_present", "date_signed"}


def main(out_path, split_dir):
    forms, slowniki = set(), {}
    for meta in glob.glob(os.path.join(split_dir, "**", "metadata.jsonl"), recursive=True):
        with open(meta, encoding="utf-8") as f:
            for line in f:
                m = json.loads(line)
                if m.get("doc_type") == "form":
                    forms.add(m["page_id"])
    for p in glob.glob(os.path.join(split_dir, "**", "forms", "*.fields.json"), recursive=True):
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        slowniki[d["form_code"]] = d
    bledy, widziane = [], set()
    with open(out_path, encoding="utf-8-sig") as f:  # -sig: plik z BOM (Notatnik) nie gubi pierwszego page_id
        for line in f:
            pid, _, val = line.rstrip("\n").partition("\t")
            if pid not in forms:
                continue
            widziane.add(pid)
            try:
                o = json.loads(val)
            except json.JSONDecodeError as e:
                bledy.append(f"{pid}: zły JSON ({e})")
                continue
            if not isinstance(o, dict):
                bledy.append(f"{pid}: wartość nie jest obiektem JSON")
                continue
            if o.get("doc_type") != "form":
                bledy.append(f"{pid}: doc_type={o.get('doc_type')!r}, ma być \"form\" (inaczej cała strona = FN)")
            extra = set(o) - TOP
            if extra:
                bledy.append(f"{pid}: klucze na najwyższym poziomie spoza schematu (niewidoczne dla oceny): {sorted(extra)}")
            d = slowniki.get(o.get("form_code"))
            if d is None:
                bledy.append(f"{pid}: form_code={o.get('form_code')!r} nie ma słownika; dostępne: {sorted(slowniki)}")
                continue
            for sekcja in ("fields", "checkboxes"):
                v = o.get(sekcja)
                if v is None:
                    continue
                if not isinstance(v, dict):
                    bledy.append(f"{pid}: {sekcja} musi być obiektem")
                    continue
                zle = sorted(set(v) - set(d.get(sekcja, {})))
                if zle:
                    bledy.append(f"{pid}: {sekcja}: klucze spoza słownika {o['form_code']}: {zle}")
            cb = o.get("checkboxes") or {}
            for k, x in cb.items():
                if not isinstance(x, bool):
                    bledy.append(f"{pid}: checkboxes.{k}={x!r}; ma być true albo false (boolean JSON, nie napis ani null)")
            brak_cb = sorted(set(d.get("checkboxes", {})) - set(cb))
            if brak_cb:
                bledy.append(f"{pid}: brak checkboxów ze słownika (niezaznaczony wpisz jako false, pominięty = FN): {brak_cb}")
            for k, x in (o.get("fields") or {}).items():
                if isinstance(x, (dict, list, bool)):
                    bledy.append(f"{pid}: fields.{k}={x!r}; ma być napis, liczba albo null")
    braki = sorted(forms - widziane)
    for b in bledy:
        print("BŁĄD", b)
    print(f"stron formularzy: {len(forms)}, w pliku: {len(widziane)}, brakuje: {len(braki)}, błędów: {len(bledy)}")
    return 1 if bledy or braki else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2]))
