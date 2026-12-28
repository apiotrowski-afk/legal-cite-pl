"""Akt wykonawczy, którego ustawa upoważniająca została uchylona, i nazwa tekstu bez t.j. — zgłoszenie #20.

ELI zostawia takim rozporządzeniom status „obowiązujący”. Dz.U. 2018 poz. 287 wydano na podstawie ustawy uchylonej
1.02.2018, a przepis przejściowy utrzymał je najwyżej 12 miesięcy; odpowiedź mówiła „potwierdzona”. Część z siecią.

    python testy/podstawa_prawna.py
"""
import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core, na_dzien

bledy = 0


def sprawdz(ok, opis):
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


AKTY = {"DU/2001/1": {"inForce": "NOT_IN_FORCE", "repealDate": "2018-02-01"}, "DU/2002/2": {"inForce": "NOT_IN_FORCE"},
        "DU/2003/3": {"inForce": "IN_FORCE"}}


async def _meta(c, ident):
    if ident not in AKTY:
        raise core.AwariaMetadanych(ident)
    return AKTY[ident]


def stan(podstawy, typ="Rozporządzenie"):
    return asyncio.run(core._stan_podstawy(None, {"type": typ, "references": {"Podstawa prawna": [{"id": i} for i in podstawy]}}))


stare, core._pobierz_metadane = core._pobierz_metadane, _meta
try:
    s = stan(["DU/2001/1", "DU/2001/1"])
    sprawdz(s == {"stan": "uchylona", "akty": [("DU/2001/1", "2018-02-01")]}, "jedyna podstawa uchylona")
    t, kod, pola = core._aktualnosc_pl([], "2018-01-31", s, True)
    sprawdz(t.startswith("nieustalona") and "Dz.U. 2001 poz. 1 (od 01.02.2018)" in t and "t.j." not in t
            and kod == "nieustalona_uchylona_podstawa_prawna" and "podstawa_prawna_uchylona=DU/2001/1@2018-02-01" in pola, "aktualność nieustalona, z adresem i datą")
    sprawdz(stan(["DU/2001/1", "DU/2002/2"])["stan"] == "uchylona", "wszystkie podstawy uchylone, jedna bez daty")
    sprawdz(stan(["DU/2001/1", "DU/2003/3"])["stan"] == "obowiazuje", "jedna z podstaw obowiązuje")
    s = stan(["DU/2001/1", "DU/2009/9"])
    sprawdz(s["stan"] == "nieznana" and core._aktualnosc_pl([], "2018-01-31", s)[1].startswith("nieustalona"), "awaria ELI przy podstawie: nieustalona")
    sprawdz(stan([]) is None and stan(["DU/2001/1"], "Ustawa") is None, "brak wykazu albo ustawa: bez oceny")
    sprawdz(core._aktualnosc_pl([], "2018-01-31") == core._aktualnosc_wg_zmian([], "2018-01-31"), "ustawa: ocena bez zmian")
finally:
    core._pobierz_metadane = stare


async def siec():
    r = await core.verify_article("§ 1 Dz.U. 2018 poz. 287")
    sprawdz("aktualnosc=nieustalona_uchylona_podstawa_prawna" in r and "§ 1." in r, "Dz.U. 2018 poz. 287: brzmienie podane, aktualność nieustalona")
    sprawdz("(tekst ogłoszony DU/2018/287" in r and "cytuj_jako=„tekst ogłoszony DU/2018/287”" in r and "tekst jednolity" not in r, "bez t.j.: „tekst ogłoszony”")
    r = await core.verify_article("§ 1 Dz.U. 2012 poz. 646")
    sprawdz("aktualnosc=potwierdzona" in r and "przepis_upowazniajacy=nie_sprawdzono" in r, "podstawa obowiązuje: potwierdzona z zastrzeżeniem")
    r = await core.verify_article("art. 45 u.k.k.")
    sprawdz("t.j." in r and "upowazniaj" not in r and "tekst ogłoszony" not in r, "ustawa z t.j.: bez zmian")
    for dzien, ok in (("2018-01-31", True), ("2018-02-15", False)):
        r = await na_dzien.verify_article_na_dzien("§ 1 Dz.U. 2018 poz. 287", dzien)
        sprawdz(("ustalenie=potwierdzone" in r) == ok and ("Podstawa prawna" in r) != ok, f"na dzień {dzien}: {'potwierdzone' if ok else 'nieustalone'}")


asyncio.run(siec())
print("BŁĘDÓW:", bledy)
sys.exit(1 if bledy else 0)
