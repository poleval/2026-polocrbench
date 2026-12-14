"""Rozszerzenia podzadania A (Apache-2.0): karta benchy OCR v0.1 §1 i §5 (antyteza 2),
węzeł S-Pomiar (CER rozbity na stronę i dopasowane linie).

Wszystko liczone per strona jako LICZNIKI addytywne, więc wynik korpusowy = suma liczników / suma mianowników,
a bootstrap po stronach losuje strony razem ze wszystkimi licznikami naraz.

Tekst bez znaczników: `plain_text` zdejmuje znaczniki Markdown i HTML symetrycznie z wyjścia i z referencji,
potem `norm_text`. Liczniki (wszystkie na tekście bez znaczników):
  plain_e / plain_n      edycje / znaki referencji na `score_text` (tekst bez znaczników, każdy ciąg białych znaków,
                         także nowych linii, = jedna spacja; v8: łamanie linii i akapity ocenia
                         wynik struktury, w CER liczyłyby się drugi raz) → CER bez znaczników, wynik główny A
  br_e / br_n            to samo bez scalania nowych linii (plain_text)        → CER z łamaniem linii, pomocniczo (= v7)
  dia_e / dia_n          znaki ą ć ę ł ń ó ś ź ż (obie wielkości) referencji zamienione albo usunięte w optymalnym
                         wyrównaniu / liczba takich znaków w referencji      → CER na diakrytykach
  dia_f                  diakrytyki w wyjściu bez diakrytyka referencji pod spodem (wstawione albo zamienione
                         ze znaku bez diakrytyka)                            → fałszywe diakrytyki na diakrytyk referencji
  lm_e / lm_n            edycje / znaki referencji w parach linii dopasowanych → CER odczytu linii
  ur / uh                znaki linii referencji / wyjścia bez pary            → niewykryte / nadmiarowe (na znak referencji)
  ln, nl                 znaki i liczba niepustych linii referencji (mianowniki)
  hs, rj                 linie referencji, które model rozbił na kilka (hs) / złączył z sąsiednią (rj)
  pg, hx                 strony / strony z tekstem wyjścia > 2 × tekst referencji (śmieci albo powtórzenia: przycięcie
                         CER do 1 zrównuje je z pustym wyjściem, więc liczymy je jawnie; S-przyrząd poz. 5)
  fl_e / fl_n            edycje / znaki na tekście spłaszczonym pod T-pdf (`flat_text`, reguła:
                         ligatury mapą, „litera-⏎litera” złączone, wszystkie białe znaki → jedna spacja) → CER T-pdf
  wb_i, wb_r, wb_h       worek słów (\\w+, małe litery, na flat_text(plain_text)): wspólne / słowa referencji / słowa
                         wyjścia → recall, precyzja, F1 bez kolejności (kolejność czytania tabel na
                         T-pdf nie jest ustalona przez referencję); wp = strona z precyzją słów < 0,5 (tekst spoza
                         warstwy PDF, np. napisy w rysunku), strona z pustym wyjściem bez flagi

Dopasowanie linii, dwa kroki:
  1. Scalanie sąsiadów (podział i złączenie linii to błąd układu, nie odczytu): dopóki to obniża koszt, scal dwie
     sąsiednie linie wyjścia (spacją), gdy razem pasują do jednej linii referencji lepiej niż osobno (para + reszta bez
     pary); potem to samo dla linii referencji względem wyjścia. Każde scalenie to +1 do hs albo rj.
  2. Przypisanie o minimalnym koszcie Σ lev(par) + Σ len(linii bez pary) (Hungarian na macierzy prostokątnej, `_assign`).
     Para dozwolona tylko gdy lev ≤ LINE_MAX · max(len r, len h); inaczej obie linie są bez pary.
lm_n i ur liczą znaki oryginalnych linii referencji (bez spacji ze scalenia), więc spacja łączenia może dać
najwyżej 1 edycję na scalenie bez pokrycia w mianowniku.
CER bez kolejności = (lm_e + ur + uh) / ln. Różnica CER strony − CER bez kolejności jest opisowa (wyrównanie strony
może dzielić edycje między liniami, więc znak różnicy nie jest gwarantowany).
"""
import html
import re
from collections import Counter

import numpy as np
from rapidfuzz.distance import Levenshtein
from rapidfuzz.process import cdist
from scipy.optimize import linear_sum_assignment

from normalize_pl import norm_text

