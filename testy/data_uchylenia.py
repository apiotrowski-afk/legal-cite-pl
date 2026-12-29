"""Uchylenie artykułu z innym terminem niż data nowelizacji w wykazie ELI — bez sieci, na atrapach.

Dz.U. 2023 poz. 240 ma w wykazie datę 21.02.2023, a przepisy o telepracy (rozdział IIb k.p.) uchyliła dopiero
7.04.2023. Pytanie o dzień pomiędzy dawało „artykuł nie obowiązuje”.

    python testy/data_uchylenia.py
"""
import asyncio, datetime as dt, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import na_dzien as nd

D = dt.date
bledy = 0
W = "W ustawie z dnia 23 kwietnia 1964 r. - Kodeks cywilny (Dz. U. poz. 93) wprowadza się następujące zmiany: "
BAZA = {"id": "DU/2025/9", "data": D(2025, 1, 1), "html": True, "pdf": False, "meta": {}, "pierwotny": False}
NAST = {**BAZA, "id": "DU/2027/9", "data": D(2027, 1, 1)}
AKTY: dict[str, tuple[str, str, str, list]] = {}     # adres → treść, wejście, ogłoszenie, akty zmieniające


def sprawdz(ok: bool, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


async def meta(_c, ident):
    _, wejscie, ogloszenie, zmiany = AKTY[ident]
    return {"ELI": ident, "title": f"Ustawa z dnia 5 stycznia 2026 r. o zmianie {ident[-1]}", "announcementDate": "2026-01-05",
            "entryIntoForce": wejscie, "promulgation": ogloszenie, "references": {"Akty zmieniające": zmiany}}


async def tekst(_c, ident):
    return AKTY[ident][0]


def pytaj(dzien, koniec, zmiana="1) w art. 3 uchyla się § 2; 2) uchyla się art. 5; ", zmiany=(), nast=False, przypis=None):
    AKTY["DU/2026/1"] = (f"Art. 1. {W}{zmiana}Art. 9. Ustawa wchodzi w życie po upływie 14 dni od dnia ogłoszenia{koniec}",
                         "2026-02-04", "2026-01-20", list(zmiany))

    async def teksty(_c, _info):
        return {"ELI": "DU/1964/93", "title": "Ustawa z dnia 23 kwietnia 1964 r. - Kodeks cywilny.", "entryIntoForce": "1965-01-01",
                "references": {"Akty zmieniające": [{"id": "DU/2026/1", "date": "2026-02-04"},
                                                    *([{"id": "DU/2026/3", "date": "2026-12-01"}] if nast else [])]}}, [BAZA] + [NAST] * nast

    async def artykul(_c, _info, wpis, _art, _dzien):
        return "ok", "Art. 5. Brzmienie." if wpis is BAZA else "Art. 5. (uchylony)"

    async def termin(*_):
        return None

    async def podstawa(*_):
        return None
    for d in (nd._segmenty, nd._koncowe_nowel, nd._bez_odroczen, nd._html_tj, nd.core._odn_cache):
        d.clear()
    if przypis:
        nd._html_tj["DU/2027/9"] = ('<div class="unit unit_arti" id="arti_5" data-id="arti_5"><h3>Art. 5.</h3><a class="gloss-link" href="#g">'
                                    f'<sup>1)</sup><span class="tooltip-text">{przypis}</span></a> (uchylony)</div>')
    nd._meta, nd._tekst_nowelizacji, nd._teksty, nd._artykul = meta, tekst, teksty, artykul
    nd._pozniejszy_termin, nd.core._stan_podstawy = termin, podstawa
    r = asyncio.run(nd.verify_article_na_dzien("art. 5 KC", dzien))
    return "uchylony" if "ustalenie=ustalone_uchylony;" in r else "nieustalone" if "ustalenie=nieustalone;" in r else r[:300], r


AKTY["DU/2026/2"] = (f"Art. 1. W ustawie z dnia 5 stycznia 2026 r. o zmianie 1 wprowadza się następujące zmiany: 1) w art. 9 pkt 1 otrzymuje "
                     "brzmienie: „1) art. 1 pkt 2, który wchodzi w życie z dniem 1 grudnia 2026 r.”; Art. 2. Ustawa wchodzi w życie z dniem ogłoszenia.",
                     "2026-02-20", "2026-02-20", [])
AKTY["DU/2026/3"] = (f"Art. 1. {W}1) w art. 7 uchyla się § 2; Art. 2. Ustawa wchodzi w życie z dniem 1 grudnia 2026 r.", "2026-12-01", "2026-06-01", [])
WYJ = ", z wyjątkiem art. 1 pkt {}, {} w życie po upływie dwóch miesięcy od dnia ogłoszenia."
PKT2 = WYJ.format("2", "który wchodzi")
for opis, dzien, koniec, kod, kw in (
        ("jeden termin", "2026-02-10", ".", "uchylony", {}),
        ("uchylenie w wyjątku, dzień przed terminem", "2026-03-20", PKT2, "nieustalone", {}),
        ("uchylenie w wyjątku, dzień terminu", "2026-03-21", PKT2, "uchylony", {}),
        ("wyjątek z zakresem punktów", "2026-03-20", WYJ.format("1–4", "które wchodzą"), "nieustalone", {}),
        ("wyjątek dla innego punktu", "2026-02-10", WYJ.format("1", "który wchodzi"), "uchylony", {}),
        ("numer artykułu po „w zakresie” to nie punkt", "2026-02-10", WYJ.format("1 w zakresie art. 2", "który wchodzi"), "uchylony", {}),
        ("dwa wyjątki, uchylenie w pierwszym", "2026-02-10", ", z wyjątkiem: 1) art. 1 pkt 2, który wchodzi w życie z dniem ogłoszenia; 2) art. 1 pkt 1, "
         "który wchodzi w życie z dniem 1 grudnia 2026 r.", "uchylony", {}),
        ("wyjątek dla całego art. 1", "2026-03-20", ", z wyjątkiem art. 1, który wchodzi w życie po upływie dwóch miesięcy od dnia ogłoszenia.", "nieustalone", {}),
        ("wyjątek dla innego artykułu", "2026-02-10", ", z wyjątkiem art. 4, który wchodzi w życie po upływie dwóch miesięcy od dnia ogłoszenia.", "uchylony", {}),
        ("termin nie do obliczenia", "2026-06-01", ", z wyjątkiem art. 1 pkt 2, który wchodzi w życie z dniem określonym w komunikacie.", "nieustalone", {}),
        ("wyjątek dla działu", "2026-06-01", ", z wyjątkiem działu I, który wchodzi w życie po upływie dwóch miesięcy od dnia ogłoszenia.", "nieustalone", {}),
        ("odroczenie „z tym że”", "2026-06-01", ", z tym że art. 1 pkt 2 wchodzi w życie z dniem 1 grudnia 2026 r.", "nieustalone", {}),
        ("część oznaczona słownie", "2026-06-01", ", z wyjątkiem części czwartej, która wchodzi w życie z dniem 1 grudnia 2026 r.", "nieustalone", {}),
        ("drugi punkt dziedziczy artykuł", "2026-06-01", ", z wyjątkiem art. 1 pkt 1, który wchodzi w życie z dniem ogłoszenia, oraz pkt 2, który wchodzi w życie "
         "z dniem 1 grudnia 2026 r.", "nieustalone", {}),
        ("termin bez „wchodzi w życie”", "2026-06-01", ", z wyjątkiem art. 1 pkt 2 – z dniem 1 grudnia 2026 r., oraz art. 1 pkt 3, który wchodzi w życie z dniem "
         "ogłoszenia.", "nieustalone", {}),
        ("przepis końcowy zmieniony, przypis potwierdza termin", "2026-06-01", PKT2, "uchylony",
         {"zmiany": [{"id": "DU/2026/2", "date": "2026-02-20"}], "nast": True,
          "przypis": "Uchylony przez art. 1 pkt 2 ustawy z dnia 5 stycznia 2026 r. o zmianie 1 (Dz. U. poz. 1); wszedł w życie z dniem 21 marca 2026 r."}),
        ("przepis końcowy zmieniony", "2026-06-01", PKT2, "nieustalone", {"zmiany": [{"id": "DU/2026/2", "date": "2026-02-20"}]}),
        ("przypis kolejnego t.j. z późniejszą datą", "2026-06-01", PKT2, "nieustalone",
         {"nast": True, "przypis": "Uchylony przez art. 1 pkt 2 ustawy z dnia 5 stycznia 2026 r. o zmianie 1 (Dz. U. poz. 1); wszedł w życie z dniem 1 września 2026 r."})):
    wynik, r = pytaj(dzien, koniec, **kw)
    sprawdz(wynik == kod, f"{opis} ({dzien}): {kod}" + ("" if wynik == kod else f", jest: {wynik}"))
    sprawdz("Brzmienie." in r and ("artykuł nie obowiązuje" in r) == (kod == "uchylony"), f"{opis}: brzmienie sprzed uchylenia, komunikat zgodny z kodem")
_, r = pytaj("2026-03-20", PKT2)
sprawdz("21.03.2026" in r, "komunikat podaje obliczony termin")
print("wszystko OK" if not bledy else f"{bledy} błędów")
sys.exit(1 if bledy else 0)
