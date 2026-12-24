"""Odczyt nowelizacji w trybie na dzień — bez sieci, na danych
syntetycznych i publicznych przykładach nowelizacji k.c., k.p. i ustawy o PIT.

1. Nowelizacja, dla której wykaz ELI nie podaje daty zmian (np. wejście warunkowe),
   nie znika z analizy: trafia na osobną listę, przeczytana jak pozostałe.
2. Dwie ustawy tej samej daty w jednej nowelizacji: o wyborze części decyduje
   przedmiot ustawy, nie pierwsze wystąpienie daty.
3. Rozdzielone znaki indeksu w zapisie z PDF („art. 131 1 a”) dają „wymienia”.
4. Uchylenie albo zastąpienie całego działu lub rozdziału oznacza możliwą zmianę
   artykułu, który w nim stoi (położenie z HTML tekstu jednolitego); gdy położenia
   nie znamy (podstawa z PDF) — każdego artykułu.

    python testy/na_dzien_nowelizacje.py
"""
import asyncio, datetime as dt, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import na_dzien as nd

bledy = 0


def sprawdz(ok, opis):
    global bledy
    print("ok " if ok else "ZLE", opis)
    bledy += not ok


# 3. indeks rozdzielony odstępami
sprawdz(nd._wymienia("w art. 131 1 a w § 1 skreśla się wyraz", "131[1a]"), "„art. 131 1 a” wymienia 131[1a]")
sprawdz(nd._wymienia("w art. 131 1a w § 1 skreśla się wyraz", "131[1a]"), "„art. 131 1a” wymienia 131[1a]")
sprawdz(not nd._wymienia("w art. 131 2 a w § 1 skreśla się wyraz", "131[1a]"), "„art. 131 2 a” nie wymienia 131[1a]")
sprawdz(not nd._wymienia("w art. 1311 w § 1 skreśla się wyraz", "131[1a]"), "„art. 1311” nie wymienia 131[1a]")

# 4. uchylenie jednostki wyższego rzędu
ART_445 = {"book": "TRZECIA", "titl": "VI", "bran": None, "chpt": None, "schp": None}
ART_W_DZIALE = {"book": "TRZECIA", "titl": "XI", "bran": "II1", "chpt": None, "schp": None}
ART_W_ROZDZIALE = {"book": None, "titl": None, "bran": "II", "chpt": "3", "schp": None}
DU_2022_2337 = "8) w art. 568 w § 1 skreśla się zdanie drugie; 9) w księdze trzeciej w tytule XI uchyla się dział II¹;"
sprawdz(not nd._cala_jednostka(DU_2022_2337, ART_445), "dział II¹ tytułu XI a artykuł poza działem (k.c. art. 445)")
sprawdz(nd._cala_jednostka(DU_2022_2337, ART_W_DZIALE), "dział II¹ tytułu XI a artykuł w tym dziale")
sprawdz(not nd._cala_jednostka(DU_2022_2337, {**ART_W_DZIALE, "titl": "VI"}), "dział II¹, ale artykuł w innym tytule")
sprawdz(nd._cala_jednostka(DU_2022_2337, None), "podstawa bez struktury (PDF): każde uchylenie działu")
sprawdz(nd._cala_jednostka("dział IIa uchyla się;", None), "„dział IIa uchyla się” bez struktury")
sprawdz(nd._cala_jednostka("uchyla się rozdział 3;", ART_W_ROZDZIALE), "uchylenie rozdziału artykułu")
sprawdz(not nd._cala_jednostka("uchyla się rozdział 5;", ART_W_ROZDZIALE), "uchylenie innego rozdziału")
sprawdz(nd._cala_jednostka("rozdział 4¹ otrzymuje brzmienie: „…”", None), "nowe brzmienie rozdziału 4¹ bez struktury")
sprawdz(not nd._cala_jednostka("w rozdziale 3 w art. 5 uchyla się § 2;", None), "zmiana w rozdziale to nie uchylenie")
KP = {"book": None, "titl": None, "bran": "JEDENASTY", "chpt": "I", "schp": None}
sprawdz(nd._cala_jednostka("8) uchyla się dział jedenasty.", KP), "„dział jedenasty” (DU/2025/1661) a artykuł w dziale JEDENASTY")
sprawdz(not nd._cala_jednostka("8) uchyla się dział jedenasty.", {**KP, "bran": "DRUGI"}), "„dział jedenasty” a artykuł w dziale DRUGI")
sprawdz(not nd._cala_jednostka("uchyla się dział dziewiąty;", {**KP, "bran": "DZIEWIĘTNASTY"}), "dziewiąty ≠ dziewiętnasty")
sprawdz(not nd._cala_jednostka("uchyla się dział czternasty;", {**KP, "bran": "CZTERNASTY_a"}), "czternasty ≠ czternasty a")
sprawdz(nd._cala_jednostka("uchyla się dział II 1;", ART_W_DZIALE), "„dział II 1” z PDF = II¹")
sprawdz(nd._cala_jednostka("uchyla się dział II[1];", ART_W_DZIALE), "„dział II[1]” = II¹")
sprawdz(not nd._cala_jednostka("uchyla się dział II;", ART_W_DZIALE), "dział II ≠ II¹")
sprawdz(nd._cala_jednostka("uchyla się księgę trzecią;", ART_445), "uchylenie księgi")
sprawdz(nd._cala_jednostka("księga trzecia otrzymuje brzmienie: „…”;", ART_445), "nowe brzmienie księgi")
sprawdz(nd._cala_jednostka("uchyla się działy II¹ i III;", ART_W_DZIALE), "wyliczenie działów")
sprawdz(not nd._cala_jednostka("uchyla się działy II¹ i III;", ART_445), "wyliczenie działów a artykuł poza działem")
sprawdz(not nd._cala_jednostka("tytuł działu Ia otrzymuje brzmienie: „…”; tytuł rozdziału 10 otrzymuje brzmienie: „…”; "
                                "tytuł księgi czwartej otrzymuje brzmienie: „…”", None),
        "zmiana tytułu działu, rozdziału albo księgi (DU/2023/403) to nie zmiana całej jednostki")
