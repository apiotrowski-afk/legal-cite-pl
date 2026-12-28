"""Dzień sprzed pierwszego tekstu jednolitego w ELI — bez sieci, na podmienionych tekstach i nowelizacjach.

Art. 385¹ k.c. na 1.01.2010: teksty jednolite są w ELI od 2014 r., a tekst pierwotny z 1964 r. nie ma tego artykułu
i bywa niedostępny (404). Brzmienie z kolejnego t.j. ustalamy, gdy żadna nowelizacja po tym dniu nie dotyka artykułu.

    python testy/na_dzien_kolejny_tj.py
"""
import asyncio, datetime as dt, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import na_dzien as nd

bledy = 0
D = dt.date
DZIEN = "2010-01-01"
NOWY, STARY = "Art. 5. Brzmienie z kolejnego tekstu.", "Art. 5. Brzmienie pierwotne."
USTALONE = "ustalenie=ustalone_z_kolejnego_tj_i_nowelizacji"
KONIEC = "Art. 9. Ustawa wchodzi w życie po upływie 14 dni od dnia ogłoszenia."
ODROCZ = "Art. 9. Ustawa wchodzi w życie z dniem 1 czerwca 2009 r., z wyjątkiem art. 1 pkt 1, który wchodzi w życie z dniem 1 stycznia 2011 r."
WSTEP = "Art. 1. W ustawie z dnia 23 kwietnia 1964 r. - Kodeks cywilny (Dz. U. Nr 16, poz. 93) wprowadza się następujące zmiany: "


