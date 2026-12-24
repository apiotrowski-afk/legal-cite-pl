"""Kontrola warstwy PDF: ucięta końcówka, liczby i porównania liczbowe — bez sieci.

Przegląd Astry (1.12.2026) i pomiar na t.j. ustawy o finansach publicznych (392 artykuły)
pokazały, że kontrola przepuszczała odczyt z uciętą końcówką (377/377), bez liczby
(236/351), z liczbą bez ostatniej cyfry (211/383) i z „1,5” zamiast „15” (5/5), a „5” mogło
zostać przyjęte dla „50” w warstwie (końcowa cyfra warstwy brana za odnośnik). Test odtwarza
te rodzaje błędów na fikcyjnej warstwie tekstowej (pozycja 999). Nie wymaga eli2md.

    python testy/kontrola_kompletnosci.py
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import na_dzien, pdf_tj

POS = "999"
P1 = "Dodany przez art. 3 ustawy o latarniach morskich."
MD_PRZYPISY = f"[^1]: {P1}\n"

A1 = ("Art. 1. Kto w terminie 30 dni nie złoży wniosku, podlega karze nie wyższej niż 1,5% "
      "rocznego obrotu.")
A2 = "Art. 2. Termin wynosi 5 lat od dnia 20 marca."
A3 = "Art. 3. Ustawa wchodzi w życie po upływie 14 dni od dnia ogłoszenia."
A9 = "Art. 9. Stosuje się pkt 10–20 przepisu o latarniach."

WARSTWA = "\n".join([
    "Dziennik Ustaw", "– 1 –", "Poz. 999",
    A1,
    "Rozdział 2", "Przepisy końcowe",
    # odnośnik doklejony do oznaczenia artykułu, numer przypisu na początku jego wiersza
    "Art. 2.1) Termin wynosi 5 lat od dnia 20 marca.",
    "1) " + P1,
    "\fDziennik Ustaw", "– 2 –", "Poz. 999",
    A3,
])
# osobna warstwa: numer odnośnika doklejony do liczby („pkt 10–20⁵⁾” → „205)”)
WARSTWA_9 = "\n".join(["Dziennik Ustaw", "– 1 –", "Poz. 999",
                       "Art. 9. Stosuje się pkt 10–205) przepisu o latarniach.", "5) " + P1])

bledy = 0


def sprawdz(ok: bool, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


przypisy = pdf_tj.przypisy_md(MD_PRZYPISY)
raw, znaczniki = pdf_tj._tokeny_warstwy(WARSTWA)
maska = pdf_tj.wyjasnienia_warstwy(raw, przypisy, POS, znaczniki)

# kontekst za jednostką — tak, jak buduje go jednostki_md z drzewa eli2md
KONTEKST = {"1": ("Rozdział 2 Przepisy końcowe " + A2, False), "2": (A3, False), "3": ("", True)}
ODNOSNIKI = {"2": ["1"]}
ODNOSNIKI_ZA = {"1": ["1"]}      # odnośnik przy „Art. 2.” stoi w kontekście art. 1


def jednostka(tekst: str) -> pdf_tj.Jednostka:
    num = tekst.split()[1].rstrip(".")
    kontekst, koniec = KONTEKST.get(num, ("", False))
    kontekst = " ".join(pdf_tj.tokeny(kontekst, opcjonalne=True)[:pdf_tj._KONTEKST_SLOW + 6])
    return pdf_tj.Jednostka(num, num, pdf_tj._rozdziel_indeksy(tekst), ODNOSNIKI.get(num, []),
                            None, kontekst_za=kontekst, odnosniki_za=ODNOSNIKI_ZA.get(num, []),
                            koniec_dokumentu=koniec)


def kontrola(tekst: str, warstwa=(raw, maska, znaczniki), jedn=None) -> bool:
    r, m, z = warstwa
    return pdf_tj.wiernosc_pdftotext(jedn or jednostka(tekst), r, m, znaczniki=z).ok


def bez_konca(tekst: str, n: int) -> str:
    slowa = tekst.rstrip(".").split()
    return " ".join(slowa[:-n]) + "."


# _kontekst_za na drzewie jak z eli2md: nagłówek wpięty w ostatni artykuł rozdziału (ogon
# węzła), potem następny artykuł — tylko jego początek i tylko odnośniki z tego początku
WEZLY = [
    {"type": "art", "num": "1", "text": "Pierwszy.", "children": [
        {"type": "heading", "label": "Rozdział 2", "text": "Przepisy końcowe"}]},
    {"type": "art", "num": "2", "text": "Termin[^1] wynosi pięć lat od dnia ogłoszenia ustawy "
                                         "i nie ulega przedłużeniu[^2] ani skróceniu."},
]
kz, odn_kz, koniec_kz = pdf_tj._kontekst_za(WEZLY, 0, "art", [WEZLY], 0, [None])
sprawdz(kz.startswith("rozdział 2 przepisy końcowe art 2 termin") and len(kz.split()) == 4 + pdf_tj._KONTEKST_SLOW,
        "kontekst: ogon węzła („Rozdział 2”) i 10 słów następnego artykułu")
sprawdz(odn_kz == ["1"] and not koniec_kz, "kontekst: odnośnik tylko z dopasowanego początku")
sprawdz(pdf_tj._kontekst_za(WEZLY, 1, "art", [WEZLY], 0, [None]) == ("", [], True),
        "kontekst: za ostatnim artykułem bez załączników — koniec dokumentu")

# nagłówki stron i przypis
sprawdz(all(maska[i] for i in range(len(raw)) if raw[i] in ("dziennik", "ustaw", "poz")),
        "nagłówki stron rozpoznane")
k = raw.index("dodany")
sprawdz(maska[k] == 1 and maska[k - 1] and raw[k - 1] == "1",
        "przypis i jego numer z początku wiersza („1) Dodany…”) rozpoznane; numer na miejscu — bez zapasu")
k30 = raw.index("30")
sprawdz(not maska[k30], "liczba w treści nie jest brana za numer strony ani przypisu")

for art in (A1, A2, A3):
    sprawdz(kontrola(art), f"wierny odczyt przechodzi: {art[:45]}…")

# ucięta końcówka: słowa zostają w warstwie przed nagłówkiem rozdziału / następną jednostką
sprawdz(not kontrola(bez_konca(A1, 1)), "art. 1 bez ostatniego słowa (przed „Rozdział 2”) → odmowa")
sprawdz(not kontrola(bez_konca(A1, 3)), "art. 1 bez 3 ostatnich słów → odmowa")
sprawdz(not kontrola(bez_konca(A2, 1)), "art. 2 bez ostatniego słowa (przed art. 3) → odmowa")
sprawdz(not kontrola(bez_konca(A3, 2)), "art. 3 (ostatni w akcie) bez 2 ostatnich słów → odmowa")

# liczby
sprawdz(not kontrola(A1.replace("terminie 30 dni", "terminie dni")), "art. 1 bez „30” → odmowa")
sprawdz(not kontrola(A1.replace("30 dni", "3 dni")), "art. 1 z „3” zamiast „30” → odmowa")
sprawdz(not kontrola(A1.replace("1,5%", "15%")), "art. 1 z „15%” zamiast „1,5%” → odmowa")
sprawdz(not kontrola(A2.replace("5 lat", "50 lat")), "art. 2 z „50” zamiast „5” → odmowa")
sprawdz(not kontrola(A2.replace("20 marca", "marca")), "art. 2 bez „20” → odmowa")
sprawdz(not kontrola(A3.replace("14 dni", "dni")), "art. 3 bez „14” → odmowa")

# doklejony numer odnośnika: „205)” = „20” + odnośnik 5 — tylko ze znacznikiem warstwy
raw9, zn9 = pdf_tj._tokeny_warstwy(WARSTWA_9)
m9 = pdf_tj.wyjasnienia_warstwy(raw9, pdf_tj.przypisy_md(f"[^5]: {P1}\n"), POS, zn9)
w9 = (raw9, m9, zn9)
j9 = pdf_tj.Jednostka("9", "9", A9, ["5"], None, koniec_dokumentu=True)
sprawdz(kontrola("", w9, j9), "„pkt 10–20⁵⁾” (warstwa „205)”) przechodzi jako „20” + odnośnik")
raw50, zn50 = pdf_tj._tokeny_warstwy(WARSTWA_9.replace("10–205)", "10–20 50"))
m50 = pdf_tj.wyjasnienia_warstwy(raw50, pdf_tj.przypisy_md(f"[^5]: {P1}\n"), POS, zn50)
sprawdz(not kontrola("", (raw50, m50, zn50), j9), "liczba bez znacznika odnośnika nie jest odnośnikiem → odmowa")

# indeks górny sklejony w warstwie z numerem („Art. 6¹.” → „61”) wolno złączyć, zwykłej liczby nie
md61 = pdf_tj.tokeny(pdf_tj._rozdziel_indeksy("Art. 6¹. Rozpowszechnianie"), opcjonalne=True)
sprawdz(pdf_tj._dopasuj(md61, pdf_tj.tokeny("Art. 61. Rozpowszechnianie"), 0, 5) is not None,
        "„Art. 6¹.” wobec warstwy „Art. 61.” — dopasowane")
sprawdz(pdf_tj._dopasuj(pdf_tj.tokeny("art 6 1 rozpowszechnianie", opcjonalne=True),
                        pdf_tj.tokeny("art 61 rozpowszechnianie"), 0, 5) is None,
        "„6 1” (bez indeksu) wobec „61” — nie dopasowane")

# porównanie brzmień (HTML, na dzień)
kp = pdf_tj.klucz_porownania
sprawdz(kp("nie wyższej niż 1,5% obrotu") != kp("nie wyższej niż 15% obrotu"),
        "klucz porównania: „1,5%” ≠ „15%”")
sprawdz(kp("art. 5 ust. 10") != kp("art. 51 ust. 0"), "klucz porównania: granice liczb zostają")
sprawdz(kp("nie więcej niż") == kp("niewięcej niż"), "klucz porównania: sklejka druku „niewięcej” = „nie więcej”")
sprawdz(kp("stawka 1,5%") != kp("stawka 1/5%") and kp("zmiana o -5 punktów") != kp("zmiana o 5 punktów")
        and kp("1,5%") != kp("1,5‰"), "klucz porównania: znak, ułamek i ‰ zostają (Astra 11)")
sprawdz(kp("art. 10–20 ust. 1") == kp("art. 10–20 ust. 1[^3]"), "klucz porównania: odnośnik [^n] nie jest liczbą")
sprawdz(not na_dzien._taki_sam("Art. 1. Kara 1,5%.", "Art. 1. Kara 15%."), "na dzień: „1,5%” ≠ „15%”")

# A → B → A: nowelizacja nieprzeczytana albo wymieniająca artykuł może go zmienić
nowela = {"wymienia": None, "uchyla": False, "calosciowa": False}
sprawdz(na_dzien._dotyka(nowela), "nowelizacja nieprzeczytana może dotknąć artykułu")
sprawdz(not na_dzien._dotyka(dict(nowela, wymienia=False)), "przeczytana i bez wzmianki — nie dotyka")
sprawdz(na_dzien._dotyka(dict(nowela, wymienia=False, calosciowa=True)), "całościowa — dotyka")

# Kontrprzykłady z przeglądu Astry (6.12.2026) — każdy uszkodzony odczyt ma dać odmowę,
# a wierny (gdy podany) przejść.
N1 = "Dziennik Ustaw\n– 1 –\nPoz. 999\n"


def przypadek(warstwa: str, przypisy_md: str, odczyt: str, odnosniki=(), kontekst="",
              koniec=True) -> bool:
    r, z = pdf_tj._tokeny_warstwy(N1 + warstwa)
    m = pdf_tj.wyjasnienia_warstwy(r, pdf_tj.przypisy_md(przypisy_md), POS, z)
    num = odczyt.split()[1].rstrip(".")
    j = pdf_tj.Jednostka(num, num, pdf_tj._rozdziel_indeksy(odczyt), list(odnosniki), None,
                         kontekst_za=kontekst, koniec_dokumentu=koniec)
    return pdf_tj.wiernosc_pdftotext(j, r, m, znaczniki=z).ok


# 1. etykieta „a)” następnego artykułu nie wyjaśnia zgubionego „a” w tym artykule
W = ("Art. 1. Organ wyznacza termin, a strona składa wniosek.\n"
     "Art. 2. Warunki: wniosek składa się w formie pisemnej w terminie ustawowym.\na)")
KT = "art 2 warunki \x01a wniosek składa się w formie pisemnej"
sprawdz(przypadek(W, "", "Art. 1. Organ wyznacza termin, a strona składa wniosek.", kontekst=KT, koniec=False),
        "Astra 1: wierny odczyt z etykietą w kontekście przechodzi")
sprawdz(not przypadek(W, "", "Art. 1. Organ wyznacza termin, strona składa wniosek.", kontekst=KT, koniec=False),
        "Astra 1: etykieta kontekstu nie wyjaśnia zgubionego „a” → odmowa")
# 6. połowa wyrazu z zamaskowanego przypisu nie skleja się z treścią („nie” + „Złożony”)
P_Z = "Złożony przed wejściem w życie ustawy."
W = f"Art. 1. Wniosek nie\n{P_Z}\nDziennik Ustaw\n– 2 –\nPoz. 999\npodlega opłacie."
sprawdz(not przypadek(W, f"[^1]: {P_Z}\n", "Art. 1. Wniosek niezłożony podlega opłacie."),
        "Astra 6: „nie” + słowo przypisu ≠ „niezłożony” → odmowa")
# 5a. liczba za przypisem bez liczb nie należy do przypisu
P_D = "Dodany przez ustawę."
W = f"Art. 1. Termin wynosi\n1) {P_D}\n30\nDziennik Ustaw\n– 2 –\nPoz. 999\ndni."
sprawdz(przypadek(W, f"[^1]: {P_D}\n", "Art. 1. Termin wynosi 30 dni."), "Astra 5a: wierny odczyt przechodzi")
sprawdz(not przypadek(W, f"[^1]: {P_D}\n", "Art. 1. Termin wynosi dni."),
        "Astra 5a: „30” za przypisem bez liczb to treść → odmowa")
# 5c. numer strony tylko oczekiwany (2), nie dowolna liczba za „Dziennik Ustaw”
W = "Art. 1. Termin wynosi\nDziennik Ustaw\n30\ndni.\nPoz. 999"
sprawdz(not przypadek(W, "", "Art. 1. Termin wynosi dni."), "Astra 5c: „30” to nie numer strony 2 → odmowa")
# 5d. pojedyncza data w wierszu to treść, nie stopka
W = "Art. 1. Termin upływa dnia\n2026-12-31\ni nie ulega przedłużeniu."
sprawdz(not przypadek(W, "", "Art. 1. Termin upływa dnia i nie ulega przedłużeniu."),
        "Astra 5d: data w treści (raz w dokumencie) nie jest stopką → odmowa")
# 3. „20)” to nie „2” + odnośnik „0”
W = "Art. 1. Stosuje się przepisy (art. 10–20) odpowiednio."
sprawdz(not przypadek(W, "", "Art. 1. Stosuje się przepisy (art. 10–2) odpowiednio."),
        "Astra 3: „10–20)” nie przechodzi jako „10–2” + odnośnik → odmowa")
# 4. odnośnik i numer przypisu na miejscu nie dają drugiego zapasu na zgubione „2”
W = f"Art. 1.1) Stosuje się pkt 2)\ni przepisy ogólne.\n1) {P_D}"
sprawdz(not przypadek(W, f"[^1]: {P_D}\n", "Art. 1. Stosuje się pkt i przepisy ogólne.", odnosniki=["1"]),
        "Astra 4: zgubione „2” nie jest pokryte zapasem odnośników → odmowa")

# runda 2: dwa pełne słowa warstwy nie potwierdzają jednego słowa odczytu bez dowodu łamania
W = "Art. 1. Limit wynosi sto złotych. Ponad to nie wypłaca się świadczeń."
sprawdz(not przypadek(W, "", "Art. 1. Limit wynosi sto złotych. Ponadto nie wypłaca się świadczeń."),
        "Astra r2/1: „Ponad to” w warstwie nie potwierdza „Ponadto” → odmowa")
W = "Art. 1. Wynagrodzenie wypłaca się co miesiąc w wysoko-\nści ustalonej w umowie."
sprawdz(przypadek(W, "", "Art. 1. Wynagrodzenie wypłaca się co miesiąc w wysokości ustalonej w umowie."),
        "wyraz złamany łącznikiem na końcu wiersza nadal przechodzi")

# bramka 15.12 (runda 3): zgubione OSTATNIE słowo nie korzysta z etykiety następnej jednostki
W = ("Art. 1. Stosuje się wariant a.\n"
     "Art. 2. Warunki: wniosek składa się w formie pisemnej w terminie ustawowym.\na)")
sprawdz(przypadek(W, "", "Art. 1. Stosuje się wariant a.", kontekst=KT, koniec=False),
        "bramka r3/1: wierny odczyt przechodzi")
sprawdz(not przypadek(W, "", "Art. 1. Stosuje się wariant.", kontekst=KT, koniec=False),
        "bramka r3/1: zgubione ostatnie „a” nie jest pokryte etykietą „a)” art. 2 → odmowa")
# trzy takie same daty w treści to treść, nie stopka
W = ("Art. 1. Termin pierwszy:\n2026-12-31\nTermin drugi:\n2026-12-31\nTermin trzeci:\n2026-12-31\n"
     "Terminy nie ulegają przedłużeniu.")
sprawdz(not przypadek(W, "", "Art. 1. Termin pierwszy: Termin drugi: Termin trzeci: Terminy nie ulegają przedłużeniu."),
        "bramka r3/2: trzy daty w treści nie są stopką → odmowa")
# stopka tekstu ujednoliconego KS (data, koniec strony, „©Kancelaria Sejmu s. N/M”) jest wyjaśniona;
# nagłówek KS po końcu strony wyjaśniamy w treści odczytu testowego, bo test dotyczy samej daty
KS = "\n\n2015-01-07\n\n\f©Kancelaria Sejmu\n\ns. {}/4\n\n"
W = ("Art. 1. Pierwsze zdanie przepisu" + KS.format(2) + "drugie zdanie przepisu" + KS.format(3)
     + "trzecie zdanie przepisu" + KS.format(4) + "czwarte.")
O = ("Art. 1. Pierwsze zdanie przepisu kancelaria sejmu s 2 4 drugie zdanie przepisu kancelaria sejmu "
     "s 3 4 trzecie zdanie przepisu kancelaria sejmu s 4 4 czwarte.")
sprawdz(przypadek(W, "", O), "stopka z datą w układzie KS nie blokuje wiernego odczytu")
# te same daty na dole stron, ale bez układu KS — treść, nie stopka (bramka r4/1)
W2 = ("Art. 1. Termin pierwszy\n2026-12-31\n\fTermin drugi\n2026-12-31\n\fTermin trzeci\n2026-12-31\n\f"
      "koniec.")
sprawdz(not przypadek(W2, "", "Art. 1. Termin pierwszy Termin drugi Termin trzeci koniec."),
        "bramka r4/1: daty przed końcem strony bez układu KS to treść → odmowa")
# liczba tuż za nagłówkiem strony to treść, nie numer strony (bramka r4/2)
W3 = "Art. 1. Termin wynosi\nDziennik Ustaw\nPoz. 999\n2 dni."
sprawdz(not przypadek(W3, "", "Art. 1. Termin wynosi dni."), "bramka r4/2: „2” za „Poz. 999” to treść → odmowa")
# kontekst trafia w cytat następnego artykułu wewnątrz art. 1 (bramka r4/4)
W4 = ("Art. 1. Przepis otrzymuje brzmienie: „Art. 2. Organ wydaje decyzję na pisemny wniosek strony "
      "zainteresowanej”. Przepisu nie stosuje się do spraw w toku.\n"
      "Art. 2. Organ wydaje decyzję na pisemny wniosek strony zainteresowanej.")
KT4 = "art 2 organ wydaje decyzję na pisemny wniosek strony zainteresowanej"
sprawdz(not przypadek(W4, "", "Art. 1. Przepis otrzymuje brzmienie:", kontekst=KT4, koniec=False),
        "bramka r4/4: kontekst dopasowany do cytatu, a początek stoi drugi raz → odmowa")
# parser nowelizacji: wyliczenie artykułów
from legal_cite.na_dzien import _wymienia  # noqa: E402
sprawdz(_wymienia("w art. 1 i 2 wyrazy „30 dni” zastępuje się wyrazami „60 dni”", "2")
        and _wymienia("art. 5, 7–9 oraz 12a otrzymują brzmienie", "8")
        and not _wymienia("w art. 20 i 21 wyrazy", "2"),
        "bramka r3/3: „art. 1 i 2” wymienia art. 2; „art. 20 i 21” nie wymienia art. 2")
sprawdz(_wymienia("w art. 1 i 6[1] zmienia się wyrazy", "6[1]") and _wymienia("w art. 1 i 6 1 zmienia się wyrazy", "6[1]")
        and _wymienia("w art. 1 i 6¹ᵃ zmienia się wyrazy", "6[1a]") and _wymienia("w art. 1 i 2 ORAZ 3 wyrazy", "3")
        and not _wymienia("w art. 1 i 6 1 zmienia się wyrazy", "6"),
        "bramka r4/3: wyliczenia z indeksami („6[1]”, „6 1”, „6¹ᵃ”) i „ORAZ”")
sprawdz(_wymienia("uchyla się art. 1 i 6 1.", "6[1]") and _wymienia("uchyla się art. 1 i 6 1;", "6[1]")
        and _wymienia("uchyla się art. 131[1a;", "131") and not _wymienia("uchyla się art. 61.", "6[1]"),
        "indeks z PDF przed kropką i średnikiem; niepełny indeks → „mogła zmienić”; „61” ≠ 6¹")
sprawdz(kp("kwota − 5 zł") != kp("kwota 5 zł"), "klucz porównania: minus z odstępem zostaje")
sprawdz(kp("art. 6¹ ust. 1") == kp("art. 6[1] ust. 1") and kp("art. 6¹") != kp("art. 61"),
        "klucz porównania: „6¹” = „6[1]”, ale ≠ „61”")

# bramka r5: podwójny początek także dla krótkiego kontekstu i z numerem ustępu
W5 = ("Art. 1. Przepis otrzymuje brzmienie: „Art. 2. Ustawa wchodzi w życie.” Przepisu nie stosuje się.\n"
      "Art. 2. Ustawa wchodzi w życie.")
sprawdz(not przypadek(W5, "", "Art. 1. Przepis otrzymuje brzmienie:", kontekst="art 2 ustawa wchodzi w życie", koniec=False),
        "bramka r5/2: krótki kontekst trafiony w cytat → odmowa")
W6 = ("Art. 1. Przepis otrzymuje brzmienie: „Art. 2. 1. Organ wydaje decyzję na wniosek strony.” Reszta przepisu.\n"
      "Art. 2. 1. Organ wydaje decyzję na wniosek strony.")
sprawdz(not przypadek(W6, "", "Art. 1. Przepis otrzymuje brzmienie:",
                      kontekst="art 2 \x011 organ wydaje decyzję na wniosek strony", koniec=False),
        "bramka r5/2: kontekst z numerem ustępu trafiony w cytat → odmowa")
# stopka KS na ostatniej stronie (bez nagłówka następnej)
W7 = ("Art. 1. Pierwsze zdanie przepisu" + KS.format(2) + "drugie zdanie przepisu.\n\n2015-01-07\n")
sprawdz(przypadek(W7, "", "Art. 1. Pierwsze zdanie przepisu kancelaria sejmu s 2 4 drugie zdanie przepisu."),
        "bramka r5/3: stopka KS ostatniej strony nie blokuje wiernego odczytu")
# kierunki odwrotne do testów wyżej: warstwa „15%”/„50”, odczyt „1,5%”/„5”
W8 = "Art. 1. Kara wynosi 15% obrotu."
sprawdz(przypadek(W8, "", "Art. 1. Kara wynosi 15% obrotu.") and not przypadek(W8, "", "Art. 1. Kara wynosi 1,5% obrotu."),
        "warstwa „15%”: wierny przechodzi, odczyt „1,5%” → odmowa")
W9 = "Art. 1. Termin wynosi 50 lat."
sprawdz(przypadek(W9, "", "Art. 1. Termin wynosi 50 lat.") and not przypadek(W9, "", "Art. 1. Termin wynosi 5 lat."),
        "warstwa „50” (bez odnośnika): wierny przechodzi, odczyt „5” → odmowa")
sprawdz(_wymienia("w art. 5a–5c wyrazy zastępuje się", "5b") and _wymienia("w art. 6¹–6³ wyrazy", "6[2]")
        and not _wymienia("art. 12–15 uchyla się", "16"),
        "bramka r5/1: zakresy z literami i indeksami („5a–5c”, „6¹–6³”)")

# etykieta „§ 1.” z początku jednostki nie tłumaczy zgubionego „1” z odesłania dalej w tekście
W10 = ("Art. 9. § 1. Sąd wydziela część nieruchomości na wniosek współwłaściciela, jeżeli podział nie "
       "narusza interesu pozostałych współwłaścicieli ani przeznaczenia nieruchomości w planie miejscowym. "
       "§ 2. Przepis stosuje się odpowiednio, jeżeli część wydzielona jest nieruchomością wymienioną w § 1. "
       "§ 3. W sprawach nieuregulowanych stosuje się przepisy ogólne.")
O10 = ("Art. 9. \x01§ 1. Sąd wydziela część nieruchomości na wniosek współwłaściciela, jeżeli podział nie "
       "narusza interesu pozostałych współwłaścicieli ani przeznaczenia nieruchomości w planie miejscowym. "
       "\x01§ 2. Przepis stosuje się odpowiednio, jeżeli część wydzielona jest nieruchomością wymienioną w § {}. "
       "\x01§ 3. W sprawach nieuregulowanych stosuje się przepisy ogólne.")
sprawdz(przypadek(W10, "", O10.format("1")) and not przypadek(W10, "", O10.format("")),
        "etykieta z początku jednostki nie tłumaczy zgubionego „1” w odesłaniu „w § 1.” → odmowa")

try:
    pdf_tj.wiernosc_pdftotext(jednostka(A1), raw, maska, znaczniki=bytearray(3))
    sprawdz(False, "znaczniki innej długości niż warstwa — brak błędu")
except TypeError:
    sprawdz(True, "znaczniki innej długości niż warstwa → TypeError")

print("\nwszystko OK" if not bledy else f"\nbłędów: {bledy}")
sys.exit(1 if bledy else 0)
