"""Metadane, które nie opisują pytanego aktu — bez sieci, na atrapie HTTP.

ELI przy przeciążeniu oddaje HTTP 200 z JSON-em bez pola ELI, a błąd po jego stronie może zwrócić dane innego aktu.
Pytanie na dzień przyjmowało takie metadane i pamiętało je 6 godzin, a odczyt po adresie Dz.U. — 24 godziny.

    python testy/metadane_innego_aktu.py
"""
import asyncio, pathlib, sys, httpx
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core, na_dzien

AKT, TJ, OBCY, OBCY_TJ, ROZP = "DU/1964/93", "DU/2024/1061", "DU/1974/141", "DU/2023/1465", "DU/2020/77"
TYTUL_ROZP = "Rozporządzenie Ministra Zdrowia z dnia 3 lutego 2020 r. w sprawie fikcyjnych rejestrów badań"
bledy = 0
podmien: dict[str, list] = {}   # adres → kolejne błędne odpowiedzi
pytania: list[str] = []


def sprawdz(ok, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


def html(tresc: str) -> str:
    return (f'<div class="unit unit_arti" id="a5" data-id="arti_5"><b>Art.&nbsp;5.</b> {tresc} '
            + "Dalsze słowa przepisu. " * 200 + "</div>")


def ustawa(ident, tytul, tj):
    return {"ELI": ident, "title": tytul, "type": "Ustawa", "status": "obowiązujący", "entryIntoForce": "1965-01-01",
            "references": {"Inf. o tekście jednolitym": [{"id": tj}]}}


META = {AKT: ustawa(AKT, "Ustawa z dnia 23 kwietnia 1964 r. - Kodeks cywilny.", TJ),
        OBCY: ustawa(OBCY, "Ustawa z dnia 26 czerwca 1974 r. - Kodeks pracy.", OBCY_TJ),
        TJ: {"ELI": TJ, "title": "t.j. k.c.", "type": "Obwieszczenie", "textHTML": True, "announcementDate": "2024-05-09",
             "references": {"Tekst jednolity dla aktu": [{"id": AKT}]}},
        OBCY_TJ: {"ELI": OBCY_TJ, "title": "t.j. k.p.", "textHTML": True, "announcementDate": "2023-06-16"}}
META[ROZP] = {"ELI": ROZP, "title": TYTUL_ROZP, "type": "Rozporządzenie", "status": "obowiązujący",
              "entryIntoForce": "2020-03-01", "textHTML": True, "references": {}}
TEKST = {ROZP: html("Przepis rozporządzenia."), TJ: html("Przepis kodeksu cywilnego."), OBCY_TJ: html("Przepis kodeksu pracy.")}
BLEDNE = {"dane innego aktu": lambda i: httpx.Response(200, json=META[OBCY]),
          "tytuł bez pola ELI": lambda i: httpx.Response(200, json={"title": "Service Unavailable"}),
          "wykaz powiązań jako lista": lambda i: httpx.Response(200, json={**META[i], "references": []}),
          "HTTP 503": lambda i: httpx.Response(503, json={"error": "awaria"})}


def handler(req):
    ident = str(req.url).split("/acts/")[1]
    if ident.startswith("search"):
        return httpx.Response(200, json={"items": [{"title": TYTUL_ROZP, "year": 2020, "pos": 77, "status": "obowiązujący"}]})
    pytania.append(ident)
    if podmien.get(ident):
        return BLEDNE[podmien[ident].pop(0)](ident)
    if ident in META:
        return httpx.Response(200, json=META[ident])
    akt = ident.removesuffix("/text.html")
    return httpx.Response(200, text=TEKST[akt]) if akt != ident and akt in TEKST else httpx.Response(404, text="")


class Mock(httpx.AsyncClient):
    def __init__(self, *a, **k):
        k["transport"] = httpx.MockTransport(handler)
        super().__init__(*a, **k)


async def bez_czekania(_):
    return None

httpx.AsyncClient = Mock        # core i na_dzien biorą klienta z tego samego modułu


def czysc():
    na_dzien._akty.clear(); na_dzien._html_tj.clear(); core._akty_z_adresu.clear()
    core._tj_cache.clear(); core._cache.clear(); core._html_cache.clear(); core._rozporzadzenia.clear(); podmien.clear()


def pytaj(q: str, dzien: str | None = None) -> str:
    async def f():
        spij, core.asyncio.sleep = core.asyncio.sleep, bez_czekania
        try:
            return await (na_dzien.verify_article_na_dzien(q, dzien) if dzien else core.verify_article(q))
        except Exception as e:  # noqa: BLE001 — wyjątek zamiast odpowiedzi to też błąd testu
            return f"WYJĄTEK {type(e).__name__}"
        finally:
            core.asyncio.sleep = spij
    return asyncio.run(f())


DOBRA = "Przepis kodeksu cywilnego"
for q, dzien, adres, gdzie in (("art. 5 KC", "2024-06-01", AKT, "na dzień, ustawa"),
                               ("art. 5 KC", "2024-06-01", TJ, "na dzień, tekst jednolity"),
                               ("art. 5 Dz.U. 1964 poz. 93", None, AKT, "adres Dz.U., ustawa"),
                               ("art. 5 Dz.U. 2024 poz. 1061", None, TJ, "adres Dz.U., tekst jednolity")):
    for co in BLEDNE:
        czysc()
        podmien[adres] = [co] * 2
        r = pytaj(q, dzien)
        sprawdz(r.startswith("❌") and "etadanych" in r and "kodeksu" not in r, f"{gdzie}, {co}: odmowa ({r[:60]!r})")
        podmien.clear()
        sprawdz(DOBRA in pytaj(q, dzien), f"{gdzie}, {co}: następne pytanie bez restartu daje brzmienie")
    czysc()
    podmien[adres] = ["dane innego aktu"]
    sprawdz(DOBRA in pytaj(q, dzien), f"{gdzie}: jeden błąd naprawia ponowienie")
q = "art. 5 rozporządzenia" + TYTUL_ROZP[len("Rozporządzenie"):]
for dzien, gdzie in ((None, "tytuł rozporządzenia"), ("2024-06-01", "tytuł rozporządzenia na dzień")):
    for co in BLEDNE:
        czysc()
        podmien[ROZP] = [co] * 2
        r = pytaj(q, dzien)
        sprawdz(r.startswith("❌") and "etadanych" in r and "kodeksu" not in r, f"{gdzie}, {co}: odmowa ({r[:60]!r})")
        podmien.clear()
        r = pytaj(q, dzien)
        sprawdz("Przepis rozporządzenia" in r, f"{gdzie}, {co}: następne pytanie daje brzmienie ({r[:60]!r})")
czysc()
sprawdz("nie ma pozycji" in pytaj("art. 5 Dz.U. 2024 poz. 99999"), "nieistniejąca pozycja: dotychczasowy komunikat")
sprawdz(DOBRA in pytaj("art. 5 Dz.U. 1964 poz. 093"), "pozycja z zerem na początku")
for dzien in (None, "2024-06-01"):
    r = pytaj("art. 5 Dz.U. 1964 poz. " + "9" * 5000, dzien)
    sprawdz(r.startswith("❌"), f"numer pozycji z 5000 cyfr ({dzien or 'dziś'}): odmowa, nie wyjątek ({r[:60]!r})")
sprawdz(DOBRA in pytaj("art. 5 KC", "2024-06-01"), "poprawne metadane: brzmienie")
ile = len(pytania)
pytaj("art. 5 KC", "2024-06-01")
sprawdz(len(pytania) == ile, "poprawne metadane zostają w pamięci")
print("wszystko OK" if not bledy else f"{bledy} błędów")
sys.exit(1 if bledy else 0)
