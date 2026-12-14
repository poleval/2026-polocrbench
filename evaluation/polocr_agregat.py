"""Wynik łączny PolOCRBench wg README organizatorów (poleval/2026-polocrbench, sekcja Evaluation): średnia
znormalizowanych wyników podzadań 1 − CER (A), TEDS (B), F1 (C) (Apache-2.0).

Wejście: wydruki JSON polocr_eval.py dla podzadań, które zgłoszenie obejmuje (każdy podany najwyżej raz).
Wyjście: JSON z wynikami podzadań (score = wartość już znormalizowana przez polocr_eval: 1 − CER / TEDS / F1),
średnią z podanych podzadań i flagą „czesciowe”, gdy brakuje któregoś z A / B / C. README zostawia zasady zgłoszeń
częściowych organizatorom, więc skrypt NIE uzupełnia brakujących zerem; podaje też średnią z brakami liczonymi jako 0,
żeby decyzja organizatorów była jednym polem, a nie przeliczeniem.

Użycie: python polocr_agregat.py wynik_A.json [wynik_B.json] [wynik_C.json]
"""
import json
import sys
from pathlib import Path

PODZADANIA = ("A", "B", "C")


def agreguj(wyniki):
    po = {}
    for w in wyniki:
        s = w["subtask"]
        if s in po:
            raise SystemExit(f"STOP: podzadanie {s} podane dwa razy")
        po[s] = w
    if not po:
        raise SystemExit("STOP: brak wyników")
    scores = {s: po[s]["score"] for s in PODZADANIA if s in po}
    brak = [s for s in PODZADANIA if s not in po]
    return {
        "podzadania": {s: {"metric": po[s]["metric"], "score": po[s]["score"], "ci95": po[s].get("ci95"),
                           "expected_sha8": po[s]["provenance"]["expected_sha8"], "out_sha8": po[s]["provenance"].get("out_sha8")}
                       for s in scores},
        "srednia_zgloszonych": round(sum(scores.values()) / len(scores), 6),
        "srednia_braki_jako_0": round(sum(scores.values()) / len(PODZADANIA), 6),
        "czesciowe": bool(brak), "brakujace": brak,
    }


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        raise SystemExit(__doc__)
    wyniki = [json.loads(Path(p).read_text(encoding="utf-8")) for p in argv]
    print(json.dumps(agreguj(wyniki), ensure_ascii=False, sort_keys=True, indent=1))


if __name__ == "__main__":
    main()
