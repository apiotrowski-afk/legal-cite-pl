"""Indeks górny w nowelizacji dostępnej tylko w PDF: pdftotext skleja „art. 22¹” w „art. 221” (Dz.U. 2025 poz. 807),
a wielkość czcionki z pdftohtml pozwala je rozdzielić. Bez sieci; przykłady skrócone.
Uruchom: PYTHONPATH=. python testy/indeksy_pdf.py"""
import sys

from legal_cite import na_dzien as nd

bledy = 0


def sprawdz(ok, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


def xml(*wiersze) -> str:
    """Układ strony jak z pdftohtml: wiersz = lista fragmentów, „^x” to mała czcionka podniesiona do góry linii."""
    out = []
    for nr, wiersz in enumerate(wiersze):
        lewa = 100
        for f in wiersz:
            maly = f.startswith("^")
            f = f.lstrip("^")
            szer = len(f) * (4 if maly else 7)
            out.append(f'<text top="{100 + 24 * nr - maly}" left="{lewa}" width="{szer}" height="{9 if maly else 17}" font="{int(maly)}">{f}</text>')
            lewa += szer
    return "\n".join(out)


def czyt(tekst, *wiersze):
    return nd._wstaw_indeksy(tekst, xml(*wiersze))


t = czyt("2) w art. 221 w § 1 pkt 6 otrzymuje brzmienie", ["2) w art. 22", "^1", " w § 1 pkt 6 otrzymuje brzmienie"])
sprawdz("art. 22¹ w § 1" in t, f"jeden indeks: {t!r}")
sprawdz(nd._wymienia(t, "22[1]") and not nd._wymienia(t, "221"), "art. 22¹ wymieniony, art. 221 nie")
t = czyt("po art. 183c dodaje się art. 183ca", ["po art. 18", "^3c", " dodaje się art. 18", "^3ca"])
sprawdz(t == "po art. 18³ᶜ dodaje się art. 18³ᶜᵃ", f"indeks z literami: {t!r}")
t = czyt("w art. 221 ust. 2 skreśla się\nwyrazy, a w art. 221 dodaje się § 3",
         ["w art. 221 ust. 2 skreśla się"], ["wyrazy, a w art. 22", "^1", " dodaje się § 3"])
sprawdz(t == "w art. 221 ust. 2 skreśla się\nwyrazy, a w art. 22¹ dodaje się § 3", f"ten sam ciąg jako numer i indeks: {t!r}")
sprawdz(nd._wymienia(t, "22[1]") and nd._wymienia(t, "221"), "oba artykuły wymienione")
t = czyt("uchyla się art. 221; uchyla się art. 221; koniec", ["uchyla się art. 22", "^1", "; uchyla się art. 221; koniec"])
sprawdz("22¹; uchyla" in t and "221; koniec" in t, f"dwa zapisy obok siebie: {t!r}")
t = czyt("zmiana art. 221 i 5 m2 oraz pkt 1)", ["zmiana art. 221 i 5 m", "^2", " oraz pkt 1", "^3)"])
sprawdz(t == "zmiana art. 221 i 5 m2 oraz pkt 1)", f"zwykły numer, jednostka miary i przypis bez zmian: {t!r}")
t = czyt("art. 22\n1 lipca", ["art. 22"], ["^1", " lipca"])
sprawdz(t == "art. 22\n1 lipca", "mała cyfra w następnym wierszu to nie indeks")
sprawdz(nd._wstaw_indeksy("art. 221", "") is None, "brak układu: treść niesprawdzona")
t = czyt("po art. 183c dodaje się", ["po art. 18", "^3", "^c", " dodaje się"])
sprawdz(t == "po art. 18³ᶜ dodaje się" and nd._wymienia(t, "18[3c]"), f"indeks rozbity na dwa fragmenty: {t!r}")
t = czyt("„Art. 183ca. § 1.", ["„Art. 18", "^3ca", "^.", " § 1."])
sprawdz(t == "„Art. 18³ᶜᵃ. § 1.", f"mała kropka za indeksem: {t!r}")
t = czyt("w art. 221) dodaje się", ["w art. 22", "^1", "^)", " dodaje się"])
sprawdz(t == "w art. 221) dodaje się", f"odsyłacz przypisu z osobnym nawiasem: {t!r}")
t = czyt("po pkt 11 dodaje się pkt 12", ["po pkt 1", "^1", " dodaje się pkt 1", "^2"])
sprawdz(t == "po pkt 1¹ dodaje się pkt 1²", f"punkt z indeksem: {t!r}")
DWA = "zmiany: uchyla się art. 221 oraz dalsze jednostki."
t = czyt(DWA + "\n" + DWA, ["zmiany: uchyla się art. 22", "^1", " oraz dalsze jednostki."], [DWA])
sprawdz(t is None, "to samo otoczenie i dwa odczyty numeru artykułu: treść niesprawdzona")
t = czyt("lewa strona zdania art. 221 prawa strona zdania", ["lewa strona zdania art. 22", "^1", " inne słowa po numerze"],
         ["całkiem inny początek art. 221 prawa strona zdania"])
sprawdz(t is None, "strony otoczenia sobie przeczą: treść niesprawdzona")

print(f"\n{bledy} błędów" if bledy else "\nwszystko OK")
sys.exit(1 if bledy else 0)