sprawdz(nd._struktura('<h2>Dział II¹</h2><p>Art. 5. Treść.</p>', "5") is None, "struktura: tekst bez znaczników = nieznana")
HTML = ('<div class="unit unit_titl" id="t" data-id="titl_XI"><div class="unit unit_bran" id="b" data-id="bran_II_1">'
        '<div class="unit unit_arti" id="a" data-id="arti_535">Art. 535.</div></div>'
        '<div class="unit unit_arti" id="a2" data-id="arti_600">Art. 600.</div></div>')
sprawdz(nd._struktura(HTML, "535") == {**dict.fromkeys(("book", "chpt", "schp")), "titl": "XI", "bran": "II 1"},
        "struktura: tytuł i dział artykułu z HTML")
sprawdz(nd._cala_jednostka("uchyla się dział II¹;", nd._struktura(HTML, "535")), "dział II¹ a „bran_II_1” z HTML")
S14A = nd._struktura(HTML.replace("bran_II_1", "bran_CZTERNASTY_a"), "535")
sprawdz(nd._cala_jednostka("uchyla się dział czternasty a;", S14A), "„dział czternasty a;” a „bran_CZTERNASTY_a”")
sprawdz(nd._cala_jednostka("uchyla się dział czternasty a.", S14A), "to samo z kropką na końcu")
sprawdz(not nd._cala_jednostka("uchyla się dział czternasty;", S14A), "„dział czternasty” a „bran_CZTERNASTY_a”")
sprawdz(nd._struktura(HTML, "600")["bran"] is None, "struktura: artykuł poza działem")
sprawdz(nd._struktura(HTML, "999") is None, "struktura: brak artykułu = położenie nieznane")

# 2. fragmenty nowelizacji: ta sama ustawa, różnice odstępów, inna ustawa tej samej daty, kilka fragmentów
seg = nd._segmenty_ustawy("Art. 1. W ustawie z dnia 26 lipca 1991 r. opodatku dochodowym od osób fizycznych (Dz. U. …) w art. 21",
                          "26 lipca 1991 r.", "o podatku dochodowym od osób fizycznych.")
sprawdz(bool(seg and seg[0]), "przedmiot różny tylko odstępami (DU/2023/1617)")
DWA = ("Art. 1. W ustawie z dnia 1 stycznia 2000 r. o próbach (Dz. U. …) w art. 7 uchyla się § 2. "
       "Art. 2. W ustawie z dnia 1 stycznia 2000 r. o testach (Dz. U. …) uchyla się art. 9. "
       "Art. 3. W ustawie z dnia 1 stycznia 2000 r. o próbach (Dz. U. …) uchyla się art. 5. "
       "Art. 4. Ustawa wchodzi w życie po upływie 14 dni.")