DIACRITICS = frozenset("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ")
LINE_MAX = 0.5          # próg pary linii, ustalony przed pierwszym pomiarem (20.10)
KEYS = ("plain_e", "plain_n", "dia_e", "dia_n", "dia_f", "lm_e", "lm_n", "ur", "uh", "ln", "nl", "hs", "rj", "pg", "hx",
        "fl_e", "fl_n", "wb_i", "wb_r", "wb_h", "wp", "full_e", "full_n", "br_e", "br_n")
_WORD = re.compile(r"\w+")
# Ligatury rozkładane mapą, nie całym NFKC (NFKC zmieniłby też np. indeksy górne i znaki pełnej szerokości)
_LIG = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"})
_HYPH = re.compile(r"(?<=\w)-\n(?=\w)")
_WS = re.compile(r"\s+")

# Bloki HTML oraz DocTags (granite-docling: text, title, section_header_level_N, list_item, caption, … ; OTSL: nl).
# Wzorce liniowe na wrogim wyjściu modelu ): ukośnik w grupie opcjonalnej (bez dwóch \s* pod rząd),
# a znacznik generyczny nie przechodzi przez kolejne „<”, więc ciąg „<<<<…” nie daje skanowania kwadratowego.
_TAG_BREAK = re.compile(r"(?i)<\s*(?:/\s*)?(br|p|tr|li|ul|ol|div|table|thead|tbody|h[1-6]|doctag|text|title|"
                        r"section_header\w*|list_item|unordered_list|ordered_list|caption|footnote|page_header|"
                        r"page_footer|formula|otsl|nl|page_break|paragraph)\b[^<>]*>")
_TAG_CELL = re.compile(r"(?i)<\s*(?:/\s*)?(td|th|fcel|ecel|lcel|ucel|xcel|ched|rhed|srow)\b[^<>]*>")   # HTML / OTSL
# Znacznik generyczny = nazwa ASCII ([A-Za-z][A-Za-z0-9_-]*, także DocTags <loc_12>) i dalej spacja, „/” albo „>”.
# Wydrukowane „<https://…>”, „<mailto:…>”, „<adres@domena>”, „<[e-mail usunięty]>” nie są znacznikami i zostają tekstem
# (tor 1 ma takie adresy, a dawny wzorzec <[^<>\n]*> kasował je u obu stron). Komentarze HTML osobno.
_TAG = re.compile(r"<!--[^<>]*?-->|<\s*(?:/\s*)?[A-Za-z][A-Za-z0-9_-]*(?:[\s/][^<>\n]*)?>")
_TABLE_SEP = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")
_HEAD = re.compile(r"^#{1,6}\s+")
_BULLET = re.compile(r"^[-*+•▪◦]\s+")
_MARK = re.compile(r"\*\*|__|`+")
# Wzory LaTeX ): ten sam wzór ma wiele zapisów, więc przed CER: $$…$$ i $…$ → $…$, bez odstępów,
# bez \left / \right / \displaystyle / \textstyle i komend odstępu (\, \; \: \! \quad \qquad), ^{x} / _{x} z jednym znakiem
# → ^x / _x. Równoważności głębsze (\frac{a}{b} kontra a/b) nie są rozstrzygane.
_MATH = re.compile(r"\$\$(.+?)\$\$|\$([^$\n]+?)\$", re.S)


def _math_norm(m):
    b = m.group(1) if m.group(1) is not None else m.group(2)
    b = re.sub(r"\\(?:left|right|displaystyle|textstyle)(?![A-Za-z])", "", b)
    b = re.sub(r"\\[,;:!]|\\q?quad(?![A-Za-z])", "", b)
    b = re.sub(r"([_^])\{(\w)\}", r"\1\2", b)
    return "$" + re.sub(r"\s+", "", b) + "$"


# Indeks górny zapisany przez model jako HTML (<sup>1</sup>) = ten sam znak co Unicode „¹” w referencji (instrukcja
# anotacji: indeksy górne Unicode; Dz.U. „§ 2¹”). Tylko cyfry; inne <sup> zostają zwykłym tekstem po zdjęciu tagu.
_SUP = re.compile(r"(?i)<\s*sup\s*>\s*(\d{1,4})\s*<\s*/\s*sup\s*>")
_SUP_MAP = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def distance(a: str, b: str) -> int:
    """Levenshtein (jednostkowe koszty), ta sama wartość co normalize_pl.levenshtein (test zgodności)."""
    return Levenshtein.distance(a, b)


