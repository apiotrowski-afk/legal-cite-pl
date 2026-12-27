"""Pytanie na dzień o artykuł, którego brzmienia nie ma — bez sieci, na atrapie HTTP (#17).

Odpowiedź „artykuł nie istniał” kończyła się gotowym cytuj_jako=„art. 9999 Kodeks cywilny w brzmieniu na dzień…”.

    python testy/na_dzien_brak_artykulu.py
"""
import asyncio, pathlib, sys, httpx
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core, na_dzien

AKT, TJ1, TJ2 = "DU/1964/93", "DU/2024/1061", "DU/2025/1071"
bledy = 0


def sprawdz(ok, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


def art(num: str, tresc: str) -> str:
    return (f'<div class="unit unit_arti" id="a{num}" data-id="arti_{num}"><b>Art.&nbsp;{num}.</b> {tresc} '
            + "Dalsze słowa przepisu. " * 100 + "</div>")


TEKSTY = {TJ1: art("1", "Zasady ogólne.") + art("5", "Nadużycie prawa."),
          TJ2: art("1", "Zasady ogólne.") + art("5", "Nadużycie prawa.") + art("7", "Dobra wiara.")}
META = {
    AKT: {"ELI": AKT, "title": "Kodeks", "entryIntoForce": "1965-01-01", "references": {
        "Inf. o tekście jednolitym": [{"id": TJ1}, {"id": TJ2}],
        "Akty zmieniające": [{"id": "DU/2024/1237", "date": "2024-08-29"}]}},
    TJ1: {"ELI": TJ1, "title": "t.j.", "textHTML": True, "announcementDate": "2024-05-09"},
    TJ2: {"ELI": TJ2, "title": "t.j.", "textHTML": True, "announcementDate": "2025-07-25"},
    "DU/2024/1237": {"ELI": "DU/2024/1237", "title": "Ustawa o zmianie", "textHTML": True,
                     "announcementDate": "2024-08-14", "promulgation": "2024-08-14", "entryIntoForce": "2024-08-29"},
}


def handler(req):
    ident = str(req.url).split("/acts/")[1]
    if ident in META:
        return httpx.Response(200, json=META[ident])
    akt = ident.removesuffix("/text.html")
    if akt in TEKSTY:
        return httpx.Response(200, text=TEKSTY[akt])
    return httpx.Response(404, text="")


class Mock(httpx.AsyncClient):
    def __init__(self, *a, **k):
        k["transport"] = httpx.MockTransport(handler)
        super().__init__(*a, **k)


na_dzien.httpx.AsyncClient = Mock
pytaj = lambda q, d: asyncio.run(na_dzien.verify_article_na_dzien(q, d))  # noqa: E731

for dzien in ("2024-06-01", "2025-01-15"):      # bez nowelizacji od t.j. i z nowelizacją
    r = pytaj("art. 9999 KC", dzien)
    sprawdz("nie ma art. 9999" in r and "cytuj_jako" not in r and "nie_cytuj=tak" in r,
            f"nieistniejący artykuł, {dzien}: bez gotowego cytatu")
r = pytaj("art. 3851 KC", "2024-06-01")
sprawdz("385[1]" in r and "nie istniał" in r, "zgubiony indeks górny: podpowiedź zapisu w nawiasie")
r = pytaj("art. 36a KC", "2024-06-01")
sprawdz("indeksem" not in r and "cytuj_jako" not in r, "numer z literą: bez podpowiedzi o indeksie")
r = pytaj("art. 5 KC", "2024-06-01")
sprawdz("Nadużycie prawa" in r and "cytuj_jako=„art. 5 Kodeks cywilny w brzmieniu na dzień 01.06.2024" in r
        and "nie_cytuj" not in r, "istniejący artykuł: cytat bez zmian")
r = pytaj("art. 7 KC", "2025-08-01")
sprawdz("Dobra wiara" in r and "cytuj_jako" in r, "artykuł z nowszego tekstu: cytat jest")
print("wszystko OK" if not bledy else f"{bledy} błędów")
sys.exit(1 if bledy else 0)
