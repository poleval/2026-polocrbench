"""Testy TEDS PolOCRBench. Oczekiwania policzone ręcznie PRZED implementacją."""
import pytest

from teds import teds, teds_page

T_AB = "<table><tr><td>a</td><td>b</td></tr></table>"
T_AC = "<table><tr><td>a</td><td>c</td></tr></table>"
T_A = "<table><tr><td>a</td></tr></table>"


def test_identical():
    assert teds(T_AB, T_AB) == 1.0


def test_empty_or_invalid():
    assert teds("", T_AB) == 0.0
    assert teds("to nie jest tabela", T_AB) == 0.0


def test_one_cell_changed():
    # mianownik jak w PubTabNet = potomkowie <table>: tr, td, td = 3 (korekta po lekturze implementacji referencyjnej,
    # przed jakimkolwiek wynikiem systemu); zmiana 'b'→'c' kosztuje 1 → 1 − 1/3
    assert teds(T_AC, T_AB) == pytest.approx(2 / 3)
    assert teds(T_AC, T_AB, structure_only=True) == 1.0


def test_missing_cell():
    # pred 2 potomków, ref 3; usunięcie td (koszt 1) → 1 − 1/3
    assert teds(T_A, T_AB) == pytest.approx(2 / 3)


def test_thead_tbody_ignored():
    with_sections = "<table><thead><tr><td>a</td><td>b</td></tr></thead></table>"
    assert teds(with_sections, T_AB) == 1.0


def test_normalization_inside_cells():
    nbsp = "<table><tr><td>a</td><td>1\u00a0234,50</td></tr></table>"
    plain = "<table><tr><td>a</td><td>1 234,50</td></tr></table>"
    assert teds(nbsp, plain) == 1.0


def test_clip_non_negative():
    big = "<table>" + "<tr><td>x</td><td>y</td><td>z</td></tr>" * 5 + "</table>"
    assert 0.0 <= teds(big, T_A) <= 1.0


def test_page_multiple_tables_hungarian():
    # kolejność tabel w predykcji odwrócona → dopasowanie węgierskie daje 1, a nie TEDS „pierwsza z pierwszą”
    assert teds_page([T_AB, T_A], [T_A, T_AB]) == 1.0
    # brakująca tabela → suma / max(#pred, #ref) = 1 / 2
    assert teds_page([T_AB], [T_AB, T_A]) == pytest.approx(0.5)
    assert teds_page([], [T_AB]) == 0.0
    assert teds_page([], []) == 1.0