def plain_text(s: str) -> str:
    """Tekst bez znaczników: HTML (bloki → nowa linia, komórki → spacja, reszta tagów usunięta, encje rozwinięte),
    Markdown (#, punktory -*+•▪◦, **, __, `, separatory i pionowe kreski tabel). Pojedyncze * i _ zostają (mogą być treścią).
    Wzory LaTeX znormalizowane (_math_norm). Linie puste usunięte, potem norm_text. „U+0338 =” (przekreślenie przed znakiem,
    tak warstwa PDF zapisuje „≠”) → „≠”; kolejność „= U+0338” składa już NFC."""
    s = _SUP.sub(lambda m: m.group(1).translate(_SUP_MAP), s.replace("\u0338=", "\u2260"))
    s = _TAG_BREAK.sub("\n", s)
    s = _TAG_CELL.sub(" ", s)
    s = _MATH.sub(_math_norm, html.unescape(_TAG.sub("", s)))
    out = []
    for ln in norm_text(s).split("\n"):
        ln = ln.strip()
        if not ln or _TABLE_SEP.match(ln):
            continue
        ln = _BULLET.sub("", _HEAD.sub("", ln))
        ln = _MARK.sub("", ln).replace("|", " ")
        ln = norm_text(ln)
        if ln:
            out.append(ln)
    return "\n".join(out)


def score_text(s: str) -> str:
    """Tekst wyniku głównego A (v8): plain_text, każdy ciąg białych znaków (także nowe linie) → jedna spacja."""
    return " ".join(plain_text(s).split())


def flat_text(s: str) -> str:
    """Tekst pod T-pdf (warstwa tekstowa PDF ma inną kolejność wierszy i dzielenie wyrazów niż obraz): plain_text,
    ligatury mapą, miękki dywiz usunięty, „litera-⏎litera” złączone (po obu stronach jednakowo), białe znaki → spacja."""
    t = plain_text(s).translate(_LIG).replace("\u00ad\n", "").replace("\u00ad", "")
    return _WS.sub(" ", _HYPH.sub("", t)).strip()


def diacritic_counts(hyp: str, ref: str):
    """(dia_e, dia_n, dia_f) z wyrównania editops(ref → hyp)."""
    dia_n = sum(c in DIACRITICS for c in ref)
    dia_e = dia_f = 0
    for tag, i, j in Levenshtein.editops(ref, hyp):
        if tag == "insert":
            dia_f += hyp[j] in DIACRITICS
        elif ref[i] in DIACRITICS:
            dia_e += 1
        elif tag == "replace":
            dia_f += hyp[j] in DIACRITICS
    return dia_e, dia_n, dia_f


def _dist(r, h):
    """Macierz Levenshteina linii r × h (rapidfuzz; ta sama wartość co normalize_pl.levenshtein)."""
    return cdist([x[0] for x in r], [x[0] for x in h], scorer=Levenshtein.distance, dtype=np.int64)


def _assign(r, h, c=None):
    """Linie (tekst, długość oryginalna). Zwraca (koszt, lm_e, lm_n, ur, uh) przypisania o minimalnym koszcie.
    Macierz prostokątna n × (m + n): wiersz = linia referencji, kolumna = linia wyjścia (koszt ED − len h, bo linia
    wyjścia bez pary kosztuje len h, doliczone na końcu) albo „bez pary” dla tej linii referencji (len r). Ten sam
    koszt całkowity co macierz kwadratowa (n + m)², ale pamięć i czas liniowe w liczbie linii wyjścia.
    Remisy kosztu rozstrzygane leksykograficznie (przy remisie podział lm_e / ur / uh
    zależał od implementacji): przy równym koszcie wygrywa przypisanie z najmniejszą liczbą znaków bez pary, więc
    lm_e i ur + uh są wyznaczone przez samą miarę, nie przez solver. Waga K > każda możliwa suma znaków bez pary."""
    lr, lh = [x[1] for x in r], [x[1] for x in h]
    if not r or not h:
        return sum(lr) + sum(lh), 0, 0, sum(lr), sum(lh)
    n, m = len(r), len(h)
    c = _dist(r, h) if c is None else c
    k = sum(lr) + sum(lh) + 1
    big = (sum(lr) + sum(lh) + int(c.max()) + 1) * k
    lim = LINE_MAX * np.maximum(np.array([len(x[0]) for x in r])[:, None], np.array([len(x[0]) for x in h])[None, :])
    ah = np.array(lh, dtype=np.int64)[None, :]
    w = np.full((n, m + n), big, dtype=np.int64)
    w[:, :m] = np.where(c <= lim, k * (c - ah) - ah, big)        # para: koszt, potem −znaki wyjścia z pary
    w[np.arange(n), m + np.arange(n)] = [k * x + x for x in lr]   # linia referencji bez pary
    rows, cols = linear_sum_assignment(w)
    lm_e = lm_n = ur = 0
    matched_h = set()
    for i, j in zip(rows, cols):
        if i < n and j < m:
            lm_e += int(c[i, j])
            lm_n += lr[i]
            matched_h.add(j)
        elif i < n:
            ur += lr[i]
    uh = sum(lh[j] for j in range(m) if j not in matched_h)
    return lm_e + ur + uh, lm_e, lm_n, ur, uh


