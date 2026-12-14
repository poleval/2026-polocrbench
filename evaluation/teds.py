"""TEDS dla PolOCRBench (licencja MIT; części pochodzące z PubTabNet: Apache-2.0).

Portions derived from PubTabNet src/metric.py, Copyright 2020 IBM, licensed under the Apache License 2.0
(see LICENSE-APACHE-2.0); modifications listed below.

Na podstawie implementacji referencyjnej PubTabNet (IBM, Apache-2.0, src/metric.py): drzewo HTML tabeli → APTED, koszt
zmiany nazwy węzła td = znormalizowany Levenshtein treści komórek (tokeny = znaki), węzły z innym tag / colspan / rowspan
= 1. Zmiany wobec oryginału (zapisane, każda z testem): (1) treść komórek po norm_text (NFC, NBSP itd.); (2) thead /
tbody / tfoot usuwane; (3) wynik przycięty do [0, 1]; (4) strona z wieloma tabelami: dopasowanie węgierskie po TEDS,
wynik = suma TEDS par / max(#pred, #ref) (PubTabNet bierze tylko pierwszą tabelę); (5) bez zależności distance /
parallel / tqdm; (6) wrogie wyjście modelu: deklaracja XML zdjęta, dokument nieparsowalny = brak
tabeli, colspan / rowspan spoza 1..1000 = 1, tabela predykcji z węzłami > 2 × ref + 200 = TEDS 0 bez APTED (APTED jest
sześcienny; górna granica TEDS takiej pary i tak < 0,5), najwyżej 2 × #ref + 5 tabel predykcji wchodzi do dopasowania
(reszta = 0, mianownik bez zmian).
"""
import re

from apted import APTED, Config
from apted.helpers import Tree
from lxml import etree, html

from normalize_pl import levenshtein, norm_text

IGNORE = ("thead", "tbody", "tfoot")
_XMLDECL = re.compile(r"^\s*<\?xml[^>]*\?>", re.I)


def _root(s):
    try:
        return html.fromstring(_XMLDECL.sub("", s), parser=html.HTMLParser(remove_comments=True, encoding="utf-8"))
    except (etree.ParserError, ValueError):
        return None


def _span(v):
    """colspan / rowspan: tylko cyfry ASCII, do 4 znaków, 1–1000; inaczej 1 ("²".isdigit() = True,
    a int("²") rzuca; wrogie wyjście B nie może wywrócić oceny)."""
    v = (v or "1").strip()
    return int(v) if v.isascii() and v.isdecimal() and len(v) <= 4 and 1 <= int(v) <= 1000 else 1


class TableTree(Tree):
    def __init__(self, tag, colspan=None, rowspan=None, content=None, *children):
        self.tag, self.colspan, self.rowspan, self.content = tag, colspan, rowspan, content
        self.children = list(children)


class _Cfg(Config):
    def rename(self, n1, n2):
        if n1.tag != n2.tag or n1.colspan != n2.colspan or n1.rowspan != n2.rowspan:
            return 1.0
        if n1.tag in ("td", "th") and (n1.content or n2.content):
            return levenshtein(n1.content, n2.content) / max(len(n1.content), len(n2.content))
        return 0.0


def _cell_text(node):
    return norm_text("".join(node.itertext()))


def _tree(node, structure_only):
    if node.tag in ("td", "th"):
        return TableTree("td", _span(node.attrib.get("colspan")), _span(node.attrib.get("rowspan")),
                         [] if structure_only else list(_cell_text(node)))
    t = TableTree(node.tag, None, None, None)
    for ch in node:
        if isinstance(ch.tag, str):
            t.children.append(_tree(ch, structure_only))
    return t


def _parse(s):
    if not s or "<table" not in s.lower():
        return None
    root = _root(s)
    if root is None:
        return None
    tables = [root] if root.tag == "table" else root.xpath(".//table")
    if not tables:
        return None
    t = tables[0]
    etree.strip_tags(t, *IGNORE)
    return t


def teds(pred: str, ref: str, structure_only: bool = False) -> float:
    p, r = _parse(pred), _parse(ref)
    if p is None or r is None:
        return 0.0
    # jak PubTabNet: mianownik = liczba potomków <table> (bez samego korzenia), choć APTED liczy z korzeniem (świadomie)
    # zachowane dla porównywalności z wynikami PubTabNet / OmniDocBench (odstępstwo byłoby nową metryką)
    n = max(len(p.xpath(".//*")), len(r.xpath(".//*")))
    if len(p.xpath(".//*")) > 2 * len(r.xpath(".//*")) + 200:
        return 0.0
    d = APTED(_tree(p, structure_only), _tree(r, structure_only), _Cfg()).compute_edit_distance()
    return max(0.0, min(1.0, 1.0 - d / n))


def split_tables(s: str):
    """Wszystkie tabele z wyjścia HTML / Markdown z wstawkami HTML, jako osobne napisy (kolejność dokumentu)."""
    if not s or "<table" not in s.lower():
        return []
    root = _root(s)
    if root is None:
        return []
    tables = [root] if root.tag == "table" else root.xpath(".//table[not(ancestor::table)]")
    return [etree.tostring(t, encoding="unicode", with_tail=False) for t in tables]


def teds_page(preds, refs, structure_only: bool = False) -> float:
    """Wiele tabel na stronie: dopasowanie węgierskie maksymalizujące sumę TEDS; wynik = suma / max(#pred, #ref)."""
    if not preds and not refs:
        return 1.0
    if not preds or not refs:
        return 0.0
    from scipy.optimize import linear_sum_assignment
    import numpy as np
    k = 2 * len(refs) + 5
    m = np.array([[teds(p, r, structure_only) for r in refs] for p in preds[:k]])
    rows, cols = linear_sum_assignment(-m)
    return float(m[rows, cols].sum()) / max(len(preds), len(refs))
