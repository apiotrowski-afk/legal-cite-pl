"""Bezpieczeństwo odpowiedzi — bez sieci, na atrapie HTTP.

1. Tekst aktu UE z CELLAR pobieramy wyłącznie po HTTPS, także gdy CELLAR
   przekierowuje (303) na adres `http://…/cellar/…`.
2. Błąd wewnętrzny nie wycieka do klienta: odpowiedź narzędzia podaje tylko
   typ wyjątku, bez jego treści (ścieżek, adresów, szczegółów środowiska).

    python testy/https_i_bledy.py
"""
import asyncio, pathlib, sys, httpx
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core

adresy = []
DOC = "/resource/cellar/00000000-0000-0000-0000-000000000000.0018.03/DOC_1"


def handler(req):
    adresy.append(str(req.url))
    if req.url.path.startswith("/resource/celex/"):
        # zachowanie CELLAR: przekierowanie z HTTPS na HTTP
        return httpx.Response(303, headers={"location": "http://publications.europa.eu" + DOC})
    if req.url.path == DOC:
        return httpx.Response(200, text="<html><body>" + "Artykuł 1 Przedmiot. " * 200 + "</body></html>")
    return httpx.Response(404, text="brak")


class Mock(httpx.AsyncClient):
    def __init__(self, *a, **k):
        k["transport"] = httpx.MockTransport(handler)
        super().__init__(*a, **k)


async def main():
    bledy = 0

    def sprawdz(ok, opis):
        nonlocal bledy
        print("ok " if ok else "ZLE", opis); bledy += not ok

    oryginal = core.httpx.AsyncClient
    core.httpx.AsyncClient = Mock
    try:
        tekst = await core._fetch_eu({"celex": "39999R0001"})
    finally:
        core.httpx.AsyncClient = oryginal
    sprawdz(bool(tekst) and "Artykuł 1" in tekst, "CELLAR: tekst pobrany mimo przekierowania na HTTP")
    sprawdz(bool(adresy) and all(a.startswith("https://") for a in adresy),
            f"CELLAR: wszystkie zapytania po HTTPS ({len(adresy)})")
    sprawdz(any(a.endswith(DOC) for a in adresy), "CELLAR: przekierowanie wykonane pod adres HTTPS")

    # przekierowanie w pętli kończy się błędem, nie zawieszeniem
    async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda r: httpx.Response(302, headers={"location": "http://example.invalid/x"}))) as c:
        try:
            await core._get_https(c, "https://example.invalid/x")
            sprawdz(False, "pętla przekierowań → TooManyRedirects")
        except httpx.TooManyRedirects:
            sprawdz(True, "pętla przekierowań → TooManyRedirects")

    # 3xx bez Location: _fetch_eu przechodzi do kolejnego źródła zamiast przerwać
    for status in (302, 304):
        wolane = []

        def bez_location(req, status=status):
            wolane.append(str(req.url))
            if req.url.host == "eur-lex.europa.eu":
                return httpx.Response(200, text="<html><body>" + "Artykuł 1 Przedmiot. " * 800 + "</body></html>")
            return httpx.Response(status)

        class MockBez(httpx.AsyncClient):
            def __init__(self, *a, **k):
                k["transport"] = httpx.MockTransport(bez_location)
                super().__init__(*a, **k)

        core.httpx.AsyncClient = MockBez
        try:
            tekst = await core._fetch_eu({"celex": f"39999R000{status}"})
        finally:
            core.httpx.AsyncClient = oryginal
        sprawdz(bool(tekst) and any("eur-lex.europa.eu" in a for a in wolane),
                f"{status} bez Location → kolejne źródło (EUR-Lex)")

    # funkcja nie śledzi przekierowań sama, nawet gdy klient ma follow_redirects=True
    widziane = []

    def na_http(req):
        widziane.append(str(req.url))
        if req.url.path == "/start":
            return httpx.Response(302, headers={"location": "http://example.invalid/cel"})
        return httpx.Response(200, text="cel")

    async with httpx.AsyncClient(transport=httpx.MockTransport(na_http), follow_redirects=True) as c:
        await core._get_https(c, "https://example.invalid/start")
    sprawdz(all(a.startswith("https://") for a in widziane),
            "klient z follow_redirects=True: wszystkie zapytania po HTTPS")

    from legal_cite import server   # brak pakietu mcp = błąd testu, nie pominięcie
    async def awaria(_c):
        raise RuntimeError("/srv/tajne/sciezka?token=xyz")
    oryginal_va = server.core.verify_article
    server.core.verify_article = awaria
    try:
        fn = getattr(server.verify_article, "fn", server.verify_article)
        r = await fn("art. 1 KC")
    finally:
        server.core.verify_article = oryginal_va
    sprawdz(r.startswith("❌") and "RuntimeError" in r, "serwer: odmowa z typem wyjątku")
    sprawdz("/srv/tajne" not in r and "token" not in r, "serwer: treść wyjątku nie trafia do klienta")

    print("\nwszystko OK" if not bledy else f"\n{bledy} błędów")
    sys.exit(1 if bledy else 0)


asyncio.run(main())
