"""Pisownia inna niż w najnowszym druku i wyrazy sklejone w HTML z ELI (#17) — bez sieci.

    python testy/pisownia_i_sklejki.py
"""
import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core, na_dzien, pdf_tj

bledy = 0


def sprawdz(war, opis):
    global bledy
    bledy += not war
    print("ok " if war else "ZLE", opis)


def art(num, *ustepy):
    return (f'<div class="unit unit_arti pro-text false" id="chpt_1-arti_{num}" data-id="arti_{num}">'
            f'<h3 CLASS="pro-none"><B CLASS="b">Art.&nbsp;{num}.</B></h3><div class="unit-inner">'
            + "".join(f'<div class="unit unit_pass pro-text false" id="chpt_1-arti_{num}-pass_{i}" data-id="pass_{i}">'
                      f'<h3 CLASS="pro-align-padding-right">{i}.</h3><div class="unit-inner">'
                      f'<div data-template="xText" CLASS="pro-text">{t}</div></div></div>'
                      for i, t in enumerate(ustepy, 1)) + "</div></div>")


# --- sklejki w HTML
HTML = (art("1", "Wrazie ukarania sąd wymierza karę łączną.", "Kara jest wykonalna.")
        + art("2", "Umowa, o której mowa wart. 48 ust. 1 ustawy zdnia 24 lutego 2022 r.", "Sąd rejonowymiejsca zamieszkania.")
        + art("3", "Przedmiot wart jest zapłaty, bo zdniał, a w razie sporu decyduje sąd.", "Obraz wart. Dwa."))
HTML += (art("4", "Wrazie sporu decyduje sąd.", "W razie ugody sąd umarza sprawę.")
         + art("5", "Wyrazy „w terminie zdnia” zastępuje się wyrazami „w terminie z dnia”.", "Umowa, o której mowa wart.48."))
w = lambda a, u=None: core.extract_pl_article_html("test-sklejki", HTML, a, u)  # noqa: E731
sprawdz("1. W razie ukarania" in w("1"), "„Wrazie” → „W razie”")
sprawdz("„Wrazie”" in w("1") and "dopisano odstęp" in w("1"), "poprawka jest ogłoszona w odpowiedzi")
sprawdz("odstęp" in w("1", "1"), "uwaga przy ustępie z poprawką")
sprawdz("odstęp" not in w("1", "2"), "bez uwagi przy ustępie bez poprawki")
sprawdz("mowa w art. 48" in w("2") and "ustawy z dnia 24" in w("2"), "„wart. 48”, „zdnia”")
sprawdz("rejonowy miejsca" in w("2"), "„rejonowymiejsca”")
sprawdz("wart jest" in w("3") and "wart. Dwa" in w("3") and "⚠" not in w("3"), "zwykłe słowa bez zmian i bez uwagi")
sprawdz(na_dzien._taki_sam(w("1"), "Art. 1. 1. W razie ukarania sąd wymierza karę łączną. 2. Kara jest wykonalna."),
        "uwaga o odstępie nie psuje porównania dwóch tekstów")

sprawdz("sklejone" in w("4", "1") and "sklejone" not in w("4", "2"), "ta sama fraza w dwóch ustępach: uwaga tylko przy poprawionym")
sprawdz("„w terminie zdnia” zastępuje" in w("5") and "w art.48" in w("5"), "zapis w cudzysłowie zostaje; „wart.48” rozdzielone")

# formy z przeglądu wszystkich t.j. ze słownika (27.12.2026); słowa, które tylko wyglądają na sklejkę, zostają
HTML2 = (art("6", "Wcelu zajęcia. Wzwiązku z wypowiedzeniem, wokresie urlopu, art. 36 § 1 iart. 52, § 2 iw art. 264.",
             "Ustawa wchodzi wżycie z dniem ogłoszenia, a sąd okręgowyjest właściwy.")
         + art("7", "Świadek winnej sprawie, w wjazdach i w celu; to niema znaczenia, wart. Dwa. Nie usuwa się iw rosnących."))