def _candidates(a, b, single):
    """Sąsiednie pary (a[j], a[j+1]), które razem pasują do jakiejś linii b lepiej niż osobno (lokalnie), od największego
    zysku. single = macierz odległości a × b (już policzona). Zwraca [(j, odległości scalonej linii do każdej linii b)]."""
    if len(a) < 2 or not b:
        return []
    at, bt = [x[0] for x in a], [x[0] for x in b]
    cat = [at[j] + " " + at[j + 1] for j in range(len(at) - 1)]
    joined = cdist(cat, bt, scorer=Levenshtein.distance, dtype=np.int64)
    la = np.array([len(t) for t in at])[:, None]
    sep = np.minimum(single[:-1] + la[1:], single[1:] + la[:-1])
    lim = LINE_MAX * np.maximum(np.array([len(t) for t in cat])[:, None], np.array([len(t) for t in bt])[None, :])
    gain = np.where(joined <= lim, sep - joined, 0).max(axis=1)
    order = sorted((j for j in range(len(cat)) if gain[j] > 0), key=lambda j: (-gain[j], j))
    return [(j, joined[j]) for j in order]


def _merge(r, h, side, batch=5):
    """Zachłanne scalanie sąsiadów po stronie `side` ('h' albo 'r'), dopóki obniża koszt przypisania. → (r, h, ile).
    Kandydaci (zysk lokalny) sprawdzani partiami po `batch` przez pełne przypisanie; z pierwszej partii, w której
    któryś obniża koszt, wygrywa najniższy koszt. Para, która przy sprawdzeniu nie obniżyła kosztu, jest pomijana
    w kolejnych krokach; gdy nic innego nie obniża kosztu, a od ostatniego takiego przeglądu było scalenie, odrzucone
    wracają raz (scalenie gdzie indziej mogło je odblokować). Dawniej tylko 5 pierwszych kandydatów: fałszywe pary
    z dużym zyskiem lokalnym blokowały prawdziwe (kotwica K6 na T-pdf, 20.10).
    Macierz odległości r × h liczona raz i aktualizowana przy scaleniu (wiersz / kolumna scalonej linii z _candidates)."""
    C = _dist(r, h)
    cur, merges, odrzucone, przeglad = _assign(r, h, C)[0], 0, set(), 0
    while True:
        a, b = (h, r) if side == "h" else (r, h)
        cands = [(j, w) for j, w in _candidates(a, b, C.T if side == "h" else C) if (a[j][0], a[j + 1][0]) not in odrzucone]
        best = None
        for i in range(0, len(cands), batch):
            for j, wiersz in cands[i:i + batch]:
                a2 = a[:j] + [(a[j][0] + " " + a[j + 1][0], a[j][1] + a[j + 1][1])] + a[j + 2:]
                if side == "h":
                    r2, h2, C2 = r, a2, np.concatenate([C[:, :j], wiersz[:, None], C[:, j + 2:]], axis=1)
                else:
                    r2, h2, C2 = a2, h, np.concatenate([C[:j], wiersz[None, :], C[j + 2:]], axis=0)
                c2 = _assign(r2, h2, C2)[0]
                if c2 >= cur:
                    odrzucone.add((a[j][0], a[j + 1][0]))
                elif best is None or c2 < best[0]:
                    best = (c2, r2, h2, C2)
            if best is not None:
                break
        if best is None:
            if odrzucone and przeglad < merges:
                odrzucone, przeglad = set(), merges
                continue
            return r, h, merges
        cur, r, h, C = best
        merges += 1


