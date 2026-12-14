"""Testy pomocniczej metryki struktury Markdown (A). Oczekiwania przed implementacją."""
import pytest

from md_struct import blocks, md_struct_score

DOC = "# Tytuł\n\nAkapit pierwszy\nciąg dalszy.\n\n## Sekcja\n\n- punkt a\n- punkt b\n\n1. raz\n2. dwa\n\n| a | b |\n|---|---|\n| 1 | 2 |"


def test_blocks():
    assert blocks(DOC) == ["h1", "p", "h2", "li", "li", "oli", "oli", "table"]
    assert blocks("<table><tr><td>x</td></tr></table>") == ["table"]
    assert blocks("") == []


def test_score():
    assert md_struct_score(DOC, DOC) == 1.0
    assert md_struct_score("", DOC) == 0.0
    assert md_struct_score("", "") == 1.0
    # nagłówek h2 oddany jako akapit: 1 podmiana na 8 bloków
    assert md_struct_score(DOC.replace("## Sekcja", "Sekcja"), DOC) == pytest.approx(1 - 1 / 8)
