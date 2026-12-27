"""Awaria metadanych ELI — bez sieci, na atrapie HTTP.

Jeden nieudany odczyt metadanych k.c. dawał art. 118 w brzmieniu z 1964 r. jako „tekst urzędowy”, z aktualnością
potwierdzoną: pusta lista tekstów jednolitych wyglądała jak akt bez t.j., więc zostawał oryginał z dnia ogłoszenia,
a jego tekst trafiał do pamięci podręcznej bez terminu ważności.

    python testy/awaria_metadanych.py
"""
import asyncio, pathlib, sys, httpx
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core

AKT, TJ, STARSZY = "DU/1964/93", "DU/2024/1061", "DU/2023/1610"
psuj: dict[str, list] = {}      # adres → kolejne awarie: "timeout" | "503" | "404" | "zla_tresc" | "tytul_bledu" | "obcy_eli" | "zle_relacje" | "puste_relacje"
TRESCI = {"zla_tresc": lambda i: {"error": "awaria"},
          "tytul_bledu": lambda i: {"title": "Service Unavailable", "status": 503},
          "obcy_eli": lambda i: {"ELI": "DU/2000/1", "announcementDate": "2000-01-01"},
          "zle_relacje": lambda i: {"ELI": i, "references": ["awaria"]},
          "puste_relacje": lambda i: {"ELI": i, "references": []}}
bez_daty_tj = False
bledy = 0


def sprawdz(ok: bool, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


def html(tresc: str) -> str:
    return ('<div class="unit unit_arti" id="a1" data-id="arti_118"><b>Art.&nbsp;118.</b> '
            + f"{tresc} " * 120 + "</div>")


def handler(req):
    ident = str(req.url).split("/acts/")[1]
    if psuj.get(ident):
        co = psuj[ident].pop(0)
        if co == "timeout":
            raise httpx.ReadTimeout("atrapa", request=req)
        if co in TRESCI:
            return httpx.Response(200, json=TRESCI[co](ident))
        return httpx.Response(int(co), json={"error": "awaria"})
    return {
        AKT: httpx.Response(200, json={"ELI": AKT, "announcementDate": "1964-04-23", "textHTML": True, "references": {
            "Inf. o tekście jednolitym": [{"id": TJ}, {"id": STARSZY}],
            "Akty zmieniające": [{"id": "DU/2018/1104", "date": "2018-07-09"}]}}),
        TJ: httpx.Response(200, json={"ELI": TJ, "announcementDate": "" if bez_daty_tj else "2024-05-09", "textHTML": True}),
        STARSZY: httpx.Response(200, json={"ELI": STARSZY, "announcementDate": "2023-07-28", "textHTML": True}),
        f"{AKT}/text.html": httpx.Response(200, text=html("Termin wynosi lat dziesięć.")),
        f"{TJ}/text.html": httpx.Response(200, text=html("Termin wynosi sześć lat.")),
    }.get(ident, httpx.Response(404, text=""))


class Mock(httpx.AsyncClient):
    def __init__(self, *a, **k):
        k["transport"] = httpx.MockTransport(handler)
        super().__init__(*a, **k)


async def bez_czekania(_):
    return None


core.httpx.AsyncClient = Mock
INFO = core.PL_ACTS["KC"]
KLUCZ = core._klucz_pl(INFO)


def czysc():
    for slownik in (core._tj_cache, core._cache, core._html_cache, core._zrodlo):
        slownik.pop(KLUCZ, None)


async def pytaj():
    return await core._odpowiedz_pl(INFO, "118", None, "art. 118")


async def main():
    global bez_daty_tj
    core.asyncio.sleep, spij = bez_czekania, core.asyncio.sleep
    try:
        for adres, nazwa in ((AKT, "ustawa"), (TJ, "najnowszy t.j.")):
            for co in ("timeout", "503", "404", *TRESCI):
                czysc()
                psuj.clear()
                psuj[adres] = [co] * 2
                r = await pytaj()
                sprawdz(r.startswith("❌") and "metadanych" in r and "dziesięć" not in r and "sześć" not in r,
                        f"{nazwa}, {co}: odmowa bez brzmienia")
                sprawdz(not any(KLUCZ in d for d in (core._tj_cache, core._cache, core._html_cache)),
                        f"{nazwa}, {co}: nic w pamięci podręcznej")
                psuj.clear()
                r = await pytaj()
                sprawdz(r.startswith("📜") and "sześć lat" in r and "dziesięć" not in r and TJ in r,
                        f"{nazwa}, {co}: po powrocie API aktualne brzmienie bez restartu")
            for co in ("timeout", "503", "zla_tresc"):
                czysc()
                psuj.clear()
                psuj[adres] = [co]
                r = await pytaj()
                sprawdz("sześć lat" in r and "potwierdzona_wg_wykazu_eli" in r, f"{nazwa}, pojedynczy {co}: pomaga ponowienie")
        czysc()
        psuj.clear()
        bez_daty_tj = True
        r = await pytaj()
        sprawdz("Aktualność: nieustalona" in r and "aktualnosc=nieustalona_brak_daty_tj" in r,
                "HTML bez daty t.j.: aktualność nieustalona w tekście i w polach")
    finally:
        core.asyncio.sleep = spij
    t, kod, _ = core._aktualnosc_pl([], "")
    sprawdz(kod == "nieustalona_brak_daty_tj" and t.startswith("nieustalona"), "brak daty t.j.: aktualność nieustalona")
    for zla in ("2025-13-01", "0000-00-00", "wkrótce", None):
        kod = core._aktualnosc_pl([{"id": "DU/2025/1", "date": "2025-02-01"}], zla)[1]
        sprawdz(kod == "nieustalona_brak_daty_tj", f"nieczytelna data t.j. ({zla}): aktualność nieustalona")
    p = core._aktualnosc_pl([{"id": "DU/2024/1688"}], "")[2]
    sprawdz("nowelizacje_bez_daty=DU/2024/1688" in p and "nowelizacje_po_tj=brak" not in p,
            "brak daty t.j.: znana nowelizacja bez daty zostaje w polach")
    print("wszystko OK" if not bledy else f"{bledy} błędów")
    sys.exit(1 if bledy else 0)


asyncio.run(main())
