"""Indeks górny w podanym brzmieniu: „§ 1¹.”, nie „§ 1 1 .” — zgłoszenie #16 pkt 2.

Tekst do porównań i wycinania ustępów zostaje w dawnym zapisie. Część z siecią.

    python testy/indeks_gorny.py
"""
import asyncio, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core, na_dzien

bledy = 0


def sprawdz(ok, opis):
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


def pokaz(html, tekst=None):
    return core._pokaz_indeksy(core._strip_html(html) if tekst is None else tekst, core._strip_html(html, indeksy=True))


for html, oczek in [
    ("<h3><B>§&nbsp;1<SUP>1</SUP>.</B></h3><div>Zatrudnienie w § 1 jest</div>", "§ 1¹. Zatrudnienie w § 1 jest"),
    ("<b>Art.&nbsp;479<sup>45</sup>.</b> (uchylony)", "Art. 479⁴⁵. (uchylony)"),
    ("<b>Art.&nbsp;505<SUP>1</SUP><SUP>a</SUP>.</b> Sąd", "Art. 505¹ᵃ. Sąd"),
    ("w art. 479<sup>30a</sup>-479<sup>30f</sup>, sąd", "w art. 479³⁰ᵃ-479³⁰ᶠ, sąd"),
    ("w art. 15zzs<sup>9</sup> ustawy", "w art. 15zzs⁹ ustawy"),
    ("od 0,5 mg/dm<sup>3</sup> w powietrzu", "od 0,5 mg/dm³ w powietrzu"),
    ("w § 1<sup>1</sup>wspólnikom i art. 67<sup>19</sup>§ 1", "w § 1¹ wspólnikom i art. 67¹⁹ § 1"),
    ("art. 5<sup>1q</sup> ust. 1", "art. 5[1q] ust. 1"),                    # brak znaku „q” w indeksie górnym
    ("Prokurator.<sup>131)</sup> Sąd z 2 1 osób", "Prokurator. 131) Sąd z 2 1 osób"),      # przypis i zwykłe liczby
    ("Bez indeksu w § 1 1 .", "Bez indeksu w § 1 1 ."),
]:
    sprawdz(pokaz(html) == oczek, f"{oczek!r}" + ("" if pokaz(html) == oczek else f" jest {pokaz(html)!r}"))

H = "<p>1. Zakaz z § 2 1 dnia. 2. Zakaz z § 2<sup>1</sup> dnia.</p>"
sprawdz(pokaz(H, "Zakaz z § 2 1 dnia.") == "Zakaz z § 2 1 dnia.", "wycinek pasujący w dwóch miejscach o różnych indeksach: bez zmian")
sprawdz(pokaz(H, "inny tekst 2 1") == "inny tekst 2 1", "wycinek spoza wzoru: bez zmian")
sprawdz(pokaz("<p>nie więcej niż w § 2<sup>1</sup>.</p>", "niewięcej niż w § 2 1 .") == "niewięcej niż w § 2¹.", "poprawione odstępy zostają")


async def siec():
    for cyt, dzien, jest in [("art. 22 KP", None, "§ 1¹. Zatrudnienie"), ("art. 22 § 1[1] KP", None, "\n§ 1¹. Zatrudnienie"),
                             ("art. 479[45] KPC", None, "\nArt. 479⁴⁵. (uchylony)"), ("art. 385[1] KC", None, "\nArt. 385¹. § 1. Postanowienia"),
                             ("art. 98 KPC", None, "§ 1¹. Od kwoty"), ("art. 22 KP", "2024-06-01", "§ 1¹. Zatrudnienie"),
                             ("art. 118 KC", None, "Art. 118.")]:
        r = await (na_dzien.verify_article_na_dzien(cyt, dzien) if dzien else core.verify_article(cyt))
        sprawdz(jest in r and not re.search(r"(?:Art\.|§) \d+ \d+ \.", r), f"{cyt} {dzien or ''}: {jest.strip()!r}")


asyncio.run(siec())
print("BŁĘDÓW:", bledy)
sys.exit(1 if bledy else 0)
