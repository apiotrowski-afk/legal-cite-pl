"""Dodatek „przepisy zmieniające” (etap 1) — bez sieci: podmienione `_meta` i `_tekst_nowelizacji`.

Sprawdza zachowanie, nie parser: awaria jednej nowelizacji nie przerywa następnych, chwilowy błąd pobrania nie
trafia do pamięci podręcznej, akt inny niż ustawa jest oznaczony jako nieobsługiwany, budżet czasu, odpowiedź
główna zostaje nietknięta.

    python testy/przepisy_zmieniajace_dodatek.py
"""
import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import na_dzien as nd

bledy = 0


def sprawdz(ok: bool, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


INFO = {"pub": "DU", "year": 2020, "pos": 1, "name": "Ustawa fikcyjna"}
ODP = ("📄 **Ustawa fikcyjna**, art. 5\n(t.j.)\nAktualność: nieustalona\n\nArt. 5. Treść.\n\n[dla modelu] zrodlo=x; "
       "nowelizacje_po_tj=DU/2026/10@2026-03-01,DU/2026/20@2026-04-01,DU/2026/30@2026-05-01; nowelizacje_oczekujace=brak; cytuj_jako=„x”")
TEKST_OK = ("W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach wprowadza się następujące zmiany: "
            "1) w art. 5 skreśla się ust. 2. Art. 2. Ustawa wchodzi w życie.")


def przygotuj(monkey, tytul="Ustawa z dnia 1 lutego 2020 r. o fikcyjnych rejestrach", teksty=None, opoznienie=0.0):
    nd._segmenty.clear()
    nd._segmenty_tematu.clear()
    wywolania = []

    async def _meta(c, ident):
        return {"title": tytul, "textHTML": True} if ident == "DU/2020/1" else {"textHTML": True}

    async def _tekst(c, ident):
        wywolania.append(ident)
        d = opoznienie.get(ident, 0) if isinstance(opoznienie, dict) else opoznienie
        if d:
            await asyncio.sleep(d)
        t = (teksty or {}).get(ident, TEKST_OK)
        if isinstance(t, Exception):
            raise t
        return t
    nd._meta, nd._tekst_nowelizacji = _meta, _tekst
    return wywolania


def uruchom(**kw):
    wyw = przygotuj(None, **{k: v for k, v in kw.items() if k in ("tytul", "teksty", "opoznienie")})
    return asyncio.run(nd.dopisz_przepisy_zmieniajace(INFO, "5", ODP)), wyw


# 1. awaria jednej nowelizacji (OSError) nie przerywa następnych; odpowiedź główna nietknięta
wynik, wyw = uruchom(teksty={"DU/2026/20": OSError("pdftotext")})
sprawdz("Art. 5. Treść." in wynik and wynik.count("• Dz.U.") == 3, "3 wiersze mimo OSError w środkowej nowelizacji; treść główna zachowana")
sprawdz("niesprawdzona (OSError)" in wynik and "DU/2026/20:blad" in wynik and "DU/2026/30:wymienia" in wynik, "awaria oznaczona osobno, następna odczytana")
# 2. chwilowy błąd nie trafia do cache; ponowna próba pobiera od nowa
nd._segmenty.clear()
przygotuj(None, teksty={"DU/2026/10": None})
r1 = asyncio.run(nd.dopisz_przepisy_zmieniajace(INFO, "5", ODP))
sprawdz(not any(k[0] == "DU/2026/10" for k in nd._segmenty_tematu) and "DU/2026/10:nieodczytana" in r1, "brak dokumentu nie jest zapamiętany")
# 3. akt inny niż ustawa
wynik, _ = uruchom(tytul="Rozporządzenie Ministra Fikcji z dnia 1 lutego 2020 r. w sprawie czegoś")
sprawdz("tylko ustawy" in wynik and "nieobslugiwane_nie_ustawa" in wynik and "Art. 5. Treść." in wynik, "rozporządzenie: nieobsługiwane, odpowiedź główna zostaje")
# 4. budżet czasu: odczyt się ZACZYNA i jest przerwany w trakcie; wynik już uzyskany zostaje
nd._BUDZET_S = 2.0
wynik, wyw = uruchom(opoznienie={"DU/2026/20": 3.0})
sprawdz(wyw[:2] == ["DU/2026/10", "DU/2026/20"] and "DU/2026/30" not in wyw, f"odczyt rozpoczęty i przerwany, trzeci nie ruszył: {wyw}")
sprawdz("DU/2026/10:wymienia" in wynik and "DU/2026/20:limit_czasu" in wynik and "DU/2026/30:limit_czasu" in wynik,
        "uzyskany wynik zachowany, przerwana i nieodczytana oznaczone limitem czasu")
nd._BUDZET_S = 75.0
# 5. poprawny przebieg: link, źródło, zastrzeżenie o datach i brzmieniu
wynik, _ = uruchom()
sprawdz("wykazu ELI" in wynik and "text.pdf" in wynik and "NIE ustalam" in wynik and "terminu wejścia w życie przytoczonego przepisu nie ustalono" in wynik and "jeszcze nie obowiązuje" not in wynik,
        "wiersz: data wg ELI bez przesądzania terminu, link do pełnego tekstu, uwaga końcowa")
sprawdz("DU/2026/10:wymienia" in wynik and wynik.rstrip().split("[dla modelu]")[1].startswith(" przepisy_zmieniajace="), "pole [dla modelu] z kodami")
# 5b. cache trybu na_dzień (ten sam klucz, segment bez przedmiotu) nie jest brany przez dodatek
nd._segmenty.clear(); nd._segmenty_tematu.clear()
wyw = przygotuj(None)
nd._segmenty[("DU/2026/10", "DU/2020/1")] = "W ustawie z dnia 1 lutego 2020 r. o ZUPEŁNIE INNEJ wprowadza się: 1) w art. 5 dodaje się ust. 9."
w2 = asyncio.run(nd.dopisz_przepisy_zmieniajace(INFO, "5", ODP))
sprawdz("DU/2026/10" in wyw and "ZUPEŁNIE" not in w2, "cache na_dzień nie podmienia segmentu dodatku (pobrano od nowa)")
# 6. za dużo nowelizacji → odesłanie bez obietnicy
dlugie = ODP.replace("DU/2026/10@2026-03-01,", ",".join(f"DU/2026/{n}@2026-03-01" for n in range(40, 48)) + ",")
przygotuj(None)
wynik = asyncio.run(nd.dopisz_przepisy_zmieniajace(INFO, "5", dlugie))
sprawdz("możesz użyć verify_article z na_dzien" in wynik and "pominiete_za_duzo" in wynik and "poda verify_article" not in wynik, "za dużo nowelizacji: bez bezwarunkowej obietnicy")

# 7. opakowanie w core: dowolny wyjątek (także OSError) zostawia odpowiedź z adnotacją
from legal_cite import core
async def _pada(info, art, wynik):
    raise OSError("x")
nd.dopisz_przepisy_zmieniajace = _pada
w = asyncio.run(core._z_przepisami_zmieniajacymi(INFO, "5", ODP))
sprawdz("Art. 5. Treść." in w and "nie sprawdzono" in w and "blad_dodatku" in w, "wyjątek w dodatku: odpowiedź główna + adnotacja o niewykonanym sprawdzeniu")

# 8. rzeczywisty `_meta` z atrapą HTTP: 503 z poprawnym JSON-em nie trafia do pamięci podręcznej
import httpx
import importlib
nd = importlib.reload(nd)   # przywraca oryginalne _meta / _tekst_nowelizacji
stan = {"n": 0}


def handler(request):
    stan["n"] += 1
    if stan["n"] <= 2:   # pobranie i jego ponowienie
        return httpx.Response(503, json={"error": "tymczasowa awaria"})
    return httpx.Response(200, json={"ELI": "DU/2020/1", "title": "Ustawa z dnia 1 lutego 2020 r. o fikcyjnych rejestrach"})


async def _meta_dwa_razy():
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        try:
            await nd._meta(c, "DU/2020/1")
            pierwszy = "ok"
        except nd.core.AwariaMetadanych:
            pierwszy = "blad"
        return pierwszy, (await nd._meta(c, "DU/2020/1"))["title"]
pierwszy, tytul = asyncio.run(_meta_dwa_razy())
sprawdz(pierwszy == "blad" and tytul.startswith("Ustawa") and stan["n"] == 3, "503 nie jest zapamiętane: druga próba pobiera od nowa")

# 9. HTTP 200 z błędnym obiektem metadanych w ścieżce historycznej nie wywraca `_nowelizacje`
def h200(request):
    return httpx.Response(200, json={"error": "tymczasowa awaria"})


async def _nowelizacje_z_bledem():
    nd._akty.clear()
    meta = {"title": "Ustawa z dnia 1 lutego 2020 r. o fikcyjnych rejestrach",
            "references": {"Akty zmieniające": [{"id": "DU/2026/10", "date": "2026-03-01"}]}}
    import datetime as dt
    async with httpx.AsyncClient(transport=httpx.MockTransport(h200)) as c:
        return await nd._nowelizacje(c, meta, dt.date(2026, 1, 1), dt.date(2026, 12, 1), "5", sprawdzaj=True)
try:
    lista = asyncio.run(_nowelizacje_z_bledem())
    sprawdz(len(lista) == 1 and lista[0]["wymienia"] is None, "HTTP 200 z błędnymi metadanymi: nowelizacja niesprawdzona, bez wyjątku")
except Exception as e:  # noqa: BLE001
    sprawdz(False, f"wyjątek wydostał się z _nowelizacje: {type(e).__name__}")

# 10. „brak fragmentu” w cache dodatku ma krótki TTL (strona błędu z HTTP 200 nie zatruwa do restartu)
nd = importlib.reload(nd)
nd._segmenty_tematu[("DU/2026/10", "DU/2020/1", "o fikcyjnych rejestrach")] = (nd.time.monotonic() - nd._TTL_BRAKU - 1, None)
wyw = przygotuj(None)
nd._segmenty_tematu[("DU/2026/10", "DU/2020/1", "o fikcyjnych rejestrach")] = (nd.time.monotonic() - nd._TTL_BRAKU - 1, None)
w3 = asyncio.run(nd.dopisz_przepisy_zmieniajace(INFO, "5", ODP))
sprawdz("DU/2026/10" in wyw and "DU/2026/10:wymienia" in w3, "przeterminowany „brak fragmentu” pobrany ponownie")

print("\nbłędów:", bledy)
sys.exit(1 if bledy else 0)