w2 = lambda a: core.extract_pl_article_html("test-sklejki-2", HTML2, a, None)  # noqa: E731
sprawdz(all(x in w2("6") for x in ("W celu zajęcia", "W związku z", "w okresie", "i art. 52", "i w art. 264", "w życie z", "okręgowy jest")),
        "sklejki z przeglądu wszystkich t.j.")
sprawdz(all(x in w2("7") for x in ("winnej", "wjazdach", "niema", "wart. Dwa", "się iw rosnących")) and "⚠" not in w2("7"),
        "formy, które bywają słowami, bez zmian")

# --- różnice pisowni
class Odczyt:
    tekst = "Art. 6. 1. Termin niepóźniej niż 7 dni. 2. Termin nie później niż 9 dni."
    czysty = lambda self: self.tekst  # noqa: E731


h6 = Odczyt.tekst.replace("niepóźniej", "nie później")
sprawdz([core._pisownia_w_pdf(h6, Odczyt(), u) for u in (None, "1", "2")] == [[("nie później", "niepóźniej")]] * 2 + [[]],
        "różnica pisowni tylko przy ustępie, w którym występuje")
r = pdf_tj.roznice_pisowni
sprawdz(r("Termin nie później niż 7 dni.", "Termin niepóźniej niż 7 dni.") == [("nie później", "niepóźniej")], "nie później / niepóźniej")
sprawdz(r("Termin nie później.", "Termin nie później.") == [], "ta sama pisownia")
sprawdz(r("nie więcej i nie więcej", "niewięcej i niewięcej") == [("nie więcej", "niewięcej")], "bez powtórzeń")
sprawdz(r("a bc", "ab c") == [("a bc", "ab c")], "przesunięty odstęp przy tej samej liczbie wyrazów")
sprawdz("niepóźniej" in na_dzien._pisownia_w_kolejnym("Art. 5891. Nie później.", "Art. 589l. Niepóźniej.",
        {"id": "DU/2099/1", "meta": {}, "pierwotny": True, "html": True}), "na dzień: numer z „l” zamiast „1” nie ukrywa różnicy")
sprawdz(r("nie później", "nie wcześniej") == [], "inne słowa: brak listy")
sprawdz(r("art. 6¹ ust. 2", "art. 6[1] ust. 2") == [], "indeks górny to nie pisownia")
a, b = "Art. 5. Nie później niż 3 dni.", "Art. 5. Niepóźniej niż 3 dni."
nast = {"id": "DU/2099/1", "meta": {"displayAddress": "Dz.U. 2099 poz. 1"}, "pierwotny": False, "html": False,
        "data": __import__("datetime").date(2099, 1, 1)}
sprawdz(na_dzien._taki_sam(a, b) and "„niepóźniej” zamiast „nie później”" in na_dzien._pisownia_w_kolejnym(a, b, nast),
        "na dzień: te same słowa, uwaga o pisowni")
sprawdz(na_dzien._pisownia_w_kolejnym(a, a, nast) == "", "na dzień: bez różnic bez uwagi")
# --- „nie” złączone za najnowszym drukiem
l = lambda a, b, raw="niepóźniej niewięcej": pdf_tj.lacz_nie_jak_w_druku(a, b, raw.split())[0]  # noqa: E731
sprawdz(l("Art. 5. Nie  później niż 3 dni, nie więcej.", "Art. 5. Niepóźniej niż 3 dni, niewięcej.")
        == "Art. 5. Niepóźniej niż 3 dni, niewięcej.", "„nie” łączone jak w druku, wielka litera i liczby bez zmian")
sprawdz(l("nie później, a nie później", "niepóźniej, a nie później") == "niepóźniej, a nie później",
        "obie pisownie w jednym artykule: każde miejsce osobno")
sprawdz(l("nie później", "niepóźniej", "nie później") == "nie później", "formy bez potwierdzenia w pdftotext nie przenosimy")
sprawdz(l("w razie sporu", "wrazie sporu", "wrazie") == "w razie sporu", "inny zgubiony odstęp zostaje jak w HTML")
sprawdz(l("nie później", "nie wcześniej") == "nie później" and l("niepóźniej", "nie później") == "niepóźniej",
        "inne słowa albo rozdzielenie w druku: bez zmian")
