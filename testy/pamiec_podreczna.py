"""Pamięć podręczna długo działającej instancji — bez sieci, na atrapie HTTP i z przestawianym zegarem.

Lista tekstów jednolitych miała termin ważności, ale tekst HTML i wykaz aktów zmieniających zostawały do restartu:
nowelizacja ogłoszona po pierwszym pytaniu nie pojawiała się w odpowiedzi, a aktualność była nadal potwierdzona.
Artykuły były wybierane na dzień pierwszego pytania, więc brzmienie wchodzące w życie później też czekało na restart.

    python testy/pamiec_podreczna.py
"""
import asyncio, datetime as dt, pathlib, sys, types, httpx
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core, pdf_tj

AKT, TJ1, TJ2 = "DU/2000/1037", "DU/2024/18", "DU/2024/900"
zegar = {"s": 1000.0, "dzis": dt.date(2025, 3, 1)}
stan: dict = {}
pytania: list[str] = []
bledy = 0


def sprawdz(ok, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


def html(tresc: str) -> str:
    return f'<div class="unit unit_arti" id="a1" data-id="arti_1"><b>Art.&nbsp;1.</b> {tresc} ' + "Słowa ustawy. " * 300 + "</div>"


def handler(req):
    ident = str(req.url).split("/acts/")[1]
    pytania.append(ident)
    if stan["awaria"]:
        return httpx.Response(503, text="")
    if ident == AKT:
        return httpx.Response(200, json={"ELI": AKT, "references": {
            "Inf. o tekście jednolitym": [{"id": i} for i in stan["tj"]], "Akty zmieniające": stan["zmiany"]}})
    if ident in stan["tj"]:
        return httpx.Response(200, json={"ELI": ident, "textHTML": True, "announcementDate": stan["tj"][ident][0]})
    akt = ident.removesuffix("/text.html")
    if akt in stan["tj"] and ident != akt:
        return httpx.Response(200, text=html(stan["tj"][akt][1]))
    return httpx.Response(404, text="")


class Mock(httpx.AsyncClient):
    def __init__(self, *a, **k):
        k["transport"] = httpx.MockTransport(handler)
        super().__init__(*a, **k)


class Dzien(dt.date):
    @classmethod
    def today(cls):
        return zegar["dzis"]


async def bez_czekania(_):
    return None

core.httpx.AsyncClient = Mock
core.asyncio = types.SimpleNamespace(sleep=bez_czekania)
core.time = types.SimpleNamespace(monotonic=lambda: zegar["s"], time=lambda: zegar["s"])
INFO = core.PL_ACTS["KSH"]


def pytaj() -> str:
    return asyncio.run(core._odpowiedz_pl(INFO, "1", None, "art. 1"))


def po_godzinach(h: float) -> None:
    zegar["s"] += h * 3600


def data_z(cls_dt):
    """Moduł datetime z przestawianym „dziś”; daty z tekstu liczą się normalnie."""
    m = types.SimpleNamespace(**{n: getattr(dt, n) for n in ("timedelta", "datetime")})
    m.date = cls_dt
    return m


# --- wykaz nowelizacji i tekst HTML -------------------------------------------
core._dt = data_z(Dzien)
stan.update(awaria=False, zmiany=[], tj={TJ1: ("2023-12-07", "Brzmienie pierwsze.")})
r = pytaj()
sprawdz("Brzmienie pierwsze" in r and "potwierdzona_wg_wykazu_eli" in r, "pierwsze pytanie: brzmienie z t.j., aktualność potwierdzona")

ile = len(pytania)
stan["zmiany"] = [{"id": "DU/2025/100", "date": "2025-02-01"}]
po_godzinach(5)
pytaj()
sprawdz(len(pytania) == ile, "przed upływem 6 godzin: bez zapytań do ELI")
po_godzinach(2)
r = pytaj()
sprawdz("nieustalona_1_nowelizacji_po_tj" in r and "nowelizacje_po_tj=DU/2025/100@2025-02-01" in r
        and "Dz.U. 2025 poz. 100" in r, "po 6 godzinach: nowa nowelizacja w odpowiedzi bez restartu")
sprawdz("Brzmienie pierwsze" in r, "ten sam t.j.: brzmienie bez zmian")

stan["tj"] = {TJ1: stan["tj"][TJ1], TJ2: ("2025-02-20", "Brzmienie drugie, w razie potrzeby.")}
po_godzinach(7)
r = pytaj()
sprawdz("Brzmienie drugie" in r and "Brzmienie pierwsze" not in r and TJ2 in r and TJ1 not in r
        and "potwierdzona_wg_wykazu_eli" in r, "nowy t.j. w HTML: nowe brzmienie, źródło i aktualność")

po_godzinach(7)
stan["awaria"] = True
r = pytaj()
sprawdz(r.startswith("❌") and "Brzmienie" not in r, "awaria ELI po upływie terminu: odmowa zamiast starego wykazu")
stan["awaria"] = False
sprawdz("Brzmienie drugie" in pytaj(), "po powrocie ELI: odpowiedź bez restartu")

# --- brzmienie, które wchodzi w życie w trakcie pracy instancji (HTML) ----------
ODN = '<span class="pro-footnote">{}</span>'
KEY = "test-zmiana-dnia"
prawdziwe = core._wybierz_podjednostki_html
core._wybierz_podjednostki_html = lambda f, m, dzis, uwagi: (
    uwagi.append(f"uwaga z {dzis}") if dzis < dt.date(2025, 4, 1) else None) or f.replace(
    "X", "stare" if dzis < dt.date(2025, 4, 1) else "nowe")
surowy = html("Brzmienie X.")
a = core._jednostki_html(KEY, surowy)
sprawdz(core._jednostki_html(KEY, surowy) is a, "HTML, ten sam dzień: artykuły z pamięci")
zegar["dzis"] = dt.date(2025, 4, 1)
b = core._jednostki_html(KEY, surowy)
sprawdz("stare" in a[0][1] and "nowe" in b[0][1], "HTML, następnego dnia: brzmienie wybrane na nowo")
sprawdz(not core._uwagi_jedn.get((KEY, "1", 0)), "HTML, następnego dnia: bez uwagi z poprzedniego wyboru")
core._wybierz_podjednostki_html = prawdziwe

# --- zakres trzonu aktu nie może przejść na inny tekst pod tym samym adresem pamięci ------
zle = 0
for i in range(200):
    t = f"Art. 1. A{i:03d}. " + "x" * (5000 + 10 * i) + " Art. 2. B. " + "y" * 4000
    zle += core._trzon_aktu(t) != (0, t.index("Art. 2.") + 4000)
    del t
sprawdz(not zle, f"zakres trzonu liczony dla właściwego tekstu ({zle} pomyłek na 200)")

# --- to samo w odczycie PDF: konwersja z pamięci, brzmienia na bieżący dzień -----------------
MD = "# Ustawa\n\nArt. 1. Treść."
wybory: list[dt.date] = []


def jednostki_md(md, przypisy, dzis=None):
    wybory.append(dzis)
    return [pdf_tj.Jednostka("1", "1", "stare" if dzis < dt.date(2025, 4, 1) else "nowe", [], None)], True


pdf_tj._dt = data_z(Dzien)
pdf_tj.jednostki_md = jednostki_md
zegar["dzis"] = dt.date(2025, 3, 31)
pdf_tj._odczyty["DU/2025/1"] = pdf_tj.OdczytPDF(
    "DU/2025/1", "", "", "2025-01-01", "", "", None, jednostki_md(MD, {}, zegar["dzis"])[0], {}, True, [], bytearray(),
    md=MD, dzien=zegar["dzis"])
ile = len(pytania)
c = asyncio.run(pdf_tj.odczyt("DU/2025/1"))
sprawdz(c.jednostki[0].tekst == "stare" and len(wybory) == 1, "PDF, ten sam dzień: artykuły z pamięci")
zegar["dzis"] = dt.date(2025, 4, 1)


async def dwa_naraz():
    return await asyncio.gather(pdf_tj.odczyt("DU/2025/1"), pdf_tj.odczyt("DU/2025/1"))

d, e = asyncio.run(dwa_naraz())
sprawdz(d.jednostki[0].tekst == "nowe" and d is e and len(wybory) == 2 and len(pytania) == ile,
        "PDF, następnego dnia: brzmienie na nowo, raz i bez pobierania pliku")
sprawdz(c.jednostki[0].tekst == "stare", "PDF: odpowiedź w toku zachowuje swój odczyt")

print("wszystko OK" if not bledy else f"{bledy} błędów")
sys.exit(1 if bledy else 0)
