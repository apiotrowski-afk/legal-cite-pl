"""Uchylenie aktu UE — bez sieci: relacja „repeals” z CELLAR (data skutku, rola),
odmowa przy uchyleniu pełnym, ostrzeżenie przy częściowym, kod ze słownika (CCD)
pod tą samą kontrolą co numer i CELEX. Dane syntetyczne o strukturze odpowiedzi
CELLAR (SPARQL)."""
import asyncio
import datetime as dt
import pathlib
import sys
import unittest.mock as mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(errors="replace")
import httpx
from legal_cite import core, na_dzien

bledy = 0


def sprawdz(ok: bool, opis: str) -> None:
    global bledy
    print(("ok  " if ok else "BŁĄD ") + opis)
    bledy += not ok


AP = "{AP|http://publications.europa.eu/resource/authority/fd_375/AP}"
A = "{A|http://publications.europa.eu/resource/authority/fd_375/A}"


def sparql(wiersze):
    async def f(q):
        return wiersze if "repeals" in q else []
    return f


async def uchylenia(wiersze):
    meta = {"32008L0048": {}, "32016R0679": {}}
    with mock.patch.object(core, "_sparql", sparql(wiersze)):
        await core._uchylenia_ue(meta)
    return meta


async def main():
    # 1. relacja z CELLAR → (CELEX aktu uchylającego, data skutku, pełne)
    # układ jak w CELLAR dla 2008/48/WE: adnotacja z datą i rolą AP + wiersz bez adnotacji
    m = await uchylenia([
        {"celex": "32008L0048", "uchyla": "32023L2225", "x": "ax1", "od": "2026-11-20", "rola": AP},
        {"celex": "32008L0048", "uchyla": "32023L2225"}])
    sprawdz(m["32008L0048"]["uchylenia"] == [("32023L2225", dt.date(2026, 11, 20), False)],
            "2008/48/WE: jedno uchylenie częściowe z datą, wiersz bez adnotacji pominięty")
    sprawdz(m["32016R0679"]["uchylenia"] == [], "akt bez uchylenia — pusta lista")
    # data i rola z różnych adnotacji nie łączą się w pełne uchylenie z datą
    m = await uchylenia([
        {"celex": "32008L0048", "uchyla": "32030L0001", "x": "ax1", "od": "2030-07-01"},
        {"celex": "32008L0048", "uchyla": "32030L0001", "x": "ax2", "rola": A}])
    sprawdz(m["32008L0048"]["uchylenia"] == [("32030L0001", dt.date(2030, 7, 1), False),
                                             ("32030L0001", None, True)],
            "data bez roli i rola A bez daty — dwa osobne zdarzenia, bez pełnego z datą")
    sprawdz(core._odmowa_uchylenia("D", "32008L0048", m["32008L0048"]["uchylenia"],
                                   dt.date(2031, 1, 1)) is None,
            "rola A bez daty skutku — bez odmowy")
    # częściowe wcześniej, pełne później — po późniejszej dacie odmowa
    m = await uchylenia([
        {"celex": "32008L0048", "uchyla": "32030L0001", "x": "ax1", "od": "2030-01-01", "rola": AP},
        {"celex": "32008L0048", "uchyla": "32030L0001", "x": "ax2", "od": "2032-01-01", "rola": A}])
    u = m["32008L0048"]["uchylenia"]
    sprawdz(core._odmowa_uchylenia("D", "32008L0048", u, dt.date(2031, 1, 1)) is None
            and "od 01.01.2032" in (core._odmowa_uchylenia("D", "32008L0048", u, dt.date(2032, 1, 1)) or ""),
            "AP wcześniej, A później — odmowa dopiero od daty pełnego uchylenia")
    m = await uchylenia([{"celex": "32008L0048", "uchyla": "32023L2225"}])
    sprawdz(m["32008L0048"]["uchylenia"] == [("32023L2225", None, False)],
            "relacja bez adnotacji — zdarzenie bez daty")
    for zle, opis in (([{"celex": "32008L0048", "uchyla": "32023L2225", "x": "a", "od": "zła data"}],
                       "zła data"), ([{"celex": "32008L0048"}], "brak pola „uchyla”")):
        m = await uchylenia(zle)
        sprawdz(m["32008L0048"]["uchylenia"] is None, f"niepoprawna odpowiedź CELLAR ({opis}) — status nieustalony")

    for wyjatek in (httpx.ConnectError("brak sieci"), ValueError("zły JSON"), KeyError("results")):
        async def awaria(q, wyjatek=wyjatek):
            raise wyjatek
        meta = {"32008L0048": {}}
        with mock.patch.object(core, "_sparql", awaria):
            await core._uchylenia_ue(meta)
        sprawdz(meta["32008L0048"]["uchylenia"] is None,
                f"CELLAR: {type(wyjatek).__name__} — uchylenia nieustalone (None)")
    sprawdz(core._wartosci_celex(["32008L0048", 'x" } ?a ?b ?c {']) ==
            '"32008L0048"^^<http://www.w3.org/2001/XMLSchema#string>',
            "VALUES: odrzucenie niedozwolonych znaków i próby wstrzyknięcia do zapytania")

    # 2. _wynik_ue: pełne uchylenie po dacie skutku = odmowa, przed nią i częściowe = akt
    baza = {"tytul": "Dyrektywa 2008/48/WE", "obowiazuje": True, "typy": {"DIR"},
            "od": dt.date(2008, 6, 11), "do": dt.date(9999, 12, 31)}
    pelne = {**baza, "uchylenia": [("32023L2225", dt.date(2026, 11, 20), True)]}
    czesc = {**baza, "uchylenia": [("32023L2225", dt.date(2026, 11, 20), False)]}
    w = core._wynik_ue("32008L0048", pelne, nazwa="Dyrektywa 2008/48/WE")
    sprawdz(isinstance(w, str) and "uchylony od 20.11.2026 przez 32023L2225" in w and "na_dzien" in w,
            "pełne uchylenie (dziś) — odmowa z aktem uchylającym i wskazaniem na_dzien")
    w = core._wynik_ue("32008L0048", pelne, dzien=dt.date(2026, 11, 19))
    sprawdz(isinstance(w, dict), "pełne uchylenie, dzień przed skutkiem — akt podany")
    w = core._wynik_ue("32008L0048", pelne, dzien=dt.date(2026, 11, 20))
    sprawdz(isinstance(w, str) and "20.11.2026 już nie obowiązywał" in w, "pełne uchylenie w dniu skutku — odmowa")
    w = core._wynik_ue("32008L0048", czesc)
    sprawdz(isinstance(w, dict) and w["uchylenia"] == czesc["uchylenia"],
            "uchylenie częściowe — akt podany z listą uchyleń")
    w = core._wynik_ue("32008L0048", baza)
    sprawdz(isinstance(w, dict) and w["uchylenia"] is None,
            "metadane bez informacji o uchyleniach (na_dzien: akt nieznany CELLAR) — status nieustalony")

    # 3. kod ze słownika (CCD) przechodzi kontrolę statusu
    async def meta_pelne(c):
        return {"32008L0048": pelne}
    with mock.patch.object(core, "_metadane_ue", meta_pelne):
        w = await core.verify_article("art. 10 CCD")
    sprawdz(w.startswith("❌") and "uchylony od 20.11.2026" in w, "CCD przy pełnym uchyleniu — odmowa, jak CELEX")
    przekazane = {}

    async def odp(info, *a, **k):
        przekazane.update(info)
        return "📜 tekst"
    for wyjatek in (httpx.ConnectError("brak sieci"), ValueError("zły JSON")):
        async def meta_awaria(c, wyjatek=wyjatek):
            raise wyjatek
        przekazane.clear()
        with mock.patch.object(core, "_metadane_ue", meta_awaria), mock.patch.object(core, "_odpowiedz_eu", odp):
            await core.verify_article("art. 10 CCD")
        sprawdz(przekazane.get("uchylenia", "brak") is None,
                f"CCD, metadane: {type(wyjatek).__name__} — tekst ze statusem nieustalonym, nie bez kontroli")

    # 4. _odpowiedz_eu: ostrzeżenie i kod aktualności
    async def wersja(celex, dzien=None):
        return {"celex": celex, "data": None, "blad": False, "zmieniajace": []}
    async def tekst(info):
        return "Artykuł 10 Forma umowy 1. Umowy sporządza się na trwałym nośniku. Artykuł 11 Inny."
    with mock.patch.object(core, "_wersja_eu", wersja), mock.patch.object(core, "_fetch_eu", tekst):
        info = {"celex": "32008L0048", "name": "Dyrektywa 2008/48/WE"}
        przypadki = (
            ([("32023L2225", dt.date(2026, 11, 20), False)], None, "nieustalona_uchylenie", "⚠ UCHYLENIE"),
            ([("32023L2225", None, False)], None, "nieustalona_uchylenie_bez_daty",
             "nie udało się ustalić daty jej skutku"),
            ([("32023L2225", dt.date(2026, 11, 20), False)], dt.date(2026, 11, 19), "potwierdzona_wg_cellar",
             "Uchylenie po 19.11.2026: 32023L2225 (od 20.11.2026)"),
            ([("32099L0001", dt.date(2099, 1, 1), False)], None, "potwierdzona_wg_cellar",
             "Uchylenie jeszcze nieobowiązujące: 32099L0001 (od 01.01.2099)"),
            (None, None, "nieustalona_blad_cellar", "nie udało się ustalić w CELLAR informacji o uchyleniach"),
            ([], None, "potwierdzona_wg_cellar", "Treść"))
        for uch, dzien, kod, fragment in przypadki:
            w = await core._odpowiedz_eu({**info, "uchylenia": uch}, "10", None, "art. 10", dzien)
            sprawdz(f"aktualnosc={kod};" in w and fragment.replace("Treść", "trwałym nośniku") in w
                    and ("⚠ UCHYLENIE" in w) == kod.startswith("nieustalona_uchylenie")
                    and ("akt uchylony" in w) == (kod == "nieustalona_uchylenie"),
                    f"aktualność {kod}: {fragment[:40]}")
        w = await core._odpowiedz_eu(info, "10", None, "art. 10")
        sprawdz("aktualnosc=potwierdzona_wg_cellar;" in w, "akt bez klucza uchylenia (traktat) — bez zmian")
        # wynik z pamięci aktów sprzed dnia skutku pełnego uchylenia — odmowa i tak
        w = await core._odpowiedz_eu({**info, "uchylenia": [("32023L2225", dt.date(2026, 11, 20), True)]},
                                     "10", None, "art. 10")
        sprawdz(w.startswith("❌") and "uchylony od 20.11.2026" in w,
                "pełne uchylenie po zapisie w pamięci aktów — odmowa przy odpowiedzi")

    # 5. na dzień: ta sama kontrola dla kodu ze słownika
    async def meta_czesc(c):
        return {"32008L0048": czesc}
    with mock.patch.object(core, "_metadane_ue", meta_czesc):
        w = await na_dzien._akt_ue_na_dzien("CCD", dt.date(2026, 12, 1))
    sprawdz(isinstance(w, dict) and w["uchylenia"] == czesc["uchylenia"], "na_dzien: CCD z listą uchyleń")


asyncio.run(main())
print(f"\n{'OK' if not bledy else f'BŁĘDY: {bledy}'}")
sys.exit(1 if bledy else 0)
