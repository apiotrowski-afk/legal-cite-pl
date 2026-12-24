"""Ustęp ustawy wydrukowany dwa razy w tekście jednolitym (#17) — bez sieci.

Znaczniki jak w ELI: ustęp to <div class="unit unit_pass">, a data nowego brzmienia bywa
w innym odnośniku („ustawy, o której mowa w odnośniku 3” — art. 12 u.ś.u.d.e., t.j. 2024).

    python testy/dwa_brzmienia_ustepu.py
"""
import datetime, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core

bledy = 0


def sprawdz(war, opis):
    global bledy
    bledy += not war
    print("ok " if war else "ZLE", opis)


def odn(nr, tresc):
    return (f'<A class="gloss-link tooltip" href="#gloss-0:{nr}:"><sup>{nr})</sup><span class="tooltip-text">'
            f'<span class="pro-gloss-inner">{tresc}</span></span></A>')


def ust(nr, tekst, o=""):
    return (f'<div class="unit unit_pass pro-text false" id="arti_12-pass_{nr}" data-id="pass_{nr}">'
            f'<h3 CLASS="pro-align-padding-right">{nr}{o}.</h3><div class="unit-inner">'
            f'<div data-template="xText" CLASS="pro-text">{tekst}</div></div></div>')


def akt(*ustepy):
    return ('<div class="unit unit_arti pro-text false" id="chpt_3-arti_12" data-id="arti_12">'
            '<h3 CLASS="pro-none"><B CLASS="b">Art.&nbsp;12.</B></h3><div class="unit-inner">'
            + "".join(ustepy) + "</div></div>")


STARE = odn(10, "W tym brzmieniu obowiązuje do wejścia w życie zmiany, o której mowa w odnośniku 11.")
NOWE = odn(11, "Ze zmianą wprowadzoną przez art. 26 pkt 4 ustawy, o której mowa w odnośniku 3.")
BEZ_DATY = odn(11, "W brzmieniu ustalonym przez art. 1 pkt 2 ustawy X; wejdzie w życie z dniem "
                   "wdrożenia rozwiązań technicznych.")


def odczyt(klucz, html, dzis, data="10 listopada 2024 r."):
    mapa_html = odn(3, f"Ustawa z dnia 12 lipca 2024 r., która wejdzie w życie z dniem {data}")
    core._dzis = lambda: dzis
    j = core._jednostki_html(klucz, "<p>" + mapa_html + "</p>" + html)
    return j[0][1], core._uwagi_jedn.get((klucz, "12", 0), [])


oryg = core._dzis
PARA = akt(ust(1, "Brzmienie dawne.", STARE), ust(1, "Brzmienie nowe.", NOWE), ust(2, "Drugi ustęp."))
t, u = odczyt("t-po", PARA, datetime.date(2026, 12, 24))
sprawdz("Brzmienie nowe" in t and "dawne" not in t and "Drugi ustęp" in t, "po dacie: tylko nowe brzmienie ust. 1")
sprawdz(any("2 brzmienia ust. 1" in x and "10.11.2024" in x for x in u), "po dacie: uwaga podaje ust. 1 i datę")
t, u = odczyt("t-przed", PARA, datetime.date(2024, 11, 9))
sprawdz("Brzmienie dawne" in t and "nowe" not in t, "dzień przed datą: tylko dawne brzmienie")
t, u = odczyt("t-w-dniu", PARA, datetime.date(2024, 11, 10))
sprawdz("Brzmienie nowe" in t and "dawne" not in t, "w dniu wejścia w życie: nowe brzmienie")
_, u = odczyt("t-bez-daty", akt(ust(1, "Brzmienie dawne.", STARE), ust(1, "Brzmienie nowe.", BEZ_DATY)),
              datetime.date(2026, 12, 24))
sprawdz(core.NIEJEDNOZNACZNE in u, "nowe brzmienie bez daty kalendarzowej: niejednoznaczne, bez zgadywania")
t, u = odczyt("t-bez-odn", akt(ust("1a", "Kurs zdalny."), ust("1a", "Kurs na odległość."), ust(2, "Dalej.")),
              datetime.date(2026, 12, 24))
sprawdz("Kurs zdalny" in t and "Kurs na odległość" in t and core.NIEJEDNOZNACZNE not in u
        and any("o tym samym numerze" in x for x in u), "dwa ustępy bez odnośników: oba w tekście i uwaga")
DWA = akt(ust("1a", "Kurs zdalny."), ust("1a", "Kurs na odległość."), ust(2, "Dalej."))
t = core.extract_pl_article_html("t-wycinek", DWA, "12", "1a") or ""
sprawdz("Kurs zdalny" in t and "Kurs na odległość" in t and "Powyżej cały artykuł" in t,
        "zapytanie o powtórzony ustęp: oba wystąpienia i informacja o zakresie")
t = core.extract_pl_article_html("t-wycinek", DWA, "12", "2") or ""
sprawdz("Dalej" in t and "Kurs zdalny" not in t and "Powyżej cały" not in t, "zapytanie o inny ustęp: zwykły wycinek")
INDEKS = akt(ust("1_1", "Pierwszy zapis.").replace("<h3 CLASS=\"pro-align-padding-right\">1_1", "<h3>1¹"),
             ust("1_1", "Drugi zapis.").replace("<h3 CLASS=\"pro-align-padding-right\">1_1", "<h3>1¹"))
t = core.extract_pl_article_html("t-indeks", INDEKS, "12", "1[1]") or ""
sprawdz("Pierwszy zapis" in t and "Drugi zapis" in t, "powtórzony ustęp z indeksem górnym: oba wystąpienia")
t, u = odczyt("t-punkt", akt(ust(1, "Pierwszy zapis."), ust(1, "Drugi zapis: <div class=\"unit unit_pint\" "
              "id=\"p1\" data-id=\"pint_1\"><h3>1" + NOWE + ")</h3>punkt</div>")), datetime.date(2026, 12, 24))
sprawdz("Pierwszy zapis" in t and "Drugi zapis" in t, "data odnośnika przy punkcie nie wybiera brzmienia ustępu")
t, u = odczyt("t-zwykle", akt(ust(1, "Pierwszy."), ust(2, "Drugi.")), datetime.date(2026, 12, 24))
sprawdz("Pierwszy" in t and "Drugi" in t and not u, "zwykłe ustępy bez zmian i bez uwag")
core._dzis = oryg

print(f"\n{'OK' if not bledy else 'BŁĘDY'}: {bledy}")
sys.exit(1 if bledy else 0)
