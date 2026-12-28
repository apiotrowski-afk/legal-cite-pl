"""Wady HTML tekstów jednolitych w ELI, przed którymi broni się wycinanie artykułu — bez sieci.

Przypadki z masowego testu „na dzień” (2026-11-10, osiem kodeksów, ok. 25 tys. zapytań):
- rozdział zagnieżdżony w § artykułu (k.p.c., t.j. Dz.U. 2014 poz. 101, art. 15);
- wyśrodkowany nagłówek „CZĘŚĆ WOJSKOWA” w § 2 art. 316 k.k. (t.j. 2016);
- zabłąkany przypis „(Dz. U. poz. 1638).” w art. 430 k.c. (t.j. 2020);
- glosa z wykazem dyrektyw w art. 516 k.s.h. (t.j. 2013);
- wyśrodkowana TREŚĆ, której nie wolno usunąć: zdanie w art. 68 § 1 k.p. (t.j. 2022), wzór w art. 27 u.p.d.o.f. (t.j. 2020);
- „l” i „1” zamienione w numerze: `arti_5891` = art. 589l, `arti_61ls` = art. 611s (k.p.k., t.j. 2016).

Treść przykładów jest skrócona albo sztuczna; nie są to cytaty przepisów.

    python testy/wady_html_eli.py
"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core


def art(num, wnetrze):
    return (f'<div class="unit unit_arti pro-text false" id="book_I-arti_{num}" data-id="arti_{num}">'
            f'<h3 CLASS="pro-none"><B CLASS="b">Art.&nbsp;{num}.</B></h3><div class="unit-inner">{wnetrze}</div></div>')


def tekst(t):
    return f'<div data-template="xText" CLASS="pro-text">{t}</div>'


def srodek(t):
    return f'<div data-template="xText" CLASS="pro-text" ALIGN="center">{t}</div>'


GLOSA = '<A class="gloss-link tooltip" href="#g"><sup>1)</sup><span><span>Ustawa dokonuje transpozycji dyrektyw.</span></span></A>'
HTML = "".join([
    art("68", '<h3>§&nbsp;1.</h3>' + srodek("Stosunek pracy nawiązuje się na podstawie powołania. ")),
    art("27", tekst("Podatek:") + srodek("871 zł 70 gr × (podstawa obliczenia podatku - 8000 zł) ÷ 5000 zł")),
    art("28", tekst("Rysunek:") + srodek("patrz oryginał")),
    art("29", '<h3>§&nbsp;1.</h3>' + srodek("(uchylony)")),
    art("30", tekst("Trzydzieści.") + srodek("Rozdział 2" + GLOSA)),
    art("31", tekst("Trzydzieści jeden.") + srodek("(oznaczenie rozdziału 1 i tytuł - uchylone)")),
    art("32", tekst("Trzydzieści dwa.") + srodek("DZIAŁ IIda")),
    art("33", srodek("Rozdział 5 stosuje się odpowiednio.")),
    art("34", srodek("Sąd wydaje <B>postanowienie</B>.")),
    art("35", srodek("<B>Sąd</B> wydaje wyrok.")),
    art("36", tekst("Trzydzieści sześć.") + "".join(srodek(o + "<B>Przepisy ogólne</B>") for o in ("", " ", "&nbsp;", "&#160;", "\u00a0"))),
    art("37", srodek("Rozdział 5 stosuje się odpowiednio") + srodek("DZIAŁ I STOSUJE SIĘ ODPOWIEDNIO.")),
    art("15", tekst("Sąd właściwy pozostaje właściwy.")
        + '<div class="unit unit_chpt pro-text with-title" id="x-chpt_1" data-id="chpt_1"><h3>Rozdział 1 Właściwość rzeczowa</h3></div>'),
    art("316", tekst("Podrobione znaki należy usunąć.")
        + '<div data-template="xText" CLASS="pro-text" ALIGN="center"><B CLASS="b">CZĘŚĆ WOJSKOWA</B></div>'),
    art("430", tekst("Kto na własny rachunek powierza wykonanie czynności.") + tekst("(Dz. U. poz. 1638).")),
    art("516", tekst("Połączenie może być przeprowadzone.")
        + '<div class="unit unit_none pro-gloss-inner false" id="g" data-id="none_8"><h3>8)</h3>'
          '<div class="unit-inner">dyrektywy 2001/24/WE</div></div>'),
    art("589k", tekst("K.")), art("5891", tekst("Wykonuje niezwłocznie.")), art("589m", tekst("M.")),
    art("611r", tekst("R.")), art("61ls", tekst("Ustaleń z Trybunałem dokonuje Minister.")), art("611t", tekst("T.")),
    art("700", tekst("Siedemset.")), art("701", tekst("Siedemset jeden.")), art("702", tekst("Siedemset dwa.")),
])
jedn = {n: t for n, t, _ in core._jednostki_html("test-wady-html", HTML)}

PRZYPADKI = [
    ("15", "właściwy", "Rozdział"),
    ("316", "usunąć", "WOJSKOWA"),
    ("430", "czynności", "1638"),
    ("516", "przeprowadzone", "2001/24"),
    ("68", "nawiązuje się na podstawie powołania", None),
    ("27", "871 zł 70 gr × (podstawa", None),
    ("28", "patrz oryginał", None),
    ("29", "(uchylony)", None),
    ("30", "Trzydzieści", "Rozdział"),
    ("31", "jeden", "oznaczenie"),
    ("32", "dwa", "DZIAŁ"),
    ("33", "stosuje się odpowiednio", None),
    ("34", "postanowienie", None),
    ("35", "Sąd wydaje wyrok", None),
    ("36", "sześć", "ogólne"),
    ("37", "Rozdział 5 stosuje się odpowiednio DZIAŁ I STOSUJE", None),
    ("589l", "niezwłocznie", None),
    ("611s", "Trybunałem", None),
    ("701", "jeden", None),          # zwykły numer z „1” na końcu — bez zmian
]
bledy = 0
for num, musi, nie in PRZYPADKI:
    t = jedn.get(num)
    ok = t is not None and musi in t and (nie is None or nie not in t)
    bledy += not ok
    print("ok " if ok else "ZLE", f"art. {num}: {t!r}")
for zly in ("5891", "61ls", "70l"):
    ok = zly not in jedn
    bledy += not ok
    print("ok " if ok else "ZLE", f"brak klucza {zly}")
ODNOSNIK = '<A class="gloss-link" href="#gloss-1"><sup>1)</sup></A>'
for opis, tresc, zostaje in (("odnośnik przed treścią", ODNOSNIK + "Sąd wydaje postanowienie.", True),
                             ("odnośnik po oznaczeniu", "Rozdział 2" + ODNOSNIK, False)):
    ok = bool(core._bez_obcych_akapitow(f'<div data-template="xText" ALIGN="center">{tresc}</div>')) == zostaje
    bledy += not ok
    print("ok " if ok else "ZLE", opis)
print(f"\n{len(PRZYPADKI) + 5 - bledy}/{len(PRZYPADKI) + 5}")
sys.exit(1 if bledy else 0)
