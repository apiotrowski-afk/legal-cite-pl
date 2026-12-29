"""Ponawianie pobrania PDF z ELI — bez sieci, na atrapie HTTP.

Chwilowe 404 dla istniejącego pliku kończyło się odmową po pierwszej próbie.

    python testy/ponawianie_pdf.py
"""
import asyncio, pathlib, sys, tempfile, httpx
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import na_dzien, pdf_tj

PDF = b"%PDF-1.7 atrapa"
IDENT = "DU/2099/1"
plan: list[str] = []        # kolejne awarie; po wyczerpaniu odpowiedź poprawna
zapytania: list[str] = []
przerwy: list[float] = []
bledy = 0


def sprawdz(ok: bool, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


def handler(req):
    zapytania.append(str(req.url))
    co = plan.pop(0) if plan else "ok"
    if co == "timeout":
        raise httpx.ReadTimeout("atrapa", request=req)
    if co == "zerwane":
        raise httpx.RemoteProtocolError("atrapa", request=req)
    if co == "html":
        return httpx.Response(200, text="<html>Service Unavailable</html>")
    if co == "206":
        return httpx.Response(206, content=PDF[:8], headers={"Content-Range": f"bytes 0-7/{len(PDF)}"})
    return httpx.Response(200, content=PDF) if co == "ok" else httpx.Response(int(co))


class Mock(httpx.AsyncClient):
    def __init__(self, *a, **k):
        k["transport"] = httpx.MockTransport(handler)
        super().__init__(*a, **k)


async def bez_czekania(s):
    przerwy.append(s)


async def meta(_c, _ident):
    return {"textPDF": True, "texts": [{}]}


def ustaw(*awarie):
    plan[:] = awarie
    zapytania.clear(); przerwy.clear(); pdf_tj._odczyty.clear()
    for p in pdf_tj.CACHE_DIR.glob("*"):
        p.unlink()


async def wynik(korutyna):
    try:
        return await korutyna
    except Exception as e:
        return e


async def main():
    pdf_tj.httpx.AsyncClient = Mock
    pdf_tj.asyncio.sleep = bez_czekania
    pdf_tj._konwertuj = lambda *_: "Art. 1. Treść."
    pdf_tj._warstwa = lambda *_: "Art. 1. Treść."
    na_dzien._meta = meta
    na_dzien._warstwa_z_indeksami = lambda p: p.read_bytes().decode()
    plik = pdf_tj.CACHE_DIR / "DU_2099_1.pdf"
    odczyt = lambda: wynik(pdf_tj.odczyt(IDENT, {"announcementDate": "2099-01-01"}))
    async with Mock() as c:
        nowelizacja = lambda: wynik(na_dzien._tekst_nowelizacji(c, IDENT))
        for co in ("404", "503", "timeout", "zerwane", "html", "206"):
            for ile in (1, 2):
                ustaw(*[co] * ile)
                r = await odczyt()
                sprawdz(isinstance(r, pdf_tj.OdczytPDF) and plik.read_bytes() == PDF and len(zapytania) == ile + 1
                        and przerwy == [1, 3][:ile], f"t.j., {co} × {ile}: ponowienie daje odczyt")
                ustaw(*[co] * ile)
                r = await nowelizacja()
                sprawdz(r == PDF.decode() and len(zapytania) == ile + 1, f"nowelizacja, {co} × {ile}: ponowienie daje tekst")
            ustaw(*[co] * 3)
            r = await odczyt()
            sprawdz(isinstance(r, httpx.HTTPError) and len(zapytania) == 3 and not plik.exists() and not pdf_tj._odczyty,
                    f"t.j., {co} × 3: błąd HTTP po trzech próbach, nic w pamięci")
            r = await odczyt()
            sprawdz(isinstance(r, pdf_tj.OdczytPDF), f"t.j., {co}: następne pytanie po powrocie ELI daje odczyt")
            ustaw(*[co] * 3)
            r = await nowelizacja()
            oczekiwane = isinstance(r, httpx.HTTPError) if co in ("timeout", "zerwane") else r is None
            sprawdz(oczekiwane and len(zapytania) == 3 and not list(pdf_tj.CACHE_DIR.glob("*")),
                    f"nowelizacja, {co} × 3: treści nie sprawdzono, nic na dysku")
        ustaw()
        await odczyt()
        sprawdz(len(zapytania) == 1 and not przerwy, "bez awarii: jedno zapytanie, bez czekania")
        ustaw(*["html"] * 3)
        stan = await wynik(na_dzien._artykul(c, {}, {"html": False, "id": IDENT, "meta": {"announcementDate": ""}}, "1",
                                             na_dzien._dt.date(2099, 1, 1)))
        sprawdz(stan == ("blad", "NiePDF"), "tryb na dzień: strona błędu zamiast PDF to nieudany odczyt, nie wyjątek")
    print("wszystko OK" if not bledy else f"{bledy} błędów")
    sys.exit(1 if bledy else 0)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as kat:
        pdf_tj.CACHE_DIR = pathlib.Path(kat)
        pdf_tj.konwerter_dostepny = lambda: True
        asyncio.run(main())
