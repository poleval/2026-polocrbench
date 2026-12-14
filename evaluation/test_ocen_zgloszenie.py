"""Ocena zgłoszenia na układzie wydania (ocen_zgloszenie.py): expected z refs + metadata, reguła zgłoszeń częściowych,
tabele strony bez znaczenia kolejności, page_id spoza podzadania = błąd (oczekiwania zapisane przed testami)."""
import json
import os
from pathlib import Path

import pytest

import ocen_zgloszenie as oz

HERE = os.path.dirname(os.path.abspath(__file__))
SCH = os.path.join(HERE, "..", "schemas")
FAKTURA = json.load(open(os.path.join(HERE, "kie", "examples", "invoice_ref.json"), encoding="utf-8"))
T1 = "<table><tr><td>a</td><td>1</td></tr></table>"
T2 = "<table><tr><td>Suma</td></tr><tr><td>2</td></tr></table>"
STRONY = {"p1": (["A"], {"md": "# Tytuł\nZażółć gęślą jaźń."}),
          "p2": (["A", "B"], {"md": "Tabela poniżej.", "tables_html": [T1, T2]}),
          "p3": (["C"], {"kie": FAKTURA})}


def wydanie(tmp_path, strony=STRONY):
    d = tmp_path / "wyd"
    (d / "data" / "test_a").mkdir(parents=True)
    (d / "refs" / "test_a").mkdir(parents=True)
    (d / "data" / "test_a" / "metadata.jsonl").write_text(
        "".join(json.dumps({"page_id": p, "subtasks": s}) + "\n" for p, (s, _) in strony.items()), encoding="utf-8")
    for p, (_, r) in strony.items():
        (d / "refs" / "test_a" / f"{p}.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    return str(d)


def zgloszenie(tmp_path, pliki):
    z = tmp_path / "zgl"
    z.mkdir()
    for s, rows in pliki.items():
        (z / f"out_{s}.tsv").write_text("".join(f"{p}\t{json.dumps(v, ensure_ascii=False)}\n" for p, v in rows.items()),
                                        encoding="utf-8")
    return str(z)


def test_identity_submission_scores_one_everywhere_with_tables_in_any_order(tmp_path):
    z = zgloszenie(tmp_path, {"A": {"p1": STRONY["p1"][1]["md"], "p2": STRONY["p2"][1]["md"]},
                              "B": {"p2": T2 + "\n" + T1},                  # tabele strony w odwrotnej kolejności
                              "C": {"p3": FAKTURA}})
    r = oz.ocen(wydanie(tmp_path), "test_a", z, SCH)
    assert {s: r["podzadania"][s]["score"] for s in "ABC"} == {"A": 1.0, "B": 1.0, "C": 1.0} and not r["czesciowe"]


def test_missing_file_means_subtask_not_entered_and_both_means_reported(tmp_path):
    z = zgloszenie(tmp_path, {"A": {"p1": STRONY["p1"][1]["md"], "p2": STRONY["p2"][1]["md"]}})
    r = oz.ocen(wydanie(tmp_path), "test_a", z)
    assert r["czesciowe"] and r["brakujace"] == ["B", "C"]
    assert r["srednia_zgloszonych"] == 1.0 and r["srednia_braki_jako_0"] == round(1 / 3, 6)


def test_page_outside_subtask_is_an_error(tmp_path):
    z = zgloszenie(tmp_path, {"B": {"p1": T1}})                      # p1 nie ma podzadania B
    with pytest.raises(SystemExit) as e:
        oz.ocen(wydanie(tmp_path), "test_a", z)
    assert e.value.code == 2


def test_reference_without_field_for_declared_subtask_stops(tmp_path):
    zle = {"p1": (["A", "B"], {"md": "x"})}                           # B zadeklarowane, brak tables_html
    with pytest.raises(SystemExit, match="bez pola tables_html"):
        oz.ocen(wydanie(tmp_path, zle), "test_a", zgloszenie(tmp_path, {"A": {"p1": "x"}}))


def test_amueval_export_round_trip_scores_identically_to_canonical(tmp_path):
    import eksport_amueval as ea
    w = wydanie(tmp_path)
    pliki = {"A": {"p1": "# Tytul\nZazolc", "p2": "Tabela ponizej."}, "B": {"p2": T1}, "C": {"p3": FAKTURA}}
    kanon = oz.ocen(w, "test_a", zgloszenie(tmp_path, pliki), SCH)
    n = ea.eksport(w, "test_a", tmp_path / "amu")
    ins = (tmp_path / "amu" / "in.tsv").read_text(encoding="utf-8").split("\n")[:-1]
    assert n == len(ins) == 4 and [r.split("\t")[1] for r in ins] == ["A", "A", "B", "C"]
    out = [json.dumps(pliki[r.split("\t")[1]][r.split("\t")[0]], ensure_ascii=False) for r in ins]
    (tmp_path / "out.tsv").write_text("".join(o + "\n" for o in out), encoding="utf-8")
    ea.powrot(tmp_path / "amu" / "in.tsv", tmp_path / "out.tsv", tmp_path / "zgl2")
    przez_eksport = oz.ocen(w, "test_a", tmp_path / "zgl2", SCH)
    assert {s: przez_eksport["podzadania"][s]["score"] for s in "ABC"} == \
        {s: kanon["podzadania"][s]["score"] for s in "ABC"}
    assert przez_eksport["podzadania"]["A"]["score"] < 1.0                # nie tożsamość: przypadek z błędami


def test_form_fields_are_normalized_by_the_template_dictionary_of_the_split(tmp_path):
    """Formularz w partii splitu (data/<split>/<partia>/forms/): data z kartki DD.MM.RRRR = data referencji RRRR-MM-DD
    tylko z typem "date" ze słownika szablonu; bez słownika pole jest tekstem i liczy się jako zła wartość."""
    import shutil
    ref = json.load(open(os.path.join(HERE, "kie", "examples", "form_ref.json"), encoding="utf-8"))
    w = Path(wydanie(tmp_path, {"f1": (["C"], {"kie": ref})}))
    partia = w / "data" / "test_a" / "p12"
    (partia / "forms").mkdir(parents=True)
    (w / "data" / "test_a" / "metadata.jsonl").rename(partia / "metadata.jsonl")
    shutil.copy(os.path.join(HERE, "kie", "examples", "forms", "WNIOSEK-PRZYKLAD-1.fields.json"), partia / "forms")
    pred = json.loads(json.dumps(ref))
    pred["fields"]["application_date"] = "12.10.2026"
    pred["fields"]["applicant_postal_code"] = "30 - 001"
    z = zgloszenie(tmp_path, {"C": {"f1": pred}})
    ze_slownikiem = oz.ocen(str(w), "test_a", z, SCH)["szczegoly"]["C"]
    assert ze_slownikiem["score"] == 1.0 and "WNIOSEK-PRZYKLAD-1.fields.json" in ze_slownikiem["provenance"]["forms_sha8"]
    shutil.rmtree(partia / "forms")
    bez = oz.ocen(str(w), "test_a", z, SCH)["szczegoly"]["C"]
    assert bez["score"] < 1.0 and "forms_sha8" not in bez["provenance"]


def test_amueval_return_rejects_line_count_mismatch(tmp_path):
    import eksport_amueval as ea
    ea.eksport(wydanie(tmp_path), "test_a", tmp_path / "amu")
    (tmp_path / "out.tsv").write_text('"x"\n', encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        ea.powrot(tmp_path / "amu" / "in.tsv", tmp_path / "out.tsv", tmp_path / "z")
    assert e.value.code == 2


def test_amueval_export_writes_no_references_by_default_and_never_for_test_b(tmp_path):
    import eksport_amueval as ea
    w = wydanie(tmp_path)
    ea.eksport(w, "test_a", tmp_path / "bez")
    assert not (tmp_path / "bez" / "expected.tsv").exists()
    ea.eksport(w, "test_a", tmp_path / "z", z_expected=True)
    assert (tmp_path / "z" / "expected.tsv").exists()
    for split in ("test-B", "test_b", "TestB"):
        with pytest.raises(SystemExit):
            ea.eksport(w, split, tmp_path / split, z_expected=True)
        assert not (tmp_path / split).exists()


def test_oversized_page_is_rejected_as_empty_and_reported(tmp_path):
    w = wydanie(tmp_path)
    ok = {"A": {"p1": "# Tytul\nZazolc", "p2": "Tabela ponizej."}}
    zly = {"A": {"p1": "# Tytul\nZazolc", "p2": "x" * 100_000}}
    (tmp_path / "ok").mkdir()
    (tmp_path / "zly").mkdir()
    a_ok = oz.ocen(w, "test_a", zgloszenie(tmp_path / "ok", ok))
    r = oz.ocen(w, "test_a", zgloszenie(tmp_path / "zly", zly))
    assert list(r["odrzucone"]["A"]) == ["p2"] and not a_ok["odrzucone"]
    a = r["szczegoly"]["A"]
    assert a["missing_pages"] == 1 and a["score"] < a_ok["szczegoly"]["A"]["score"]


def test_batches_in_subdirectories_are_all_scored_and_exported(tmp_path):
    import eksport_amueval as ea
    w = wydanie(tmp_path, {"p1": (["A"], {"md": "# Tytul\nZazolc"})})
    partia = tmp_path / "wyd" / "data" / "test_a" / "c_v1"
    partia.mkdir()
    (partia / "metadata.jsonl").write_text(json.dumps({"page_id": "p2", "subtasks": ["A"], "file_name": "images/p2.png"})
                                           + "\n", encoding="utf-8")
    (tmp_path / "wyd" / "refs" / "test_a" / "p2.json").write_text(json.dumps({"md": "Tabela"}), encoding="utf-8")
    assert set(oz.expected_z_wydania(w, "test_a")["A"]) == {"p1", "p2"}
    ea.eksport(w, "test_a", tmp_path / "amu")
    ins = (tmp_path / "amu" / "in.tsv").read_text(encoding="utf-8").split("\n")[:-1]
    assert [r.split("\t")[3] for r in ins] == ["data/test_a/p1", "data/test_a/c_v1/images/p2.png"]
    (partia / "metadata.jsonl").write_text(json.dumps({"page_id": "p1", "subtasks": ["A"]}) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        oz.expected_z_wydania(w, "test_a")                                   # ten sam page_id w dwóch partiach
