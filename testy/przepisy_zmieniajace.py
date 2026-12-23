"""Przepisy zmieniające artykuł z części nowelizacji (etap 1, 2026-12-20) — bez sieci.

Gdy po tekście jednolitym weszły w życie nowelizacje, odpowiedź podaje DOSŁOWNIE ich przepisy
wymieniające artykuł; ustalenie brzmienia po zmianach zostaje czytającemu. Teksty fikcyjne w stylu Dz.U.

    python testy/przepisy_zmieniajace.py
"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import na_dzien as nd

bledy = 0


def sprawdz(ok: bool, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


SEG = ("W ustawie z dnia 5 lipca 2018 r. o fikcyjnych rejestrach (Dz. U. z 2026 r. poz. 20) wprowadza się "
       "następujące zmiany: 1) w art. 15 w ust. 7 pkt 2 otrzymuje brzmienie: „2) organu – w przypadku, o którym "
       "mowa w art. 26 ust. 1;”; 2) w art. 26: a) w ust. 3 pkt 13 otrzymuje brzmienie: „13) opracowywanie "
       "propozycji;”, b) w ust. 5 pkt 1 otrzymuje brzmienie: „1) podmioty podległe ministrowi;”; "
       "3) po art. 26 dodaje się art. 26a w brzmieniu: „Art. 26a. 1. Organ prowadzi wykaz. 2. Wykaz obejmuje: "
       "1) podmioty; 2) usługi.”; 4) uchyla się art. 30; Dziennik Ustaw – 12 – Poz. 815 "
       "5) art. 46 otrzymuje brzmienie: „Art. 46. 1. System zapewnia wymianę informacji.”.")

pkt = nd._operacje(SEG)
sprawdz(len(pkt) == 5, f"5 zmian wykazu (średniki w cudzysłowach pominięte): {len(pkt)}")
p26 = nd.przepisy_zmieniajace(SEG, "26")
sprawdz(len(p26) == 2 and p26[0].startswith("2) w art. 26:") and p26[1].startswith("3) po art. 26"),
        "art. 26: punkt 2 i punkt 3 (wymienia w części przed cudzysłowem); wzmianka w treści pkt 1 nie wystarcza")
sprawdz(nd.przepisy_zmieniajace(SEG, "26a")[0].startswith("3) po art. 26 dodaje się art. 26a"), "art. 26a: punkt 3")
sprawdz(nd.przepisy_zmieniajace(SEG, "30") == ["4) uchyla się art. 30"], "uchylenie art. 30, stopka Dz.U. usunięta")
sprawdz(nd.przepisy_zmieniajace(SEG, "46")[0].endswith("wymianę informacji.”."), "art. 46: pełne nowe brzmienie")
sprawdz(nd.przepisy_zmieniajace(SEG, "27") == [], "art. 27: nowelizacja go nie wymienia")
sprawdz(nd.przepisy_zmieniajace(SEG, "1") == [], "art. 1: numeracja „1)” w treści przepisów to nie wzmianka")

JEDNA = ("W ustawie z dnia 5 lipca 2018 r. o fikcyjnych rejestrach (Dz. U. z 2026 r. poz. 20, 252 i 815) w art. 26 "
         "w ust. 3 po pkt 23 dodaje się pkt 24 w brzmieniu: „24) współpraca z organem nadzoru rynku;”.")
sprawdz(len(nd._operacje(JEDNA)) == 1, "nowelizacja z jedną zmianą: jedna operacja")
j = nd.przepisy_zmieniajace(JEDNA, "26")
sprawdz(len(j) == 1 and j[0].startswith("w art. 26 w ust. 3 po pkt 23"), "jedna zmiana: przepis bez nagłówka ustawy")
sprawdz(nd.przepisy_zmieniajace(JEDNA, "25") == [], "jedna zmiana: inny artykuł — pusto")

DLUGI = "W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach wprowadza się następujące zmiany: 1) art. 5 otrzymuje brzmienie: „" + "x " * 3000 + "”;"
d = nd.przepisy_zmieniajace(DLUGI, "5")
sprawdz(len(d) == 1 and d[0].endswith("[UCIĘTO — pełny tekst w nowelizacji]") and len(d[0]) < 4100, "długi przepis ucięty z adnotacją")

# warstwa PDF przestawia etykietę punktu: „…, c) 3) w ust. 7 …”; w art. 46 …” (ustawa o KSC, Dz.U. 2026 poz. 815)
PDF = ("W ustawie z dnia 5 lipca 2018 r. o fikcyjnych rejestrach (Dz. U. z 2026 r. poz. 20) wprowadza się "
       "następujące zmiany: 1) w art. 15 w ust. 7 w pkt 2 wyrazy „stary” zastępuje się wyrazami „nowy”; "
       "2) w art. 26: a) w ust. 3 w pkt 13 wyrazy „a” zastępuje się wyrazami „b”, b) w ust. 5 w pkt 1 skreśla się "
       "wyrazy „ , w tym c”, c) 3) w ust. 7 w pkt 5 i 6 wyrazy „d” zastępuje się wyrazami „e”; w art. 46 po ust. 1a "
       "dodaje się ust. 1b w brzmieniu: „1b. System zapewnia wymianę informacji.”. Art. 2. W ustawie z dnia "
       "1 lutego 2020 r. o innych rejestrach w art. 3 …")
p46 = nd.przepisy_zmieniajace(PDF, "46")
sprawdz(len(p46) == 1 and p46[0].startswith("w art. 46 po ust. 1a") and p46[0].endswith("informacji.”."),
        "przestawiona etykieta „3)”: art. 46 rozpoznany, koniec na „”.”")
p26b = nd.przepisy_zmieniajace(PDF, "26")
sprawdz(len(p26b) == 1 and "c) 3) w ust. 7" in p26b[0] and "art. 46" not in p26b[0], "art. 26: cały punkt 2 z literą c)")
sprawdz(nd.przepisy_zmieniajace(PDF, "3") == [], "art. 3 innej ustawy (po „”.”) nie wchodzi")

# jedna zmiana, a za nią dalsza część nowelizacji (rozdział, artykuły) — ustawa o KSC, Dz.U. 2026 poz. 1003
OGON = ("W ustawie z dnia 5 lipca 2018 r. o fikcyjnych rejestrach (Dz. U. z 2026 r. poz. 20) w art. 26 w ust. 3 "
        "w pkt 23 kropkę zastępuje się średnikiem i dodaje się pkt 24 w brzmieniu: „24) współpraca z komisją.”. "
        "Rozdział 10 Przepisy końcowe Art. 125. 1. Tworzy się komisję; 2. art. 26 stosuje się odpowiednio.")
o = nd.przepisy_zmieniajace(OGON, "26")
sprawdz(len(o) == 1 and o[0].endswith("komisją.”.") and "Rozdział" not in o[0], "jedna zmiana ucięta na „”.” — bez rozdziału 10")
BEZ_CYT = ("W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach wprowadza się następujące zmiany: "
           "1) uchyla się art. 7; 2) w art. 8 skreśla się ust. 2. Art. 3. Ustawa wchodzi w życie po upływie 14 dni.")
sprawdz(nd.przepisy_zmieniajace(BEZ_CYT, "8") == ["2) w art. 8 skreśla się ust. 2."], "koniec bez cudzysłowu: granica „Art. 3.”")

STOPKA2 = ("W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach wprowadza się następujące zmiany: "
           "1) w art. 9 dodaje się pkt 6 i 7 w brzmieniu: „6) czynności; – 45 – Dziennik Ustaw Poz. 252 7) wymiana.”.")
sprawdz("Dziennik" not in nd.przepisy_zmieniajace(STOPKA2, "9")[0], "stopka w układzie „– 45 – Dziennik Ustaw Poz. 252” usunięta")

# HTML ELI: zamknięcie zapisane znakiem „ (k.s.h., Dz.U. 2020 poz. 2320) i kropka po spacji („” .”)
HTML = ("W ustawie z dnia 15 września 2000 r. – Kodeks fikcyjny (Dz. U. z 2020 r. poz. 1526) wprowadza się "
        "następujące zmiany: 1) w art. 5 w § 2 po wyrazach „listami” dodaje się wyrazy „albo na adresy, zwane dalej "
        "„adresami” „; 2) w art. 7 § 2 otrzymuje brzmienie: „ § 2. Nowy tekst. ” ; 3) w art. 9 uchyla się § 3 . "
        "Art. 110. W ustawie z dnia 13 lipca 2006 r. o innych dokumentach wprowadza się następujące zmiany: "
        "1) w art. 7 ust. 1 otrzymuje brzmienie: „ 1. Inny. ” .")
ops = nd._operacje(HTML)
sprawdz(len(ops) == 3 and ops[1].startswith("2) w art. 7"), f"HTML: 3 operacje mimo „ jako zamknięcia: {len(ops)}")
sprawdz(nd.przepisy_zmieniajace(HTML, "7") == ["2) w art. 7 § 2 otrzymuje brzmienie: „ § 2. Nowy tekst. ”"],
        "HTML: art. 7 tylko z tej ustawy (granica „Art. 110.”)")

# zmiana całego rozdziału (k.p. 2023, praca zdalna): głowa bez artykułów, nowa treść z „Art. 67 18.”
ROZDZ = ("W ustawie z dnia 26 czerwca 1974 r. – Kodeks fikcyjny wprowadza się następujące zmiany: 1) w art. 5 § 1 "
         "otrzymuje brzmienie: „§ 1. Tekst.”; 2) w dziale drugim rozdział IIc otrzymuje brzmienie: „Rozdział IIc "
         "Praca zdalna Art. 67 18. Praca może być wykonywana zdalnie. Art. 67 19. 1. Uzgodnienie. Art. 67 34. Koniec.”; "
         "3) uchyla się rozdział IV.")
sprawdz(nd.przepisy_zmieniajace(ROZDZ, "67[19]")[0].startswith("2) w dziale drugim rozdział IIc"), "rozdział w nowym brzmieniu: art. 67¹⁹ w treści")
sprawdz(nd.przepisy_zmieniajace(ROZDZ, "67[5]") == [], "rozdział: art. 67⁵ nie ma nagłówka w nowej treści — nie wystarcza zakres po numerze bazowym")
sprawdz(nd.przepisy_zmieniajace(ROZDZ, "70") == [], "rozdział: art. 70 poza zakresem — bez wpisu")
sprawdz(nd.przepisy_zmieniajace(ROZDZ, "5")[0].startswith("1) w art. 5"), "zwykły punkt dalej działa")

# --- regresje: wyliczenia, zakresy, ustawy o tej samej dacie ---
W = "W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach wprowadza się następujące zmiany: "
# (4) wyliczenie i zakres
for a, ocz in (("5", True), ("6", True), ("7", True), ("8", False)):
    sprawdz(bool(nd.przepisy_zmieniajace(W + "1) w art. 5, 6 i 7 wyrazy „a” zastępuje się wyrazami „b”;", a)) == ocz,
            f"wyliczenie „art. 5, 6 i 7”: art. {a} → {ocz}")
sprawdz(bool(nd.przepisy_zmieniajace(W + "1) uchyla się art. 576 1 –576 5 ;", "576[3]")), "zakres z indeksami: 576³ między 576¹ a 576⁵")
sprawdz(not nd.przepisy_zmieniajace(W + "1) uchyla się art. 576 1 –576 5 ;", "577"), "zakres z indeksami: 577 poza")
# (2) cudzysłów otwierający przed interpunkcją
Q1 = W + "1) w art. 5 znak „.” zastępuje się znakiem „;”; 2) uchyla się art. 6."
o = nd._operacje(Q1)
sprawdz(len(o) == 2 and nd.przepisy_zmieniajace(Q1, "6") == ["2) uchyla się art. 6."], f"znak „.” w cytacie nie ucina wykazu: {len(o)} operacje")
Q2 = W + "1) w art. 5 wyrazy „; art. 9 ust. 1” zastępuje się wyrazami „art. 10”; 2) w art. 7 skreśla się ust. 2."
sprawdz(nd.przepisy_zmieniajace(Q2, "9") == [] and len(nd.przepisy_zmieniajace(Q2, "7")) == 1, "cytat zaczynający się od „; art. 9” nie tworzy osobnej operacji")
# (3) rozdział: nagłówek, nie odesłanie ani zakres bazowy
R = W + ("1) rozdział IIc otrzymuje brzmienie: „Rozdział IIc Praca zdalna Art. 67 18. Treść z odesłaniem do art. 900. "
         "Art. 67 34. Koniec.”;")
sprawdz(len(nd.przepisy_zmieniajace(R, "67[18]")) == 1 and len(nd.przepisy_zmieniajace(R, "67[34]")) == 1, "rozdział: nagłówki 67¹⁸ i 67³⁴")
sprawdz(all(nd.przepisy_zmieniajace(R, a) == [] for a in ("67", "67a", "67[999]", "900")), "rozdział: 67, 67a, 67⁹⁹⁹ i odesłanie do 900 nie są objęte")
sprawdz(nd._zmienia_cale_jednostki(R) and not nd._zmienia_cale_jednostki(W + "1) w art. 5 skreśla się ust. 2;"), "zmiana całego rozdziału rozpoznana")
# (1) dwie ustawy tej samej daty: wybór po przedmiocie
DWIE = ("Art. 1. W ustawie z dnia 1 lutego 2020 r. o rejestrach publicznych wprowadza się następujące zmiany: 1) w art. 5 skreśla się ust. 2. "
        "Art. 2. W ustawie z dnia 1 lutego 2020 r. o kredycie hipotecznym wprowadza się następujące zmiany: 1) w art. 5 dodaje się ust. 3. Art. 3. Ustawa wchodzi w życie.")
a_ = nd._segment(DWIE, "1 lutego 2020 r.", "o rejestrach publicznych"); b_ = nd._segment(DWIE, "1 lutego 2020 r.", "o kredycie hipotecznym")
sprawdz("skreśla" in a_ and "dodaje" not in a_ and "dodaje" in b_ and "skreśla" not in b_, "dwie ustawy tej samej daty: segment po przedmiocie")
sprawdz(nd._segment(DWIE, "1 lutego 2020 r.", "o czymś zupełnie innym") is None, "przedmiot nieobecny → None (nie zgadujemy)")
sprawdz(nd._temat_ustawy("Ustawa z dnia 23 kwietnia 1964 r. – Kodeks cywilny") == "Kodeks cywilny", "temat z tytułu k.c.")

# --- regresje: wybór części nowelizacji po przedmiocie ustawy ---
# (3) jeden parser numerów: 5, 5¹, 51 oraz 12, 12[1] nie mylą się
sprawdz(nd.przepisy_zmieniajace(W + "1) uchyla się art. 51;", "5[1]") == [], "5¹ ≠ art. 51")
sprawdz(nd.przepisy_zmieniajace(W + "1) uchyla się art. 12[1];", "12") == [], "12 ≠ art. 12[1]")
sprawdz(len(nd.przepisy_zmieniajace(W + "1) uchyla się art. 12[1];", "12[1]")) == 1, "12[1] = art. 12[1]")
sprawdz(len(nd.przepisy_zmieniajace(W + "1) uchyla się art. 5¹;", "5[1]")) == 1 and nd.przepisy_zmieniajace(W + "1) uchyla się art. 5¹;", "51") == [], "5¹ = 5[1], ≠ 51")
sprawdz(len(nd.przepisy_zmieniajace(W + "1) w art. 78 uchyla się § 2;", "78")) == 1, "uchylenie jednostki w artykule: artykuł wymieniony")
# (4) zagnieżdżony cytat z interpunkcją w środku
ZAGN = W + "1) art. 5 otrzymuje brzmienie: „Art. 5. Stosuje się znak „;”. Wykaz prowadzi organ.”; 2) uchyla się art. 6."
z5 = nd.przepisy_zmieniajace(ZAGN, "5")
sprawdz(len(z5) == 1 and z5[0].endswith("Wykaz prowadzi organ.”"), f"zagnieżdżony cytat zachowany w całości")
sprawdz(nd.przepisy_zmieniajace(ZAGN, "6") == ["2) uchyla się art. 6."], "następny punkt po zagnieżdżonym cytacie zachowany")
# (1) kodeks ≠ przepisy wprowadzające tej samej daty (równość przedmiotu, nie zawieranie)
KK = ("Art. 1. W ustawie z dnia 23 kwietnia 1964 r. – Przepisy wprowadzające Kodeks cywilny wprowadza się następujące zmiany: "
      "1) uchyla się art. 3. Art. 2. W ustawie z dnia 23 kwietnia 1964 r. – Kodeks cywilny wprowadza się następujące zmiany: "
      "1) uchyla się art. 7. Art. 3. Ustawa wchodzi w życie.")
k = nd._segment(KK, "23 kwietnia 1964 r.", "Kodeks cywilny")
sprawdz(k is not None and "art. 7" in k and "art. 3" not in k, "k.c. ≠ przepisy wprowadzające (ta sama data)")
DWA = ("Art. 1. W ustawie z dnia 23 kwietnia 1964 r. – Kodeks cywilny wprowadza się następujące zmiany: 1) uchyla się art. 3. "
       "Art. 2. W ustawie z dnia 23 kwietnia 1964 r. – Kodeks cywilny wprowadza się następujące zmiany: 1) uchyla się art. 7. "
       "Art. 3. Ustawa wchodzi w życie.")
sprawdz(nd._segment(DWA, "23 kwietnia 1964 r.", "Kodeks cywilny") is None, "dwa osobne fragmenty o tym samym przedmiocie → brak ustalenia")
sprawdz(nd._segment(KK, "23 kwietnia 1964 r.", "Kodeks handlowy") is None, "przedmiot nieobecny → brak (zero kandydatów)")

TJ = ("Art. 1. W ustawie z dnia 4 lutego 1994 r. o prawie autorskim i prawach pokrewnych (tekst jednolity: Dz. U. z 2019 r. "
      "poz. 1231) wprowadza się następujące zmiany: 1) w art. 5 skreśla się ust. 2. Art. 2. Ustawa wchodzi w życie.")
sprawdz(nd._segment(TJ, "4 lutego 1994 r.", nd._temat_ustawy("Ustawa z dnia 4 lutego 1994 r. o prawie autorskim i prawach pokrewnych.")) is not None,
        "po tytule „(tekst jednolity: …)” i kropka w tytule ELI nie przeszkadzają")

# „w całej ustawie” z INNEJ ustawy (segment rozciągnięty przy nierównych cudzysłowach) nie jest zmianą całościową tej
CUDZE = (W + "1) w art. 5 skreśla się ust. 2; 2) w art. 7 skreśla się ust. 1. "
         "Art. 4. W ustawie z dnia 3 marca 2021 r. o innej wprowadza się zmiany: 1) w całej ustawie wyrazy „a” zastępuje się wyrazami „b”.")
sprawdz(not nd._calosciowo(CUDZE), "„w całej ustawie” z następnej ustawy nie liczy się jako zmiana całościowa")
sprawdz(nd._calosciowo(W + "1) w całej ustawie wyrazy „a” zastępuje się wyrazami „b”."), "„w całej ustawie” w operacji tej ustawy liczy się")

ODES = ("Treść ustawy Art. 1. W ustawie z dnia 15 września 2000 r. - Kodeks spółek handlowych ( Dz. U. z 2019 r. poz. 505 ) wprowadza się "
        "następujące zmiany: 1) w art. 21 skreśla się § 3; 2) w art. 22 po wyrazach „na podstawie art. 300 35 ustawy z dnia 15 września 2000 r. - Kodeks spółek handlowych” dodaje się wyrazy „x”. "
        "Art. 2. Obowiązek, o którym mowa w ustawie z dnia 15 września 2000 r. - Kodeks spółek handlowych , stosuje się odpowiednio. "
        "Art. 3. Ustawa wchodzi w życie.")
o = nd._segment(ODES, "15 września 2000 r.", "Kodeks spółek handlowych.")
sprawdz(o is not None and nd.przepisy_zmieniajace(o, "21") != [], "odesłania „…ustawy/w ustawie z dnia …” w treści nie są kandydatami; Art. 1 wybrany")

# --- regresje: odesłania i tytuły o podobnym przedmiocie ---
# (1) pełne wyrazy w kolejności, także krótkie i różnice po piątej literze
G = ("Art. 1. W ustawie z dnia 1 lutego 2020 r. o podatku od gier wprowadza się następujące zmiany: 1) uchyla się art. 3. "
     "Art. 2. W ustawie z dnia 1 lutego 2020 r. o podatku od psów wprowadza się następujące zmiany: 1) uchyla się art. 7. Art. 3. Ustawa wchodzi w życie.")
g = nd._segment(G, "1 lutego 2020 r.", "o podatku od gier")
sprawdz(g is not None and "art. 3" in g and "art. 7" not in g, "„o podatku od gier” ≠ „o podatku od psów”")
sprawdz(nd._segment(G.replace("od psów", "od gier hazardowych"), "1 lutego 2020 r.", "o podatku od gier") is not None, "to samo: pierwszy fragment pasuje, drugi (dłuższy tytuł) nie wchodzi")
sprawdz(nd._segment(W.replace("o fikcyjnych rejestrach", "o fikcyjnych rejestrach publicznych") + "1) uchyla się art. 3.", "1 lutego 2020 r.", "o fikcyjnych rejestrach") is None,
        "dłuższy tytuł (różnica po wyrazach) ≠ krótszy")
# (2) niedomknięty cytat → niepewny odczyt, nie wycinek
NIE = (W + "1) art. 5 otrzymuje brzmienie: „Art. 5. Treść. Art. 2. W ustawie z dnia 2 lutego 2020 r. o innych rejestrach uchyla się art. 7.")
try:
    nd.przepisy_zmieniajace(NIE, "5"); sprawdz(False, "niedomknięty cytat: oczekiwano NiepewnyOdczyt")
except nd.NiepewnyOdczyt:
    sprawdz(True, "niedomknięty cytat → NiepewnyOdczyt (wycinek nie jest publikowany)")
sprawdz(nd._calosciowo(NIE) is False, "niedomknięty cytat nie daje sygnału całościowego")
# (3) „zmiany:” w treści nadawanego brzmienia nie jest formułą wprowadzającą
ZM = ("W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach (Dz. U. z 2020 r. poz. 1) art. 5 otrzymuje brzmienie: "
      "„Art. 5. Organ rejestruje następujące zmiany: 1) zmianę nazwy; 2) zmianę adresu.”.")
z = nd.przepisy_zmieniajace(ZM, "5")
sprawdz(len(z) == 1 and z[0].startswith("art. 5 otrzymuje brzmienie") and z[0].endswith("adresu.”."), "„zmiany:” w cytacie nie ucina początku operacji")
# (4) równoważne zapisy numeru
for zapis in ("385[1]", "385(1)", "385 [1]", "385¹", "385 1"):
    sprawdz(nd._klucz_art(zapis) == nd._klucz_art("385[1]"), f"zapis numeru {zapis!r} = 385[1]")
sprawdz(len(nd.przepisy_zmieniajace(W + "1) uchyla się art. 385¹;", "385(1)")) == 1, "zapytanie 385(1) znajduje art. 385¹")

# --- regresje: zmiana całych jednostek, cudzysłowy ---
# (1) numer w tekście źródłowym z odstępem i nawiasem: 385 [1] / 385(1) ≠ art. 385
for zapis in ("385 [1]", "385[1]", "385(1)", "385 (1)", "385¹"):
    t_ = W + f"1) uchyla się art. {zapis};"
    sprawdz(len(nd.przepisy_zmieniajace(t_, "385[1]")) == 1 and nd.przepisy_zmieniajace(t_, "385") == [], f"w tekście „art. {zapis}” = 385¹, nie 385")
# (2) uszkodzony odczyt → niepewny, nie „wymienia”
for opis, tekst in (("brak otwarcia, nadmiar zamknięcia", W + "1) art. 5 otrzymuje brzmienie: Art. 5. Nowy tekst.”; 2) uchyla się art. 6."),
                    ("cudzysłowy proste", W + '1) art. 5 otrzymuje brzmienie: "Art. 5. Stosuje się art. 99."; 2) uchyla się art. 6.'),
                    ("brzmienie bez cytatu", W + "1) art. 5 otrzymuje brzmienie: 2) uchyla się art. 6.")):
    try:
        nd.przepisy_zmieniajace(tekst, "5"); sprawdz(False, f"{opis}: oczekiwano NiepewnyOdczyt")
    except nd.NiepewnyOdczyt:
        sprawdz(True, f"{opis} → NiepewnyOdczyt")
# (3) przypisy redakcyjne (dymki) nie wchodzą do wycinka
HTML_P = ("<p>Art. 1. W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach wprowadza się następujące zmiany: 1) w art. 5 skreśla się ust. 2"
          '<a class="gloss-link"><sup>1)</sup><span class="tooltip-text">Zmiany tekstu jednolitego ogłoszono w Dz. U. poz. 2.</span></a>.</p>'
          "<p>Art. 2. Ustawa wchodzi w życie.</p>")
seg = nd._segment(HTML_P, "1 lutego 2020 r.", "o fikcyjnych rejestrach")
sprawdz(seg is not None and "Zmiany tekstu jednolitego" not in seg and nd.przepisy_zmieniajace(seg, "5")[0].endswith("ust. 2 ."), "przypis w dymku nie jest częścią cytowanego przepisu (HTML → segment → wycinek)")

# --- regresje: HTML i PDF, encje, indeksy ---
# (1) tekst z PDF nie jest HTML-em: znaki < i > w przepisie zostają
PDF_LT = W + "1) art. 5 otrzymuje brzmienie: „Art. 5. Wartość x < 5, a wartość y > 10.”."
seg = nd._segment(PDF_LT, "1 lutego 2020 r.", "o fikcyjnych rejestrach")
z = nd.przepisy_zmieniajace(seg, "5")
sprawdz(len(z) == 1 and "x < 5, a wartość y > 10" in z[0], "PDF: „x < 5, a y > 10” zachowane dosłownie")
sprawdz("&amp;" in nd._tekst_plaski("Spółka A &amp; B"), "PDF: encje nie są odkodowywane")
sprawdz(nd._tekst_plaski("<p>Spółka A &amp; B</p>").strip() == "Spółka A & B", "HTML: znaczniki zdjęte, encje odkodowane")
# (2) indeks górny rozbity znacznikami HTML
H = ("<p>Art. 1. W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach wprowadza się następujące zmiany: "
     "1) uchyla się art. 131<sup>1</sup><sup>a</sup>.</p><p>Art. 2. Ustawa wchodzi w życie.</p>")
sg = nd._segment(H, "1 lutego 2020 r.", "o fikcyjnych rejestrach")
sprawdz(len(nd.przepisy_zmieniajace(sg, "131[1a]")) == 1 and nd.przepisy_zmieniajace(sg, "131[1]") == [] and nd.przepisy_zmieniajace(sg, "131") == [],
        "HTML: 131¹ᵃ trafione, 131¹ i 131 odrzucone")
try:
    nd.przepisy_zmieniajace(W + "1) uchyla się art. 131 1 a .", "131[1]"); sprawdz(False, "PDF „131 1 a”: oczekiwano NiepewnyOdczyt")
except nd.NiepewnyOdczyt:
    sprawdz(True, "PDF „131 1 a” → NiepewnyOdczyt (nie przypisujemy krótszemu numerowi)")
# (3) wprowadzenie dotyczące jednego artykułu
WS = ("W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach (Dz. U. poz. 1) w art. 5 wprowadza się następujące zmiany: "
      "1) uchyla się ust. 1; 2) uchyla się ust. 2.")
w5 = nd.przepisy_zmieniajace(WS, "5")
sprawdz(w5 == ["w art. 5 wprowadza się następujące zmiany: […] 1) uchyla się ust. 1",
               "w art. 5 wprowadza się następujące zmiany: […] 2) uchyla się ust. 2."]
        and nd.przepisy_zmieniajace(WS, "6") == [],
        "wprowadzenie „w art. 5 …”: dosłowne wprowadzenie i „[…]” przed każdym podpunktem, bez dopisanych słów")
WO = ("W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach (Dz. U. poz. 1) w art. 5 wprowadza się następujące "
      "zmiany: 1) uchyla się ust. 1; 2) w ust. 2 po odesłaniu do art. 9 dodaje się odesłanie do art. 10.")
w5 = nd.przepisy_zmieniajace(WO, "5")
sprawdz(len(w5) == 2 and all(o.startswith("w art. 5 wprowadza się następujące zmiany: […] ") for o in w5),
        "podpunkt z odesłaniem do innego artykułu zachowuje kontekst art. 5")
# (3a) niepełny zapis indeksu po numerze — odczyt niepewny, nie krótszy numer
for zly in ("1) uchyla się art. 131[1a;", "1) uchyla się art. 131^;", "1) uchyla się art. 131[;"):
    try:
        nd.przepisy_zmieniajace(W + zly, "131")
        sprawdz(False, f"{zly!r}: oczekiwano NiepewnyOdczyt")
    except nd.NiepewnyOdczyt:
        sprawdz(True, f"{zly!r} → NiepewnyOdczyt (nie przypisujemy numerowi bazowemu)")
sprawdz(len(nd.przepisy_zmieniajace(W + "1) uchyla się art. 131^1;", "131[1]")) == 1,
        "zapis „131^1” rozpoznany jako 131¹")
# (3c) długi sufiks literowy — pełny numer, nie krótszy
DL = W + "1) uchyla się art. 15zzzzzn[2]."
sprawdz(nd.przepisy_zmieniajace(DL, "15zzz") == [] and len(nd.przepisy_zmieniajace(DL, "15zzzzzn[2]")) == 1,
        "art. 15zzzzzn² trafiony, art. 15zzz nie")
# (3d) przyimek lub spójnik po indeksie z PDF to nie litera indeksu
for ok_pdf, cel in (("1) w art. 385 1 w § 1 skreśla się wyraz „dodatkowy”;", "385[1]"),
                    ("1) uchyla się art. 576 1 i 576 2 .", "576[2]")):
    try:
        sprawdz(len(nd.przepisy_zmieniajace(W + ok_pdf, cel)) == 1, f"PDF {ok_pdf[:28]!r}: przepis przytoczony")
    except nd.NiepewnyOdczyt:
        sprawdz(False, f"PDF {ok_pdf[:28]!r}: niepotrzebny NiepewnyOdczyt")
# (3e) odczyt PDF z literalnym <p> i &amp; — bez zdejmowania znaczników i encji
PDF_ZN = W + "1) art. 5 otrzymuje brzmienie: „Art. 5. Należy użyć oznaczenia <p> i tekstu &amp;.”."
sprawdz("<p> i tekstu &amp;" in " ".join(nd.przepisy_zmieniajace(
    nd._segment(PDF_ZN, "1 lutego 2020 r.", "o fikcyjnych rejestrach", html=False), "5")),
    "PDF (html=False): znacznik i encja zostają dosłownie")
# (3b) tryb na dzień: HTML → _segment → wzmianka, uchylenie, nowe brzmienie (indeks z <sup> jako „¹”)
HTML_NA_DZIEN = ("<p>Art. 1. W ustawie z dnia 23 kwietnia 1964 r. – Kodeks fikcyjny (Dz. U. poz. 1) wprowadza się "
                 "następujące zmiany: 1) uchyla się art. 385<sup>1</sup>; 2) art. 385<sup>2</sup> otrzymuje brzmienie: "
                 "„Art. 385<sup>2</sup>. Nowa treść.”; 3) w art. 386 uchyla się § 2.</p><p>Art. 2. Ustawa wchodzi w życie.</p>")
sg = nd._segment(HTML_NA_DZIEN, "23 kwietnia 1964 r.")
sprawdz(nd._uchyla(sg, "385[1]", None) and not nd._uchyla(sg, "385", None),
        "na dzień: uchylenie art. 385¹ trafia 385¹, nie art. 385")
sprawdz(nd._wymienia(sg, "385[1]") and nd._wymienia(sg, "385[2]") and not nd._wymienia(sg, "385"),
        "na dzień: wzmianka 385¹ i 385² rozpoznana, art. 385 niewymieniony")
sprawdz(nd._nowe_brzmienie(sg, "385[2]") == "Art. 385². Nowa treść." and nd._nowe_brzmienie(sg, "385") is None,
        "na dzień: nowe brzmienie art. 385², nie art. 385")
sprawdz(nd._wymienia(sg, "386") and not nd._uchyla(sg, "386", None),
        "na dzień: „w art. 386 uchyla się § 2” — wzmianka, ale nie uchylenie całego artykułu")
# (3f) granica artykułu z numerem w znaczniku: „Art. <span>2</span>.” nie dokleja zmian innej ustawy
DWIE = ("<p>Art. 1. W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach (Dz. U. poz. 1) wprowadza się "
        "następujące zmiany: 1) uchyla się art. 4.</p><p>Art. <span>2</span>. W ustawie z dnia 3 marca 2021 r. "
        "o innych sprawach (Dz. U. poz. 2) wprowadza się następujące zmiany: 1) uchyla się art. 5.</p>")
sg = nd._segment(DWIE, "1 lutego 2020 r.", "o fikcyjnych rejestrach")
sprawdz(len(nd.przepisy_zmieniajace(sg, "4")) == 1 and nd.przepisy_zmieniajace(sg, "5") == [],
        "„Art. <span>2</span>.”: zmiana art. 5 innej ustawy nie trafia do segmentu")
# (3g) numer bazowy a numer z indeksem w zapisie bez znaczników
U51 = W + "1) uchyla się art. 51."
sprawdz(nd.przepisy_zmieniajace(U51, "5[1]") == [] and len(nd.przepisy_zmieniajace(U51, "51")) == 1,
        "„art. 51” to art. 51, nie art. 5¹")
for zapis in ("1) uchyla się art. 385 (1).", "1) uchyla się art. 385 ^1."):
    try:
        z385 = nd.przepisy_zmieniajace(W + zapis, "385")
        sprawdz(z385 == [], f"{zapis!r}: nie przypisany art. 385")
    except nd.NiepewnyOdczyt:
        sprawdz(True, f"{zapis!r} → NiepewnyOdczyt dla art. 385")
    sprawdz(len(nd.przepisy_zmieniajace(W + zapis, "385[1]")) == 1, f"{zapis!r}: rozpoznany jako 385¹")
# (3h) indeks górny w treści cytatu zostaje znakiem indeksu, nie „[x]”
M2 = ("<p>Art. 1. W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach (Dz. U. poz. 1) wprowadza się następujące "
      "zmiany: 1) art. 5 otrzymuje brzmienie: „Art. 5. Lokal do 10 m<sup>2</sup> i liczba 2<sup>10</sup>.”.</p>"
      "<p>Art. 2. Ustawa wchodzi w życie.</p>")
z = nd.przepisy_zmieniajace(nd._segment(M2, "1 lutego 2020 r.", "o fikcyjnych rejestrach"), "5")
sprawdz(len(z) == 1 and "10 m² i liczba 2¹⁰" in z[0], "HTML: m² i 2¹⁰ w cytacie dosłownie")
# (3i) dodany rozdział z indeksem górnym („Rozdział 4<sup>1</sup>” → „Rozdział 4¹”): artykuły w nim trafione
RZ = ("<p>Art. 1. W ustawie z dnia 1 lutego 2020 r. o fikcyjnych rejestrach (Dz. U. poz. 1) wprowadza się następujące "
      "zmiany: 1) po art. 580 dodaje się rozdział 4<sup>1</sup> w brzmieniu: „Rozdział 4<sup>1</sup> Przekształcenie "
      "Art. 580<sup>1</sup>. Pierwszy. Art. 580<sup>2</sup>. Drugi.”; 2) uchyla się art. 600.</p>"
      "<p>Art. 2. Ustawa wchodzi w życie.</p>")
sg = nd._segment(RZ, "1 lutego 2020 r.", "o fikcyjnych rejestrach")
sprawdz(all(len(nd.przepisy_zmieniajace(sg, a)) == 1 for a in ("580[1]", "580[2]")),
        "HTML: art. 580¹ i 580² w dodanym rozdziale 4¹ trafione")
# (3j) tryb na dzień: sufiks literowy należy do numeru („36a”, „59aa”), indeks stoi po nim („36a¹”)
for nr in ("36a", "59aa", "15zzzzzn"):
    for tekst, fn in ((f"1) uchyla się art. {nr};", lambda sg: nd._uchyla(sg, nr, None)),
                      (f"1) uchyla się art. {nr};", lambda sg: nd._wymienia(sg, nr)),
                      (f"1) art. {nr} otrzymuje brzmienie: „Art. {nr}. Nowa.”;",
                       lambda sg: nd._nowe_brzmienie(sg, nr) == f"Art. {nr}. Nowa.")):
        sg = nd._segment("<p>" + W + tekst + "</p><p>Art. 2. Ustawa wchodzi w życie.</p>", "1 lutego 2020 r.")
        sprawdz(bool(fn(sg)), f"na dzień: {tekst[:40]!r} trafia art. {nr}")
sg = nd._segment("<p>" + W + "1) uchyla się art. 36a<sup>1</sup>;</p>", "1 lutego 2020 r.")
sprawdz(nd._uchyla(sg, "36a[1]", None) and nd._uchyla(sg, "36a¹", None) and not nd._uchyla(sg, "36a", None)
        and not nd._uchyla(sg, "36", None), "na dzień: art. 36a¹ trafiony, 36a i 36 nie")
sg = nd._segment("<p>" + W + "1) uchyla się art. 36;</p>", "1 lutego 2020 r.")
sprawdz(not nd._uchyla(sg, "36a", None) and not nd._uchyla(sg, "6", None), "na dzień: art. 36 nie trafia 36a ani 6")
# (3k) indeksy w cytacie: wielka litera, wykładnik ujemny, indeks dolny — znaczenie zachowane
for html_, oczek in (("x<sup>N</sup>", "x^(N)"), ("10<sup>−3</sup>", "10⁻³"), ("10<sup>&minus;3</sup>", "10⁻³"),
                     ("m<sup>-2</sup>", "m⁻²"), ("H<sub>2</sub>O", "H₂O"), ("a<sub>N</sub>", "a_(N)")):
    sprawdz(nd._tekst_plaski("<p>" + html_ + "</p>").strip() == oczek, f"HTML {html_!r} → {oczek!r}")
# (4) nagłówek strony wewnątrz oznaczenia artykułu
PG = W + "1) uchyla się art.\nDziennik Ustaw – 2 – Poz. 1\n5."
sprawdz(len(nd.przepisy_zmieniajace(nd._tekst_plaski(PG), "5")) == 1, "granica strony wewnątrz „art. 5”: nagłówek usunięty przed analizą")
PG2 = W + "1) uchyla się art. 5; – 3 – Dziennik Ustaw Poz. 1 2) uchyla się art. 6."
sprawdz(len(nd.przepisy_zmieniajace(nd._tekst_plaski(PG2), "6")) == 1, "nagłówek w drugim układzie też usunięty")

print("\nbłędów:", bledy)
sys.exit(1 if bledy else 0)
