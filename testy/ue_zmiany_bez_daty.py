"""Akt zmieniający UE bez daty wejścia w życie w CELLAR — bez sieci, na podmienionych odpowiedziach.

CELLAR nie zawsze podaje datę przy relacji zmieniającej (np. sprostowania 32004R0852R(13), 32016R0791R(01)), a narzędzie
pomijało takie akty i pisało, że żaden akt zmieniający nie wszedł w życie.

    python testy/ue_zmiany_bez_daty.py
"""
import asyncio, datetime as dt, pathlib, sys, unittest.mock as mock
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core

AKT, SKONS = "32010R0001", "02010R0001-20200101"
SPROST, PROJEKT = f"{AKT}R(01)", "52009PC0121"
TEKST = "Artykuł 1\nTreść artykułu pierwszego.\nArtykuł 2\nTreść artykułu drugiego.\n"
bledy = 0


def sprawdz(ok, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


def pytaj(zmiany, skons=True, dzien=None) -> str:
    async def sparql(q):
        if "amends" in q:
            return [{"celex": c, **({"eif": d} if d else {})} for c, d in zmiany]
        return [{"celex": SKONS}] if skons else []

    async def tekst(info):
        return TEKST
    core._wersje_eu.clear()
    with mock.patch.object(core, "_sparql", sparql), mock.patch.object(core, "_fetch_eu", tekst):
        return asyncio.run(core._odpowiedz_eu({"celex": AKT, "name": "Akt fikcyjny", "uchylenia": []},
                                              "1", None, "art. 1", dzien))


for skons in (True, False):
    for dzien in (None, dt.date(2021, 1, 1)):
        gdzie = f"{'skonsolidowany' if skons else 'pierwotny'}, {dzien or 'dziś'}"
        r = pytaj([(SPROST, None)], skons, dzien)
        sprawdz("aktualnosc=nieustalona_zmiany_bez_daty" in r and SPROST in r and "nie wszedł w życie żaden" not in r
                and "Treść artykułu pierwszego" in r, f"{gdzie}: brzmienie z aktualnością nieustaloną i nazwą aktu")
        r = pytaj([(PROJEKT, None)], skons, dzien)
        sprawdz("aktualnosc=potwierdzona_wg_cellar" in r, f"{gdzie}: projekt Komisji niczego nie zmienił")
        sprawdz("aktualnosc=potwierdzona_wg_cellar" in pytaj([], skons, dzien), f"{gdzie}: brak aktów zmieniających")
r = pytaj([("32020R0009", "2020-06-01"), (SPROST, None)])
sprawdz("aktualnosc=nieustalona_1_aktow_zmieniajacych_po_wersji" in r and "32020R0009" in r and SPROST in r,
        "akt późniejszy od wersji i akt bez daty: wymienione oba")
r = pytaj([("32019R0009", "2019-06-01"), (SPROST, None)])
sprawdz("aktualnosc=nieustalona_zmiany_bez_daty" in r and "32019R0009" not in r, "akt sprzed wersji i akt bez daty")
r = pytaj([("32019R0009", "2019-06-01"), ("32019R0009", "0000-00-00")])
sprawdz("aktualnosc=nieustalona_zmiany_bez_daty" in r, "druga, nieczytelna data tego samego aktu: nieustalona")
r = pytaj([("32090R0009", "2090-01-01"), (SPROST, None)])
sprawdz("aktualnosc=nieustalona_zmiany_bez_daty" in r and "od 01.01.2090" in r, "akt przyszły nadal wymieniony")
print("wszystko OK" if not bledy else f"{bledy} błędów")
sys.exit(1 if bledy else 0)