def sprawdz(ok, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


def pytaj(po=(), przed=60, pierwotny=("brak", None), kolejny=("ok", NOWY), dzien=DZIEN, ma_pierwotny=True, wejscie="1965-01-01", przypis=None, ustawa=None, ogloszenie=None):
    """po: (data, treść zmiany albo None = nieodczytana); przed: liczba nowelizacji sprzed dnia (nieczytanych)."""
    akty, wykaz, czytane = {}, [], []
    for i in range(przed):
        wykaz.append({"id": f"DU/1990/{i + 1}", "date": "1990-06-01"})
    for i, (data, tresc) in enumerate(po):
        ident = f"DU/{(data or '2012')[:4]}/{900 + i}"
        wykaz.append({"id": ident, **({"date": data} if data else {})})
        akty[ident] = tresc
    meta = {"ELI": "DU/1964/93", "title": "Ustawa z dnia 23 kwietnia 1964 r. - Kodeks cywilny.",
            "entryIntoForce": wejscie, "promulgation": ogloszenie, "references": {"Akty zmieniające": wykaz}}
    wpis = lambda i, d, p: {"id": i, "data": d, "html": True, "pdf": False, "pierwotny": p, "meta": {}}
    teksty = ([wpis("DU/1964/93", D(1965, 1, 1), True)] if ma_pierwotny else []) + [wpis("DU/2014/121", D(2013, 12, 17), False)]

    async def _teksty(c, info):
        return meta, teksty

    async def _artykul(c, info, w, art, d):
        return pierwotny if w["pierwotny"] else kolejny

    async def _meta(c, ident):
        tk = "Trybunał" in (akty.get(ident) or "")
        return {"ELI": ident, "title": "Wyrok Trybunału Konstytucyjnego z dnia 1 września 2006 r." if tk else "Ustawa",
                "announcementDate": f"{ident.split('/')[1]}-01-02", "promulgation": f"{ident.split('/')[1]}-01-20"}

    async def _tekst(c, ident):
        if ident == "DU/1964/93":
            return ustawa
        czytane.append(ident)
        if "Trybunał" in (akty[ident] or ""):
            return akty[ident]
        return f"{WSTEP}{akty[ident]} {'' if 'Ustawa wchodzi' in akty[ident] else KONIEC}" if akty.get(ident) else None
    nd._segmenty.clear(); nd._html_tj.clear(); nd._bez_odroczen.clear(); nd._koncowe.clear(); nd.core._odn_cache.clear()
    if przypis:      # przypis przy art. 5 w kolejnym tekście jednolitym
        nd._html_tj["DU/2014/121"] = ('<div class="unit unit_arti" id="arti_5" data-id="arti_5"><h3>Art. 5.</h3><a class="gloss-link" href="#g">'
                                      f'<sup>1)</sup><span class="tooltip-text">{przypis}</span></a> Brzmienie.</div>')
    stare = nd._teksty, nd._artykul, nd._meta, nd._tekst_nowelizacji
    nd._teksty, nd._artykul, nd._meta, nd._tekst_nowelizacji = _teksty, _artykul, _meta, _tekst
    try:
        return asyncio.run(nd.verify_article_na_dzien("art. 5 KC", dzien)), czytane
    finally:
        nd._teksty, nd._artykul, nd._meta, nd._tekst_nowelizacji = stare


INNE = [(f"201{i}-05-01", "w art. 77 uchyla się § 2.") for i in range(0, 4)]
for opis, k in (("artykułu nie ma w tekście pierwotnym", {}), ("tekst pierwotny 404", {"pierwotny": ("blad", "HTTP 404")}),
                ("brak tekstu sprzed dnia", {"ma_pierwotny": False}), ("inne brzmienie pierwotne", {"pierwotny": ("ok", STARY)})):
    r, cz = pytaj(INNE, **k)
    sprawdz(USTALONE in r and NOWY in r and "nie potwierdzone" in r and "(4)" in r, f"{opis}: brzmienie ustalone z kolejnego t.j.")
    sprawdz(sorted(cz) == sorted(f"DU/201{i}/{900 + i}" for i in range(4)) and "DU/1990" not in r and "1990 poz." not in r,
            f"{opis}: stare nowelizacje nieczytane i niewymienione")
    for co, zla in (("zmiana artykułu po dniu", ("2012-03-01", "w art. 5 uchyla się zdanie drugie.")),
                    ("artykuł dodany po dniu", ("2012-03-01", "po art. 4 dodaje się art. 5 w brzmieniu: „Art. 5. Brzmienie z kolejnego tekstu.”")),
                    ("zmiana następnego dnia", ("2010-01-02", "art. 5 otrzymuje brzmienie: „Art. 5. Brzmienie z kolejnego tekstu.”")),
                    ("nowe brzmienie całego działu", ("2012-03-01", "dział II otrzymuje brzmienie: „Dział II. Inne przepisy.”")),
                    ("nowelizacja nieodczytana", ("2012-03-01", None)),
                    ("nowelizacja bez daty", (None, "w art. 5 uchyla się zdanie drugie."))):
        r, _ = pytaj(INNE + [zla], **k)
        sprawdz("ustalenie=nieustalone" in r and "w brzmieniu na dzień" not in r.rsplit("[dla modelu]", 1)[1] and NOWY in r,
                f"{opis}, {co}: nieustalone, bez gotowego cytatu na dzień")
r, _ = pytaj(INNE + [("2014-06-01", None)])
sprawdz("ustalenie=nieustalone" not in r and USTALONE in r, "nowelizacja ogłoszona i wchodząca w życie po kolejnym t.j. nie przeszkadza")
r, _ = pytaj(INNE + [("2010-01-01", "w art. 5 uchyla się zdanie drugie.")])
sprawdz(USTALONE in r, "zmiana w samym dniu, cała ustawa jednego dnia: brzmienie z kolejnego t.j.")
for data, tresc, ok, opis in (("2009-06-01", "w art. 5 uchyla się zdanie drugie. " + ODROCZ, False, "zmiana sprzed dnia z odroczonym przepisem"),
                              ("2009-06-01", "w art. 5 uchyla się zdanie drugie.", True, "zmiana sprzed dnia, cała ustawa jednego dnia"),
                              ("2009-06-01", "w art. 5 uchyla się zdanie drugie. Ustawa wchodzi w życie 1 czerwca 2009 r. Przepis art. 1 pkt 2 wchodzi w życie później.", False, "drugi termin w osobnym zdaniu"),
                              ("2009-06-01", None, False, "nieodczytana nowelizacja sprzed pół roku"),
                              ("2009-06-01", "w art. 77 uchyla się § 2.", True, "niedawna nowelizacja innego artykułu")):
    for k in ({}, {"ma_pierwotny": False}):
        r, _ = pytaj(INNE + [(data, tresc)], **k)
        sprawdz((USTALONE in r) == ok and ("ustalenie=nieustalone" in r) != ok, f"{opis}{', bez tekstu sprzed dnia' if k else ''}")
CALE = "art. 5 otrzymuje brzmienie: „Art. 5. Brzmienie z kolejnego tekstu.”; "
r, _ = pytaj(INNE + [("2009-06-01", CALE + ODROCZ)], ma_pierwotny=False)
sprawdz("ustalenie=nieustalone" in r, "całe nowe brzmienie z odroczonym terminem, bez tekstu sprzed dnia: nieustalone")
r, _ = pytaj(INNE + [("2009-06-01", CALE)], ma_pierwotny=False)
sprawdz("ustalenie=nieustalone" not in r and NOWY in r, "całe nowe brzmienie, ustawa jednego dnia: brzmienie z kolejnego t.j.")
r, _ = pytaj(INNE + [("2009-06-01", "w art. 77 uchyla się § 2. Art. 2. W ustawie z dnia 5 maja 2008 r. o zmianie ustawy - Kodeks cywilny "
                      "art. 1 otrzymuje brzmienie: „Art. 1. W ustawie z dnia 23 kwietnia 1964 r. - Kodeks cywilny (Dz. U. Nr 16, poz. 93) w art. 5 uchyla się § 2.” ")])
sprawdz(USTALONE not in r, "zmiana innej nowelizacji: jej termin nieznany, bez ustalenia")
r, _ = pytaj(INNE + [("2009-06-01", "w art. 5 uchyla się § 3. Art. 2. W ustawie z dnia 5 maja 2008 r. o zmianie ustawy - Kodeks cywilny "
                      "art. 1 otrzymuje brzmienie: „Art. 1. W ustawie z dnia 23 kwietnia 1964 r. - Kodeks cywilny (Dz. U. Nr 16, poz. 93) w art. 5 uchyla się § 2.” ")])
sprawdz(USTALONE not in r, "zmiana bezpośrednia i pośrednia w jednej nowelizacji: bez ustalenia")
r, _ = pytaj(INNE + [("2006-01-01", "użyte w ustawie wyrazy „sąd” zastępuje się wyrazami „sąd rejonowy”. " + ODROCZ)], przed=0)
sprawdz(USTALONE not in r, "starsza przeczytana zmiana całej ustawy z odroczonym terminem: bez ustalenia")
r, _ = pytaj(INNE + [("2009-06-01", "Trybunał Konstytucyjny orzeka: ustawa z dnia 23 kwietnia 1964 r. - Kodeks cywilny jest niezgodna z art. 2 Konstytucji.")])
sprawdz("ustalenie=nieustalone" in r, "wyrok TK o całej ustawie: nieustalone")
for t, ok in (("Art. 9. Ustawa wchodzi w życie po upływie 14 dni od dnia ogłoszenia.", True), ("Art. 9. Ustawa wchodzi w życie z dniem 1 lipca 2009 r.", True),
              ("Art. 9. Ustawa wchodzi w życie", False), ("Ustawa wchodzi w życie po upływie 14 dni od dnia ogłoszenia, z zastrzeżeniem art. 8.", False),
              ("Art. 8. Przepis art. 1 pkt 1 wchodzi w życie z dniem 1 stycznia 2011 r. Art. 9. Ustawa wchodzi w życie z dniem 1 lipca 2009 r.", False),
              ("Ustawa wchodzi w życie z dniem 1 czerwca 2009 r., z wyjątkiem art. 1 pkt 1 — z dniem 1 stycznia 2011 r.", False),
              ("Ustawa wchodzi w życie z dniem 1 czerwca 2009 r. z mocą od dnia 1 stycznia 2009 r.", False),
              ("Art. 1 pkt 1 wchodzi w życie z dniem 1 stycznia 2011 r. " + "Przepis. " * 300 + "Ustawa wchodzi w życie z dniem 1 czerwca 2009 r.", False),
              ("Ustawa wchodzi w życie z dniem 1 czerwca 2009 r. Przepis art. 1 pkt 1 wejdzie w życie z dniem 1 stycznia 2011 r.", False),
              (ODROCZ, False), ("", False)):
    sprawdz(nd._jeden_termin(t) == ok, f"jeden termin = {ok}: {t[:90]!r}")
r, _ = pytaj([("2009-06-01", "w art. 77 uchyla się § 2."), ("2012-03-01", "w art. 78 uchyla się § 2.")], przed=0, pierwotny=("ok", STARY))
sprawdz("ustalenie=nieustalone" in r, "różne brzmienia, komplet nowelizacji i żadna nie dotyka artykułu: nieustalone")
# Wykaz ELI ma jedną datę na nowelizację, a jej przepisy miewają różne terminy: rozstrzyga przypis kolejnego tekstu
ZM = "W brzmieniu ustalonym przez art. 1 pkt 1 ustawy z dnia 5 maja 2009 r. (Dz. U. poz. 1), która weszła w życie z dniem 1 czerwca 2009 r."
PRZED = [("2009-06-01", "w art. 5 uchyla się zdanie drugie.")]
r, _ = pytaj(PRZED, przed=0, pierwotny=("ok", STARY), przypis=ZM)
sprawdz("ustalenie=potwierdzone_kolejny_tj" in r and NOWY in r, "przypis z datą przed dniem: potwierdzone")
r, _ = pytaj(PRZED, przed=0, pierwotny=("ok", STARY), przypis=ZM[:-1] + "; wszedł w życie z dniem 1 stycznia 2011 r.")
sprawdz("ustalenie=nieustalone" in r and "01.01.2011" in r and STARY in r and NOWY in r and "w brzmieniu na dzień" not in r.rsplit("[dla modelu]", 1)[1],
        "przypis: przepis wszedł w życie po dniu, choć nowelizacja wcześniej: nieustalone, oba brzmienia")
r, _ = pytaj(PRZED, przed=0, pierwotny=("ok", STARY), przypis=ZM[:-1] + "; wszedł w życie z dniem 1 stycznia 2010 r.")
sprawdz("ustalenie=potwierdzone_kolejny_tj" in r, "przypis z datą w dniu pytania: potwierdzone")
r, _ = pytaj([("2012-03-01", "w art. 5 uchyla się zdanie drugie.")], przed=0, pierwotny=("ok", STARY), przypis=ZM)
sprawdz("ustalenie=nieustalone" in r and "01.06.2009" in r, "przypis: zmiana przed dniem, choć w wykazie po nim: brzmienie sprzed zmiany nieustalone")
r, _ = pytaj([("2009-06-01", "w art. 5 uchyla się zdanie drugie. " + ODROCZ)], przed=0, pierwotny=("ok", STARY))
sprawdz("ustalenie=ustalone_z_tresci_nowelizacji" in r and "potwierdzone —" not in r, "odroczone przepisy bez przypisu: nie „potwierdzone”")
DOD = ZM.replace("W brzmieniu ustalonym", "Dodany")
r, _ = pytaj([("2012-03-01", "po art. 4 dodaje się art. 5 w brzmieniu: „Art. 5. Brzmienie z kolejnego tekstu.”")], przed=0, przypis=DOD)
sprawdz("ustalenie=nieustalone" in r and "nie istniał" not in r and NOWY in r, "artykuł dodany wg przypisu przed dniem, wg wykazu po nim: nie piszemy, że nie istniał")
r, _ = pytaj([("2008-06-01", "w art. 5 uchyla się § 2."), ("2009-06-01", "w art. 5 dodaje się § 2.")], przed=0, pierwotny=("ok", NOWY),
             przypis=ZM[:-1] + "; wszedł w życie z dniem 1 stycznia 2011 r.")
sprawdz("ustalenie=nieustalone" in r, "to samo brzmienie, ale zmiana przed dniem i przypis o zmianie po nim: nieustalone")
for obcy in ("Obecnie: ministra, na podstawie art. 4 ustawy z dnia 1 marca 2011 r., która weszła w życie z dniem 1 stycznia 2011 r.",
             "Ustawa utraciła moc z dniem 1 stycznia 2011 r. na podstawie ustawy, która weszła w życie z dniem 1 stycznia 2011 r."):
    r, _ = pytaj(PRZED, przed=0, pierwotny=("ok", STARY), przypis=obcy)
    sprawdz("ustalenie=nieustalone" not in r, f"przypis, który nie mówi o zmianie artykułu: {obcy[:22]!r}")
TK = "Trybunał Konstytucyjny orzeka: art. {} ustawy z dnia 23 kwietnia 1964 r. - Kodeks cywilny jest niezgodny z art. 2 Konstytucji."
for data in ("2009-06-01", "2012-06-01"):
    for nr, ok in (("442 § 1", True), ("5 zdanie drugie", False)):
        r, _ = pytaj(INNE + [(data, TK.format(nr))])
        sprawdz((USTALONE in r) == ok and ("ustalenie=nieustalone" in r) != ok, f"wyrok TK z {data[:4]} o art. {nr}: {'nie dotyczy' if ok else 'nieustalone'}")
r, _ = pytaj([], przed=0, ma_pierwotny=False)
sprawdz(USTALONE in r and "=potwierdzone" not in r, "bez tekstu sprzed dnia i bez nowelizacji: ustalone, nie potwierdzone")
for w in (None, "brak danych"):
    r, _ = pytaj(INNE, ma_pierwotny=False, wejscie=w)
    sprawdz(r.startswith("❌") and "daty wejścia ustawy w życie" in r, f"data wejścia ustawy w życie: {w!r} — odmowa")
def przed_wejsciem(ustawa, **k):
    return pytaj(przed=0, wejscie="2011-01-01", ogloszenie="2009-06-01", ustawa=ustawa, **k)[0]


W = "Art. 4. Treść. Art. 5. Treść. Art. 90. Ustawa wchodzi w życie z dniem 1 stycznia 2011 r."
WYJ = W + ", z wyjątkiem art. 3, 5 i 8, które wchodzą w życie z dniem ogłoszenia. 1) Niniejsza ustawa wdraża dyrektywę."
INNY = WYJ.replace("art. 3, 5 i 8", "art. 3 i 8")
NIE = "jeszcze nie obowiązywał"
r = przed_wejsciem(WYJ)
sprawdz("nieustalone" in r and "wymienia art. 5" in r and NIE not in r and "z dniem ogłoszenia.”" in r and "Niniejsza" not in r,
        "przed wejściem, artykuł w wyjątku: nieustalone z cytatem przepisu końcowego")
r = przed_wejsciem(INNY)
sprawdz(NIE in r and "Wyjątki nie wymieniają art. 5" in r and "nieustalone" not in r, "wyjątek dla innych artykułów: odmowa z cytatem")
KON = "Art. 90. Ustawa wchodzi w życie "
for opis, tekst, dzien, odmowa in (
        ("jeden termin", W, "2010-06-01", True),
        ("rozporządzenie, jeden termin", W.replace("Ustawa", "Rozporządzenie"), "2010-06-01", True),
        ("termin słownie", KON + "z dniem 1 stycznia 2011 r., z wyjątkiem art. 3, który wchodzi w życie po upływie sześciu miesięcy od dnia ogłoszenia.", "2010-06-01", True),
        ("wyjątek dla rozdziału, położenie artykułu nieznane", WYJ.replace("art. 3, 5 i 8", "rozdziału 2"), "2010-06-01", False),
        ("wyjątek „od art. 3 do art. 8”", WYJ.replace("art. 3, 5 i 8", "przepisów od art. 3 do art. 8"), "2010-06-01", False),
        ("wyjątek opisowy", WYJ.replace("art. 3, 5 i 8", "przepisów dotyczących rejestru"), "2010-06-01", False),
        ("wyjątek opisowy obok artykułu", WYJ.replace("art. 3, 5 i 8", "art. 3 i przepisów o rejestrze"), "2010-06-01", False),
        ("osobne zdanie o wcześniejszym terminie", W + " 2. Przepis art. 5 wchodzi w życie z dniem ogłoszenia.", "2010-06-01", False),
        ("osobne zdanie obok wyjątku dla innego artykułu", INNY + " Przepis art. 5 wchodzi w życie z dniem ogłoszenia.", "2010-06-01", False),
        ("termin w osobnej ustawie", KON + "w terminie określonym w ustawie - Przepisy wprowadzające.", "2010-06-01", False),
        ("brak przepisu końcowego (kodeks)", "Art. 5. Treść.", "2010-06-01", False),
        ("tekstu nie odczytano", None, "2010-06-01", False),
        ("tekstu nie odczytano, dzień sprzed ogłoszenia", None, "2009-01-01", False),
        ("dzień sprzed ogłoszenia", WYJ, "2009-01-01", True),
        ("dzień sprzed ogłoszenia, moc wsteczna", WYJ.replace("z dniem ogłoszenia.", "z dniem ogłoszenia z mocą od dnia 1 grudnia 2008 r."), "2009-01-01", False),
        ("dzień sprzed ogłoszenia, moc wsteczna w drugim zdaniu", W + " Przepis art. 5 stosuje się z mocą od dnia 1 grudnia 2008 r.", "2009-01-01", False),
        ("dzień sprzed ogłoszenia, moc wsteczna za limitem cytatu", W[:-1] + ", z wyjątkiem " + "art. 3 pkt 1, " * 120 + "które wchodzą w życie z mocą od dnia 1 grudnia 2008 r.", "2009-01-01", False)):
    r = przed_wejsciem(tekst, dzien=dzien)
    sprawdz((NIE in r) == odmowa and ("nieustalone" in r) != odmowa and r.startswith("❌"), f"przed wejściem, {opis}: {'odmowa' if odmowa else 'nieustalone'}")
# przepis końcowy bywa zmieniany, zanim ustawa zacznie obowiązywać (art. 93 ustawy o dowodach osobistych)
for tresc, odmowa in (("art. 90 otrzymuje brzmienie: „Art. 90. Ustawa wchodzi w życie z dniem 1 marca 2011 r.”", False),
                      ("w art. 77 uchyla się § 2.", True), (None, False)):
    r, _ = pytaj([("2010-03-01", tresc)], przed=0, dzien="2010-06-01", wejscie="2011-01-01", ogloszenie="2009-06-01", ustawa=W)
    sprawdz((NIE in r) == odmowa and ("mógł zostać zmieniony" in r) != odmowa, f"zmiana sprzed wejścia w życie: {(tresc or 'nieodczytana')[:30]!r}")
r, _ = pytaj([], przed=0, ma_pierwotny=False, wejscie="2011-01-01", ustawa=W)
sprawdz(r.startswith("❌") and NIE in r, "dzień sprzed wejścia ustawy w życie — odmowa")
# przepis późniejszy niż reszta ustawy (art. 28 u.z.n.k.: ustawa 8.12.1993, artykuł 1.01.1995)
def po_wejsciu(wyjatki, dzien="2010-06-01", po=(), tekst=None):
    return pytaj(list(po), przed=0, dzien=dzien, wejscie="2010-01-01", ogloszenie="2009-11-15", pierwotny=("ok", STARY), kolejny=("ok", STARY),
                 ustawa=tekst if tekst is not None else "Art. 5. Treść. Art. 90. Ustawa wchodzi w życie z dniem 1 stycznia 2010 r." + wyjatki)[0]


for wyjatki, dzien, data in (
        ("", "2010-06-01", None),
        (", z wyjątkiem art. 5, który wchodzi w życie z dniem 1 stycznia 2011 r.", "2010-06-01", "01.01.2011"),
        (", z wyjątkiem art. 5, który wchodzi w życie z dniem 1 stycznia 2011 r.", "2010-12-31", "01.01.2011"),
        (", z wyjątkiem art. 5, który wchodzi w życie z dniem 1 stycznia 2011 r.", "2011-01-01", None),
        (", z wyjątkiem art. 3, który wchodzi w życie z dniem 1 stycznia 2011 r.", "2010-06-01", None),
        (", z wyjątkiem: 1) art. 3, który wchodzi w życie z dniem 1 stycznia 2012 r.; 2) art. 4 i 5, które wchodzą w życie z dniem 1 stycznia 2011 r.", "2010-06-01", "01.01.2011"),
        (", z wyjątkiem: 1) art. 3, który wchodzi w życie z dniem 1 stycznia 2012 r.; 2) art. 4 i 5, które wchodzą w życie z dniem 1 stycznia 2011 r.", "2011-06-01", None),
        (", z wyjątkiem przepisów od art. 3 do art. 8, które wchodzą w życie po upływie 12 miesięcy od dnia ogłoszenia.", "2010-06-01", "16.11.2010"),
        (", z wyjątkiem art. 5 ust. 2, który wchodzi w życie po upływie roku od dnia ogłoszenia.", "2010-11-15", "16.11.2010"),
        (", z wyjątkiem art. 5, który wchodzi w życie po upływie roku od dnia ogłoszenia.", "2010-11-16", None),
        (", z wyjątkiem art. 5, który wchodzi w życie z dniem ogłoszenia.", "2010-06-01", None),
        (", z wyjątkiem: 1) art. 7: a) pkt 1, który wchodzi w życie z dniem 1 marca 2010 r., b) pkt 2, który wchodzi w życie z dniem 1 stycznia 2011 r.", "2010-06-01", None),
        (", z wyjątkiem: 1) art. 5: a) pkt 1, który wchodzi w życie z dniem 1 marca 2010 r., b) pkt 2, który wchodzi w życie z dniem 1 stycznia 2011 r.", "2010-06-01", "01.01.2011"),
        (", z wyjątkiem: 1) art. 7, który wchodzi w życie z dniem 1 marca 2010 r.; 2) przepisów dotyczących rejestru, które wchodzą w życie z dniem 1 stycznia 2011 r.", "2010-06-01", "01.01.2011"),
        (", z wyjątkiem art. 5 - z dniem 1 stycznia 2011 r.", "2010-06-01", "osobny termin"),
        (", z wyjątkiem art. 5, który wchodzi w życie z dniem ogłoszenia komunikatu ministra.", "2010-06-01", "osobny termin"),
        (", z wyjątkiem art. 5, który wchodzi w życie z dniem określonym w komunikacie.", "2014-06-01", "osobny termin"),
        (", z wyjątkiem art. 5, który wchodzi w życie z dniem uzyskania przez Rzeczpospolitą Polską członkostwa w Unii Europejskiej.", "2010-06-01", None),
        (" Przepis art. 5 wejdzie w życie z dniem 1 stycznia 2011 r.", "2010-06-01", "Przepis art. 5 wejdzie"),
        (", z wyjątkiem przepisów dotyczących rejestru, które wchodzą w życie z dniem 1 stycznia 2011 r.", "2010-06-01", "01.01.2011"),
        (" Przepis art. 5 wchodzi w życie z dniem 1 stycznia 2011 r.", "2010-06-01", "01.01.2011"),
        (", z wyjątkiem art. 5, który wchodzi w życie z dniem określonym w komunikacie.", "2010-06-01", "osobny termin")):
    r = po_wejsciu(wyjatki, dzien)
    sprawdz(("ustalenie=nieustalone" in r and data in r and "Przepis końcowy" in r and STARY in r) if data else "ustalenie=potwierdzone" in r,
            f"po wejściu ustawy, {dzien}, {wyjatki[2:75]!r}: {'nieustalone' if data else 'potwierdzone'}")
for t, ok in (("3–5, 8 i 9", ("3", "4", "5", "8", "9")), ("2a i IV", ("2a", "IV")), ("II–IV", ("III",))):
    sprawdz(all(nd._w_rozdzialach(t, x) for x in ok) and not any(nd._w_rozdzialach(t, x) for x in (("I", "V", "X") if "II" in t else ("2", "6", "10"))), f"rozdziały {t!r}")
r = po_wejsciu(", z wyjątkiem art. 5, który wchodzi w życie z dniem 1 marca 2010 r.",
               po=[("2010-02-15", "art. 90 otrzymuje brzmienie: „Art. 90. Ustawa wchodzi w życie z dniem 1 stycznia 2010 r., z wyjątkiem art. 5, który wchodzi w życie z dniem 1 marca 2011 r.”")])
sprawdz("ustalenie=nieustalone" in r and "zmieniony" in r, "odroczony przepis odroczono ponownie: nieustalone")
sprawdz("ustalenie=nieustalone" in po_wejsciu("", tekst=""), "świeża ustawa, przepisu końcowego nie odczytano: nieustalone")
sprawdz("ustalenie=nieustalone" in po_wejsciu("", tekst="Art. 5. Treść."), "świeża ustawa bez przepisu końcowego (kodeks): nieustalone")
sprawdz("ustalenie=potwierdzone" in po_wejsciu("", dzien="2013-06-01", tekst=""), "ponad 3 lata po wejściu w życie: brak odczytu nie podważa ustalenia")
for n, ok in ((40, True), (41, False)):
    r, cz = pytaj([("2011-05-01", "w art. 77 uchyla się § 2.")] * n)
    sprawdz((USTALONE in r) == ok and bool(cz) == ok, f"{n} nowelizacji po dniu: {'czytane' if ok else 'za dużo, nieustalone'}")
for stan in (("niejednoznaczne", "dwie daty"), ("nie_obowiazuje", None), ("brak", None), ("blad", "HTTP 503")):
    r, _ = pytaj(INNE, kolejny=stan)
    sprawdz(USTALONE not in r, f"kolejny t.j. — {stan[0]}: bez ustalenia")
    r, _ = pytaj(INNE, kolejny=stan, pierwotny=("blad", "HTTP 404"))
    sprawdz(r.startswith("❌") and "HTTP 404" in r, f"kolejny t.j. — {stan[0]}, pierwotny 404: odmowa z przyczyną")
r, _ = pytaj([])
sprawdz("ustalenie=ustalone_z_tresci_nowelizacji" in r and "potwierdzone —" not in r and NOWY in r,
        "brak nowelizacji po dniu, wcześniejsze nieprzeczytane: brzmienie z kolejnego t.j. bez „potwierdzone”")
print("wszystko OK" if not bledy else f"{bledy} błędów")
sys.exit(1 if bledy else 0)