def line_counts(hyp: str, ref: str):
    """(lm_e, lm_n, ur, uh, ln, nl, hs, rj): scalanie sąsiadów + optymalne przypisanie (opis w nagłówku modułu)."""
    r = [(x, len(x)) for x in ref.split("\n") if x]
    h = [(x, len(x)) for x in hyp.split("\n") if x]
    ln, nl = sum(x[1] for x in r), len(r)
    r, h, hs = _merge(r, h, "h")
    r, h, rj = _merge(r, h, "r")
    _, lm_e, lm_n, ur, uh = _assign(r, h)
    return lm_e, lm_n, ur, uh, ln, nl, hs, rj


def word_bag(hyp: str, ref: str):
    """(wspólne, słowa referencji, słowa wyjścia): worek słów \\w+ małymi literami na flat_text tekstu bez znaczników
    (wejście = wynik plain_text), bez kolejności."""
    r, h = Counter(_WORD.findall(flat_text(ref).lower())), Counter(_WORD.findall(flat_text(hyp).lower()))
    return sum((r & h).values()), sum(r.values()), sum(h.values())


def page_counts(hyp: str, ref: str) -> dict:
    hp, rp = plain_text(hyp), plain_text(ref)
    dia_e, dia_n, dia_f = diacritic_counts(hp, rp)
    lm_e, lm_n, ur, uh, ln, nl, hs, rj = line_counts(hp, rp)
    hf, rf = flat_text(hyp), flat_text(ref)
    wb_i, wb_r, wb_h = word_bag(hp, rp)
    hs_, rs_ = " ".join(hp.split()), " ".join(rp.split())        # = score_text, bez ponownego plain_text
    return dict(plain_e=distance(hs_, rs_), plain_n=len(rs_), dia_e=dia_e, dia_n=dia_n, dia_f=dia_f,
                lm_e=lm_e, lm_n=lm_n, ur=ur, uh=uh, ln=ln, nl=nl, hs=hs, rj=rj, pg=1, hx=int(len(hp) > 2 * len(rp)),
                fl_e=distance(hf, rf), fl_n=len(rf), wb_i=wb_i, wb_r=wb_r, wb_h=wb_h,
                wp=int(wb_h > 0 and wb_i < 0.5 * wb_h),
                full_e=distance(norm_text(hyp), norm_text(ref)), full_n=len(norm_text(ref)),
                br_e=distance(hp, rp), br_n=len(rp))


def _ratio(a, b, clip=False):
    if not b:
        return None
    v = a / b
    return min(1.0, v) if clip else v


def metrics(sums: dict) -> dict:
    """Miary korpusowe z sum liczników. CER przycięte do [0, 1] jak wynik główny; pozostałe ilorazy bez przycięcia."""
    s = sums
    return {
        "cer_plain": _ratio(s["plain_e"], s["plain_n"], clip=True),
        "cer_diacritics": _ratio(s["dia_e"], s["dia_n"], clip=True),
        "false_diacritics_per_ref_diacritic": _ratio(s["dia_f"], s["dia_n"]),
        "cer_lines_matched": _ratio(s["lm_e"], s["lm_n"], clip=True),
        "ref_unmatched_chars": _ratio(s["ur"], s["ln"]),
        "hyp_unmatched_chars_per_ref_char": _ratio(s["uh"], s["ln"]),
        "cer_orderless": _ratio(s["lm_e"] + s["ur"] + s["uh"], s["ln"], clip=True),
        "ref_lines_split_by_model": _ratio(s["hs"], s["nl"]),
        "ref_lines_joined_by_model": _ratio(s["rj"], s["nl"]),
        "pages_hyp_over_2x_ref": _ratio(s["hx"], s["pg"]),
        "cer_flat_pdf": _ratio(s["fl_e"], s["fl_n"], clip=True),
        "cer_full_markup": _ratio(s["full_e"], s["full_n"], clip=True),
        "cer_plain_line_breaks": _ratio(s["br_e"], s["br_n"], clip=True),
        "word_bag_recall": _ratio(s["wb_i"], s["wb_r"]),
        "word_bag_precision": _ratio(s["wb_i"], s["wb_h"]),
        "word_bag_f1": _ratio(2 * s["wb_i"], s["wb_r"] + s["wb_h"]),
        "pages_word_precision_below_half": _ratio(s["wp"], s["pg"]),
    }


def sum_counts(pages) -> dict:
    return {k: sum(p[k] for p in pages) for k in KEYS}
