"""Nowelizacje bez daty w wykazie ELI w trybie domyślnym — bez sieci (metadane podstawione).

Ustawa o cudzoziemcach (DU/2013/1650) ma w wykazie „Akty zmieniające” Dz.U. 2024 poz. 1688 bez daty: wejście
w życie zależy od decyzji Komisji Europejskiej. Tryb domyślny pomijał takie wpisy, więc przy braku innych
nowelizacji pisał „nie weszła w życie żadna nowelizacja” i kod potwierdzona_wg_wykazu_eli.

    python testy/nowelizacje_bez_daty.py
"""
import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core, na_dzien as nd

bledy = 0


def sprawdz(ok: bool, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


BEZ = {"id": "DU/2024/1688"}
STARA = {"id": "DU/2020/1", "date": "2020-01-01"}
NOWA = {"id": "DU/2025/9", "date": "2025-09-01"}
PRZYSZLA = {"id": "DU/2099/9", "date": "2099-01-01"}
TJ = "2025-07-25"

t, kod, pola = core._aktualnosc_pl([STARA, BEZ], TJ)
sprawdz(kod == "nieustalona_1_nowelizacji_bez_daty", f"tylko nowelizacja bez daty: {kod}")
sprawdz(t.startswith("nieustalona") and "Dz.U. 2024 poz. 1688" in t and "nie weszła w życie żadna" not in t,
        "linia aktualności nie potwierdza i podaje adres")
sprawdz(pola.endswith("nowelizacje_bez_daty=DU/2024/1688") and "nowelizacje_po_tj=brak" in pola, "pole dla modelu")
t, kod, pola = core._aktualnosc_pl([STARA, BEZ, NOWA, PRZYSZLA], TJ)
sprawdz(kod == "nieustalona_1_nowelizacji_po_tj" and "Bez daty w wykazie ELI" in t and "Oczekuje" in t,
        "obok nowelizacji z datą i oczekującej: wymieniona osobno")
sprawdz(core._aktualnosc_pl([STARA, {**BEZ, "date": ""}, {**BEZ, "date": None}], TJ)[1]
        == "nieustalona_1_nowelizacji_bez_daty", "pusta data i null = brak daty, bez powtórzeń")
for zla in (" ", "0000-00-00", "2025-13-01", 20250901):
    sprawdz(core._aktualnosc_pl([{**BEZ, "date": zla}], TJ)[1] == "nieustalona_1_nowelizacji_bez_daty",
            f"data nieczytelna ({zla!r}) = brak daty")
t, kod, pola = core._aktualnosc_pl([STARA], TJ)
sprawdz(kod == "potwierdzona_wg_wykazu_eli" and "bez_daty" not in pola and "Bez daty" not in t,
        "same daty sprzed t.j.: bez zmian")

ODP = "📜 **X**, art. 5\n\nArt. 5. Treść.\n\n[dla modelu] zrodlo=urzedowy_html; aktualnosc=x{}; cytuj_jako=„t.j.”"
p = core._aktualnosc_pl([NOWA, PRZYSZLA, BEZ], TJ)[2]
sprawdz(nd._nowele_z_pol(ODP.format(p)) == [("DU/2025/9", "2025-09-01", False), ("DU/2099/9", "2099-01-01", True),
                                            ("DU/2024/1688", "", False)], "lista do sprawdzenia: bez daty na końcu")

META = {"DU/2013/1650": {"title": "Ustawa z dnia 12 grudnia 2013 r. o cudzoziemcach", "ELI": "DU/2013/1650"},
        "DU/2024/1688": {"title": "Ustawa z dnia 18 października 2024 r. o udziale w Systemie Wjazdu/Wyjazdu",
                         "ELI": "DU/2024/1688", "promulgation": "2024-11-19", "status": "obowiązujący",
                         "comments": "Ustawa wchodzi w życie z dniem\nokreślonym w decyzji Komisji Europejskiej" + " x" * 200}}
TEKST = ("Art. 1. W ustawie z dnia 12 grudnia 2013 r. o cudzoziemcach wprowadza się następujące zmiany: "
         "1) w art. 5 ust. 1 otrzymuje brzmienie: „1. Nowa treść.”. Art. 2. Ustawa wchodzi w życie po 14 dniach.")


async def meta(c, ident):
    return META[ident]


async def tekst(c, ident):
    return TEKST


nd._meta, nd._tekst_nowelizacji = meta, tekst
INFO = {"pub": "DU", "year": 2013, "pos": 1650, "name": "Ustawa o cudzoziemcach"}
p = core._aktualnosc_pl([BEZ], TJ)[2]
r = asyncio.run(nd.dopisz_przepisy_zmieniajace(INFO, "5", ODP.format(p)))
sprawdz("DU/2024/1688:wymienia" in r and "Nowa treść" in r, "przepis dotyczący artykułu przytoczony")
sprawdz("wykaz ELI nie podaje daty zmian tej ustawy; ogłoszona 19.11.2024" in r
        and "z dniem określonym w decyzji Komisji" in r and "…”" in r, "ogłoszenie i skrócona adnotacja ELI")
sprawdz("i nowelizacji bez daty w wykazie ELI pod kątem art. 5" in r, "nagłówek sekcji")
r = asyncio.run(nd.dopisz_przepisy_zmieniajace(INFO, "7", ODP.format(p)))
sprawdz("DU/2024/1688:nie_rozpoznano" in r, "inny artykuł: nie rozpoznano przepisu")
SZESC = [{"id": f"DU/2025/{i}", "date": "2025-09-01"} for i in range(1, 7)]
META.update({z["id"]: {"title": "Ustawa z dnia 1 sierpnia 2025 r.", "ELI": z["id"]} for z in SZESC})
r = asyncio.run(nd.dopisz_przepisy_zmieniajace(INFO, "5", ODP.format(core._aktualnosc_pl([*SZESC, BEZ], TJ)[2])))
sprawdz("pominiete_za_duzo" not in r and "DU/2025/6:wymienia" in r and "DU/2024/1688:wymienia" in r,
        "6 nowelizacji z datą i 1 bez daty: wycinki zostają")
SIEDEM = [*SZESC, {"id": "DU/2025/7", "date": "2025-09-01"}]
r = asyncio.run(nd.dopisz_przepisy_zmieniajace(INFO, "5", ODP.format(core._aktualnosc_pl([*SIEDEM, BEZ], TJ)[2])))
sprawdz("jest 7 nowelizacji, a przy 1 wykaz ELI nie podaje daty zmian" in r, "ponad limit: liczby podane osobno")
r = asyncio.run(nd.dopisz_przepisy_zmieniajace(INFO, "5", ODP.format(core._aktualnosc_pl([NOWA, BEZ, {}], "2025-10-01")[2])))
sprawdz("?:brak_identyfikatora" in r and "DU/2024/1688:wymienia" in r, "wpis bez identyfikatora nie usuwa pozostałych")
sprawdz("akt uchylony" in nd._opis_bez_daty({"status": "uchylony"}), "status uchylenia podany")

print("wszystko OK" if not bledy else f"{bledy} błędów")
sys.exit(1 if bledy else 0)