seg = nd._segmenty_ustawy(DWA, "1 stycznia 2000 r.", "o próbach")
sprawdz(nd._wymienia(seg[0], "7") and nd._uchyla(seg[0], "5", None), "dwa fragmenty tej samej ustawy — oba przeczytane")
sprawdz(not nd._wymienia(seg[0], "9") and not seg[1], "fragment innej ustawy tej samej daty pominięty")
sprawdz(nd._segmenty_ustawy(DWA, "1 stycznia 2000 r.", "o próbach i testach") is None, "brak ustawy o tym przedmiocie → None")
CYTAT = ("Art. 1. W ustawie z dnia 1 stycznia 2000 r. o próbach i testach (Dz. U. …) w art. 7 uchyla się § 2. "
         "Art. 2. W ustawie z dnia 2 maja 2020 r. o zmianie ustawy (Dz. U. …) art. 1 otrzymuje brzmienie: "
         "„Art. 1. W ustawie z dnia 1 stycznia 2000 r. o próbach i testach (Dz. U. …) uchyla się art. 5.”. "
         "Art. 3. Ustawa wchodzi w życie po upływie 14 dni.")
seg = nd._segmenty_ustawy(CYTAT, "1 stycznia 2000 r.", "o próbach i testach")
sprawdz(nd._wymienia(seg[0], "7") and not nd._wymienia(seg[0], "5") and nd._wymienia(seg[1], "5"),
        "zmiana w cytacie innej nowelizacji (jak DU/2020/288) oddzielona od bezpośredniej")

# 1. i 2. na atrapie API
META = {"title": "Ustawa z dnia 1 stycznia 2000 r. o próbach i testach", "ELI": "DU/2000/1",
        "references": {"Akty zmieniające": [{"id": "DU/2026/1", "date": "2026-03-01"},
                                            {"id": "DU/2026/2"},            # bez daty
                                            {"id": "DU/2026/3"}]}}          # bez daty, ogłoszona później
TEKSTY = {
    "DU/2026/1": ("Art. 1. W ustawie z dnia 1 stycznia 2000 r. o próbach wprowadza się następujące zmiany: "
                  "1) w art. 5 uchyla się § 2; "
                  "Art. 2. W ustawie z dnia 1 stycznia 2000 r. o próbach i testach wprowadza się następujące "
                  "zmiany: 1) w art. 7 dodaje się § 3 w brzmieniu: „§ 3. Treść.”; "
                  "Art. 3. Ustawa wchodzi w życie po upływie 14 dni od dnia ogłoszenia."),
    "DU/2026/2": ("Art. 1. W ustawie z dnia 1 stycznia 2000 r. o próbach i testach wprowadza się następujące "
                  "zmiany: 1) w art. 5 dodaje się § 4 w brzmieniu: „§ 4. Treść.”; "
                  "Art. 2. Ustawa wchodzi w życie z dniem określonym w komunikacie."),
    "DU/2026/3": ("Art. 1. W ustawie z dnia 1 stycznia 2000 r. o próbach i testach wprowadza się następujące "
                  "zmiany: 1) w art. 5 dodaje się § 5 w brzmieniu: „§ 5. Treść.”; "
                  "Art. 2. Ustawa wchodzi w życie z dniem określonym w komunikacie."),
}
OGLOSZENIE = {"DU/2026/1": "2026-02-10", "DU/2026/2": "2026-01-20", "DU/2026/3": "2026-08-01"}


async def meta(_c, ident):
    return {"title": f"Ustawa {ident}", "ELI": ident, "announcementDate": "2026-01-05",   # uchwalenie, przed ogłoszeniem
            "promulgation": OGLOSZENIE[ident]}


async def tekst(_c, ident):
    return TEKSTY[ident]