sprawdz(l("art. 6¹ nie później", "art. 6[1] niepóźniej") == "art. 6¹ niepóźniej", "indeks górny nie przesuwa pozycji")
sprawdz(l("poczynanie później", "poczynanie później") == "poczynanie później", "„nie” na końcu wyrazu to nie partykuła")


sprawdz(l("Nie później. „NIE PÓŹNIEJ”.", "Niepóźniej. „NIEPÓŹNIEJ”.") == "Niepóźniej. „NIEPÓŹNIEJ”.", "wersaliki też")
sprawdz(l("Nie więcej niż 2; nie ½.", "Niewięcej niż 2; nie ½.") == "Niewięcej niż 2; nie ½."
        and l("Nie później².", "Niepóźniej².") == "Nie później².", "znaki spoza liter („½”, „²”) nie przerywają odpowiedzi")
t, zm = pdf_tj.lacz_nie_jak_w_druku("Nie później niż 3 dni; nie później niż 5 dni.",
                                    "Niepóźniejniż 3 dni; niepóźniej niż 5 dni.", ["niepóźniej"])
sprawdz(t == "Nie później niż 3 dni; niepóźniej niż 5 dni." and zm == [("nie później", "niepóźniej")],
        "„niepóźniejniż” to błąd odczytu; lista zawiera tylko wykonane zmiany")


# --- cała odpowiedź: tekst, ikona, źródło i uwagi mówią to samo
def odpowiedz(html, druk, ustep=None):
    from legal_cite import core as c
    key = c._klucz_pl(INFO)
    c._html_cache[key] = html
    c._cache[key] = c._strip_html(html)
    j = pdf_tj.Jednostka("1", "1", druk, [], None)
    od = pdf_tj.OdczytPDF("DU/2099/2", "", "ab" * 32, "2099-01-01", "Dz.U. 2099 poz. 2", "eli2md", "pdftotext", [j], {},
                          True, pdf_tj.tokeny(druk), bytearray())
    od.wiernosc = lambda _: pdf_tj.WynikWiernosci(True)

    async def odczyt(*_):
        return od
    pdf_tj.odczyt, pdf_tj.konwerter_dostepny = odczyt, lambda: True
    tj = [{"id": "DU/2099/2", "html": False, "meta": {"displayAddress": "Dz.U. 2099 poz. 2"}, "zmieniajace": []},
          {"id": "DU/2098/1", "html": True, "html_text": html, "meta": {}, "zmieniajace": []}]
    return asyncio.run(c._odpowiedz_pdf(INFO, tj, "1", ustep, "art. 1"))


INFO = {"pub": "DU", "year": 2090, "pos": 1, "name": "Ustawa testowa"}
H = art("1", "Termin wynosi nie później niż 7 dni.", "Opłata wynosi 9 zł.")
D = "Art. 1. 1. Termin wynosi niepóźniej niż 7 dni. 2. Opłata wynosi 9 zł."
for u in (None, "1"):
    o = odpowiedz(H, D, u)
    sprawdz(o.startswith("📄") and "wynosi niepóźniej niż 7" in o and "„niepóźniej” (HTML: „nie później”)" in o
            and "zrodlo=urzedowy_html_z_pisownia_nie_z_pdf" in o and "pisownia=z_najnowszego_tj" in o
            and "bez_odstepow_i_interpunkcji" in o and "nie_nazywaj_tekstem_urzedowym=tak" in o
            and "DU/2099/2/text.pdf" in o and "abab" in o, f"odpowiedź z przeniesioną pisownią (ustęp {u})")
o = odpowiedz(H, D, "2")
sprawdz(o.startswith("📜") and "⚠" not in o and "zrodlo=urzedowy_html;" in o and "identycznym_brzmieniem" in o,
        "ustęp bez różnicy: tekst urzędowy bez uwagi")
o = odpowiedz(H, D.replace("wynosi niepóźniej", "wynosiniepóźniej"))
sprawdz(o.startswith("📜") and "nie później niż" in o and "zrodlo=urzedowy_html;" in o
        and "pisownia=inna_w_najnowszym_tj" in o and "bez_odstepow_i_interpunkcji" in o, "inna różnica odstępów: tekst z HTML i uwaga")

print("\nBŁĘDÓW:", bledy)
sys.exit(bool(bledy))
