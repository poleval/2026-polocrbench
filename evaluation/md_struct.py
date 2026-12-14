"""Pomocnicza metryka struktury Markdown dla A (Apache-2.0): sekwencja typów bloków → 1 − Levenshtein /
max(len). Typy: h1..h6, p, li (punktor), oli (numerowana), table (Markdown pipe albo HTML), code. Treść nie jest
oceniana (to robi CER); tylko struktura i kolejność bloków.
"""
import re

from normalize_pl import levenshtein, norm_text

_H = re.compile(r"^(#{1,6})\s")
_LI = re.compile(r"^[-*+]\s")
_OLI = re.compile(r"^\d+[.)]\s")


def blocks(md: str):
    out, in_p, in_table, in_code = [], False, False, False
    for line in norm_text(md).split("\n"):
        s = line.strip()
        if s.startswith("```"):
            if not in_code:
                out.append("code")
            in_code, in_p, in_table = not in_code, False, False
            continue
        if in_code:
            continue
        if not s:
            in_p = in_table = False
            continue
        if s.startswith("|") or s.lower().startswith("<table"):
            if not in_table:
                out.append("table")
            in_table, in_p = True, False
            continue
        if in_table:
            continue
        m = _H.match(s)
        if m:
            out.append(f"h{len(m.group(1))}")
            in_p = False
        elif _LI.match(s):
            out.append("li")
            in_p = False
        elif _OLI.match(s):
            out.append("oli")
            in_p = False
        elif not in_p:
            out.append("p")
            in_p = True
    return out


def md_struct_score(pred: str, ref: str) -> float:
    p, r = blocks(pred), blocks(ref)
    if not p and not r:
        return 1.0
    return 1.0 - levenshtein(p, r) / max(len(p), len(r))