async def main():
    nd._meta, nd._tekst_nowelizacji = meta, tekst
    nd._segmenty.clear()
    for art, spodziewane in (("5", False), ("7", True)):
        bez_daty = []
        lista = await nd._nowelizacje(None, META, dt.date(2025, 1, 1), dt.date(2026, 6, 1), art,
                                      sprawdzaj=True, bez_daty=bez_daty)
        sprawdz([p["id"] for p in lista] == ["DU/2026/1"], f"art. {art}: nowelizacja z datą w oknie")
        sprawdz(lista[0]["wymienia"] is spodziewane,
                f"art. {art}: część nowelizacji wybrana po przedmiocie ustawy (wymienia={lista[0]['wymienia']})")
        sprawdz([p["id"] for p in bez_daty] == ["DU/2026/2"],
                f"art. {art}: nowelizacja bez daty na osobnej liście, ogłoszona później pominięta")
        sprawdz(bez_daty and bez_daty[0]["data"] is None and bez_daty[0]["wymienia"] is (art == "5"),
                f"art. {art}: nowelizacja bez daty przeczytana")
    # błąd pobrania metadanych nowelizacji bez daty: zostaje na liście, z nieznaną datą ogłoszenia
    for awaria, znane in (("DU/2026/2", ["DU/2026/2"]), ("DU/2026/3", ["DU/2026/2", "DU/2026/3"])):
        async def meta_awaria(_c, ident, awaria=awaria):
            if ident == awaria:
                raise ValueError("atrapa awarii API")
            return await meta(_c, ident)
        nd._meta = meta_awaria
        bez_daty = []
        await nd._nowelizacje(None, META, dt.date(2025, 1, 1), dt.date(2026, 6, 1), "5", sprawdzaj=True, bez_daty=bez_daty)
        w = {p["id"]: p["ogloszenie"] for p in bez_daty}
        sprawdz(sorted(w) == znane and w[awaria] is None, f"awaria metadanych {awaria}: nowelizacja zostaje na liście")
    nd._meta = meta

    # cała odpowiedź: bazowy t.j. (A), nowelizacja z datą, bez daty i kolejny t.j. (C)
    baza = {"id": "DU/2025/9", "data": dt.date(2025, 1, 1), "html": True, "pdf": False, "meta": {}, "pierwotny": False}
    nast = {**baza, "id": "DU/2026/9", "data": dt.date(2026, 9, 1)}
    stare = nd._teksty, nd._artykul

    async def teksty(_c, _info):
        return META, [baza, nast]

    async def artykul(_c, _info, wpis, _art, _dzien):
        return "ok", "Art. 5. Brzmienie A." if wpis is baza else "Art. 5. Brzmienie C."
    nd._teksty, nd._artykul = teksty, artykul
    try:
        for dzien, kod, adresy, brak in (
                ("2026-06-01", "nieustalone", ("poz. 2", "poz. 3"), ()),
                ("2026-01-10", "potwierdzone_brak_nowelizacji", (), ("poz. 2", "poz. 3"))):
            r = await nd.verify_article_na_dzien("art. 5 KC", dzien)
            u = r[r.index("Ustalenie:"):].split("\n")[0]
            sprawdz(f"ustalenie={kod};" in r, f"{dzien}: ustalenie={kod}")
            sprawdz(all(a in u for a in adresy) and not any(b in u for b in brak), f"{dzien}: adresy w ustaleniu")
            if kod == "nieustalone":
                sprawdz("Brzmienie A." in r and "Brzmienie C." in r, f"{dzien}: oba brzmienia w odpowiedzi")

        async def brak_art(_c, _info, _wpis, _art, _dzien):
            return "brak", None
        nd._artykul = brak_art
        r = await nd.verify_article_na_dzien("art. 5 KC", "2026-06-01")
        sprawdz("ustalenie=nieustalone;" in r, "brak artykułu w obu tekstach, ale nowelizacja bez daty → nieustalone")

        # uchylenie rozstrzyga, chyba że ta sama nowelizacja nadaje artykułowi nowe brzmienie
        async def tylko_baza(_c, _info):
            return {**META, "references": {"Akty zmieniające": [{"id": "DU/2026/1", "date": "2026-03-01"}]}}, [baza]
        nd._teksty, nd._artykul = tylko_baza, artykul
        W = "W ustawie z dnia 1 stycznia 2000 r. o próbach i testach wprowadza się następujące zmiany: "
        for nowe, kod in (("", "ustalone_uchylony"),
                          (f"Art. 2. {W}1) art. 5 otrzymuje brzmienie: „Art. 5. Brzmienie B.”; ", "nieustalone")):
            nd._segmenty.clear()
            TEKSTY["DU/2026/1"] = f"Art. 1. {W}1) uchyla się art. 5; {nowe}Art. 3. Ustawa wchodzi w życie z dniem ogłoszenia."
            r = await nd.verify_article_na_dzien("art. 5 KC", "2026-06-01")
            sprawdz(f"ustalenie={kod};" in r, f"uchylenie{' i nowe brzmienie' if nowe else ''} w jednej nowelizacji → {kod}")
    finally:
        nd._teksty, nd._artykul = stare
    TEKSTY["DU/2026/1"] = CYTAT
    nd._segmenty.clear()
    for art, spodz in (("7", True), ("5", None), ("6", False)):
        p = (await nd._nowelizacje(None, META, dt.date(2025, 1, 1), dt.date(2026, 6, 1), art, sprawdzaj=True))[0]
        sprawdz(p["wymienia"] is spodz and not p["uchyla"], f"art. {art}: cytat daje tylko „możliwa zmiana” (wymienia={p['wymienia']})")
    # bez listy bez_daty (zapowiedzi, wyprzedzone) — dotychczasowe zachowanie
    lista = await nd._nowelizacje(None, META, dt.date(2025, 1, 1), dt.date(2026, 6, 1), "5", sprawdzaj=True)
    sprawdz([p["id"] for p in lista] == ["DU/2026/1"], "bez listy: nowelizacje bez daty pominięte jak dotąd")

    print("\nwszystko OK" if not bledy else f"\n{bledy} błędów")
    sys.exit(1 if bledy else 0)


asyncio.run(main())
