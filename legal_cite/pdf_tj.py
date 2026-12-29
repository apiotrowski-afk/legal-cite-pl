"""Teksty jednolite dostępne tylko w PDF — nieurzędowy odczyt z urzędowego PDF.

Od 2025 r. API ELI Sejmu nie publikuje HTML dla aktów Dziennika Ustaw, więc
najnowsze teksty jednolite kodeksów są wyłącznie w PDF. Ten moduł pobiera
urzędowy PDF, konwertuje go u siebie konwerterem eli2md (przypięta wersja,
pdfplumber) i wycina artykuł z drzewa jednostek redakcyjnych. Wynik jest
NIEURZĘDOWYM odczytem: wiążący pozostaje PDF, a odczyt przechodzi kontrole,
zanim narzędzie go odda — przy wątpliwości wolimy odmówić niż podać treść.

Kontrole wierności odczytu (czy konwersja oddaje dokument):
  1. struktura — nagłówki artykułów idą w kolejności rosnącej, artykuł jest
     węzłem drzewa, a nie tekstem cytowanym w przepisie przejściowym;
  2. warstwa tekstowa PDF — tekst artykułu musi być uporządkowanym podciągiem
     słów odczytanych z tego samego PDF drugim, niezależnym czytnikiem
     (poppler/pdftotext; eli2md czyta przez pdfminer), a słowa pominięte przez
     konwerter w obrębie artykułu muszą w tym miejscu tworzyć nagłówek strony
     albo cały przypis;
  3. starszy tekst jednolity w HTML — źródło urzędowe i niezależne od PDF:
     artykuł identyczny potwierdza odczyt; różny musi mieć wytłumaczenie
     (odnośnik przy jednostce albo nowelizacja między datami obu tekstów).

Aktualność prawna to osobna ocena od wierności: poprawnie odczytany tekst
jednolity może już wymagać uwzględnienia nowelizacji ogłoszonych po nim.
"""
from __future__ import annotations

import asyncio
import bisect
import collections
import dataclasses
import datetime as _dt
import hashlib
import logging
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unicodedata

import httpx

logger = logging.getLogger(__name__)

BASE = "https://api.sejm.gov.pl/eli/acts"
_HEADERS = {"User-Agent": "legal-cite/0.1 (+https://github.com/apiotrowski-afk/legal-cite-pl)"}

# Katalog na pobrane PDF-y i wyniki konwersji. Konwersja kodeksu trwa od 30 s
# (k.c.) do ponad minuty (k.p.c.), więc wynik trzymamy na dysku, pod kluczem
# z sumy PDF i wersji konwertera — zmiana jednego lub drugiego unieważnia cache.
CACHE_DIR = pathlib.Path(os.environ.get("LEGAL_CITE_CACHE")
                         or pathlib.Path(tempfile.gettempdir()) / "legal-cite")

# Największa dopuszczalna przerwa (w słowach) między kolejnymi słowami artykułu
# w warstwie tekstowej PDF: nagłówek strony i przypisy u jej dołu rozdzielają
# treść artykułu, ale nie o więcej niż kilkaset słów (długie przypisy
# z adresami Dz.Urz. UE sięgają kilkuset).
_MAX_PRZERWA = 1500
# Słowa warstwy tekstowej pominięte przez konwerter w obrębie artykułu, których
# nie tłumaczą nagłówki stron, przypisy ani numery odnośników.
_MAX_NIEWYJASNIONE = 0
# Jak daleko (w słowach warstwy) od miejsca pominięcia etykieta punktu/litery może
# wyjaśnić słowo warstwy — pdftotext wypisuje etykiety obok treści, nie w innym miejscu tekstu.
_ZASIEG_ETYKIETY = 60


def wersja_konwertera() -> str:
    try:
        from importlib.metadata import version
        return f"eli2md {version('eli2md')} / pdfplumber {version('pdfplumber')}"
    except Exception:
        return "eli2md (wersja nieznana)"


def wersja_pdftotext() -> str | None:
    if not shutil.which("pdftotext"):
        return None
    try:
        out = subprocess.run(["pdftotext", "-v"], capture_output=True, text=True, timeout=10)
        m = re.search(r"pdftotext version (\S+)", out.stderr + out.stdout)
        return f"pdftotext {m.group(1)}" if m else "pdftotext"
    except Exception:
        return "pdftotext"


def konwerter_dostepny() -> bool:
    try:
        import eli2md.pdf  # noqa: F401
        import eli2md.tree  # noqa: F401
        return True
    except Exception:
        return False


# --- normalizacja tekstu do porównań --------------------------------------

def _indeks(ch: str) -> bool:
    """Czy znak jest cyfrą lub literą w indeksie górnym (²,ᵃ)."""
    if ch.isascii():
        return False
    n = unicodedata.normalize("NFKC", ch)
    return n != ch and n.isalnum()


OPC = "\x01"  # znacznik słowa opcjonalnego (indeks górny numeru jednostki)


def _rozdziel_indeksy(s: str) -> str:
    """„22¹ᵃ” → „22 \x011a”: indeks staje się osobnym słowem (w druku 2026 r.
    „22[1a]”), oznaczonym jako opcjonalne — pdftotext gubi indeks złożony
    prawdziwym pismem górnym („Art. 18 .” zamiast „Art. 18⁴.”), więc jego brak
    w warstwie tekstowej nie może przesądzać o odmowie."""
    out, poprzedni = [], False
    for ch in s:
        jest = _indeks(ch)
        if jest and not poprzedni:
            out.append(" " + OPC)
        out.append(unicodedata.normalize("NFKC", ch) if jest else ch)
        poprzedni = jest
    return "".join(out)


_PRZYPIS_RE = re.compile(r"\[\^([^\]\s]+)\]")

_NOTKA_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+⁾")
# etykieta odnośnika redakcyjnego „I)” (t.j.: „1)I) Niniejsza ustawa…”, „I) Odnośnik dodany
# przez…”): pdftotext wypisuje ją osobno, a jako słowo „i” nie była pomijana przy porównaniu
# z warstwą — odmowa dla artykułów ze strony z tym odnośnikiem (O.p. art. 3; #6, propozycja
# @PolskiAgentW: 491 t.j. 2025–2026 bez HTML, odmów 341 → 313, nowych 0)
# Tylko w pozycji etykiety — po numerze odnośnika („1)I)”), po „⁾”, na początku wiersza
# albo przypisu („[^1]: I) Niniejsza…”, „…2023). I) Odnośnik…”) i przed wielką literą lub
# cyfrą; w treści („załącznik I) rozporządzenia”) liczba rzymska zostaje, bo inaczej
# zmiana „I” → „II” przechodziłaby porównanie jako identyczna (przegląd Astry).
_RZYMSKA_ETYKIETA_RE = re.compile(
    r"(?:(?<=\d\))|(?<=⁾)|(?<=[.:)]\s)|^)[ \t]*[IVX]{1,4}\)(?=\s+[A-ZĄĆĘŁŃÓŚŹŻ\d])", re.M)
_SLOWO_RE = re.compile(r"\x01?[^\W_]+", re.UNICODE)
_LITERA_CYFRA_RE = re.compile(r"(?<=[^\W\d_])(?=\d)", re.UNICODE)


def tokeny(s: str, opcjonalne: bool = False) -> list[str]:
    """Słowa do porównań: bez odnośników, NFKC, małe litery, same znaki
    alfanumeryczne. Cyfra doklejona do litery („zdrowotnej44” — numer
    odnośnika bez odstępu) to osobne słowo. Z opcjonalne=True słowa z indeksu
    górnego zaczynają się znacznikiem OPC."""
    s = _PRZYPIS_RE.sub(" ", s)
    s = _NOTKA_RE.sub(" ", s)
    s = _RZYMSKA_ETYKIETA_RE.sub(" ", s)
    s = _rozdziel_indeksy(s)
    s = unicodedata.normalize("NFKC", s).lower()
    s = _LITERA_CYFRA_RE.sub(" ", s)
    # „\x01§ 1” → znacznik przechodzi na słowo „1”, znak § i tak wypada
    s = re.sub(r"\x01([\W_]+)", lambda m: m.group(1) + OPC, s)
    out = _SLOWO_RE.findall(s)
    return out if opcjonalne else [t.lstrip(OPC) for t in out]


def _tokeny_pdftotext(raw: str) -> list[str]:
    return _tokeny_warstwy(raw)[0]


# Wartość maski wyjasnienia_warstwy() na pierwszym słowie treści przypisu (inne
# wyjaśnione słowa mają 1).
POCZATEK_PRZYPISU = 2

# Znaczniki słów warstwy (drugi wynik _tokeny_warstwy):
ODN = 1    # numer odnośnika przy tekście: „5a)1) zasobach”, „z późn. zm.2))”, „Oddział 21 14)⏎”,
           # drugi z rzędu: „Art. 1.2) 3) Kodeks”
ETYK = 2   # numer w osobnym wierszu „4)” — etykieta punktu albo numer przypisu u dołu strony
WIERSZ = 3  # numer na początku wiersza z tekstem „103) Ze zmianą…” — punkt albo przypis
STOPKA = 4  # stopka strony tekstu ujednoliconego: sama data „2015-01-07” w wierszu
STRONA = 5  # numer strony Dz.U./M.P. w osobnym wierszu, w myślnikach: „– 41 –”
# po końcu strony (\f) tekstu ujednoliconego KS: „©Kancelaria Sejmu⏎⏎s. 3/56”
_STOPKA_KS_RE = re.compile(r"\f\s*©\s*Kancelaria Sejmu\s+s\.\s*\d+/\d+")
_ZNACZNIK_RE = re.compile(r"(?P<odn>(?<=[^\s\d(])\d{1,3}(?=\))|(?<=\S[ \t])\d{1,3}(?=\)[.,;:]?[ \t]*$)"
                          r"|(?<=\d\) )\d{1,3}(?=\)))"
                          r"|(?P<etyk>(?m:^)(?:\d{1,3}|\d{1,3}[a-z]{1,3}|[a-z]{1,2})(?=\)[ \t]*$))"
                          r"|(?P<wiersz>(?m:^)(?:\d{1,3}|\d{1,3}[a-z]{1,3}|[a-z]{1,2})(?=\)[ \t]+\S))"
                          r"|(?m:^)§[ \t]*(?P<par>\d{1,4}[a-z]{0,3})(?=\.)"
                          r"|(?P<stopka>(?m:^)\d{4}-\d{2}-\d{2}(?:[ \t]+\d{4}-\d{2}-\d{2})*(?=[ \t]*$))"
                          r"|(?<=–)[ \t]*(?P<strona>\d{1,4})(?=[ \t]*–[ \t]*$)", re.M)


def _tokeny_warstwy(raw: str) -> tuple[list[str], bytearray]:
    """Słowa warstwy pdftotext i ich znaczniki (ODN, ETYK, 0). Znaczniki pochodzą
    z zapisu samej warstwy: odnośnik stoi w niej bez odstępu przed „)”, numer przypisu
    u dołu strony — w osobnym wierszu. Numeracja przypisów w odczycie eli2md bywa inna
    niż w druku, więc o tym, czy cyfra jest odnośnikiem, rozstrzyga układ warstwy."""
    # łamanie wyrazu na końcu wiersza: „wynagro-\ndzenia” → „wynagrodzenia”
    raw = re.sub(r"(\w)-\n(?=[a-ząćęłńóśźż])", r"\1", raw)
    # etykiety „I)” usuwamy na całej warstwie PRZED podziałem na kawałki: wzorzec patrzy na
    # znak przed etykietą („1)I)”), a ten po podziale zostałby w poprzednim kawałku
    raw = _RZYMSKA_ETYKIETA_RE.sub(" ", raw)
    daty_ks = {m.group("stopka") for m in _ZNACZNIK_RE.finditer(raw)
               if m.group("stopka") and _STOPKA_KS_RE.match(raw[m.end():].lstrip(" \t\n"))}
    out: list[str] = []
    znaczniki = bytearray()
    pos = 0
    for m in _ZNACZNIK_RE.finditer(raw):
        kawalek = tokeny(raw[pos:m.start()])
        out += kawalek
        znaczniki += bytes(len(kawalek))
        if m.group("stopka"):
            t = tokeny(m.group(0))
            out += t
            # stopka tekstu ujednoliconego Kancelarii Sejmu: data na dole strony, a za końcem
            # strony nagłówek „©Kancelaria Sejmu s. N/M”. Sama data przed końcem strony (nawet
            # powtórzona) może być treścią przepisu (Astra 15.12) — bez tego układu nie maskujemy.
            dalej = raw[m.end():].lstrip(" \t\n\f")
            # ta sama data przed nagłówkiem KS następnej strony albo na samym końcu tekstu
            # (ostatnia strona nie ma już następnego nagłówka), gdy dokument ma układ KS
            stopka = bool(_STOPKA_KS_RE.match(raw[m.end():].lstrip(" \t\n"))) or (
                not dalej and m.group(0) in daty_ks)
            znaczniki += bytes([STOPKA if stopka else 0]) * len(t)
        elif m.group("strona"):
            out.append(m.group("strona"))
            znaczniki.append(STRONA)
        elif m.group("par"):                  # „§ 3.” na początku wiersza — etykieta paragrafu
            out.append(m.group("par"))
            znaczniki.append(WIERSZ)
        else:
            out.append(m.group(0))
            znaczniki.append(ODN if m.group("odn") else ETYK if m.group("etyk") else WIERSZ)
        pos = m.end()
    kawalek = tokeny(raw[pos:])
    out += kawalek
    znaczniki += bytes(len(kawalek))
    return out, znaczniki


# --- drzewo jednostek z Markdown eli2md -----------------------------------

@dataclasses.dataclass
class Jednostka:
    num: str                 # numer w zapisie źródła: „18³ᵈ”, „36a”
    klucz: str               # zapis kanoniczny jak w data-id HTML: „18_3d”, „36a”
    tekst: str               # tekst artykułu: tylko obowiązujące brzmienia podjednostek (ze znacznikami OPC)
    odnosniki: list[str]     # numery przypisów przy tej jednostce
    data: _dt.date | None    # od kiedy obowiązuje to brzmienie (z odnośnika), gdy znana
    pelny: str = ""          # tekst ze WSZYSTKIMI wydrukowanymi brzmieniami — do kontroli wierności
    uwagi: list = dataclasses.field(default_factory=list)  # wybór brzmień podjednostek
    niejednoznaczne: bool = False  # kilka brzmień podjednostki bez czytelnej daty
    wlasny_odnosnik: str | None = None  # odnośnik przy samym oznaczeniu artykułu
    # Kontekst za jednostką w tym samym odczycie (nagłówki działów/rozdziałów i początek
    # następnej jednostki): kontrola dopasowuje go razem z jednostką, żeby ucięta końcówka
    # nie zostawała poza sprawdzanym zakresem warstwy (przegląd Astry 2026-12-01: 377/377
    # artykułów u.f.p. z uciętymi słowami przechodziło kontrolę).
    kontekst_za: str = ""
    odnosniki_za: list = dataclasses.field(default_factory=list)  # odnośniki w kontekście
    koniec_dokumentu: bool = False   # za jednostką nie ma już nic w odczycie

    def czysty(self) -> str:
        """Tekst do pokazania: bez znaczników opcjonalności."""
        return self.tekst.replace(OPC, "")


def kanon_md(num: str) -> str | None:
    """„18³ᵈ” → „18_3d”, „5[1q]” → „5_1q”, „36a” → „36a”, „59aa” → „59aa”,
    „22” → „22”."""
    m = re.match(r"^(\d+)([a-ząćęłńóśźż]*)(.*)$", num.strip())
    if not m:
        return None
    reszta = m.group(3).replace("[", "").replace("]", "").strip(". ")
    idx = unicodedata.normalize("NFKC", reszta).lower()
    if idx and not re.fullmatch(r"\d+[a-ząćęłńóśźż]*", idx):
        return None
    return m.group(1) + m.group(2) + (f"_{idx}" if idx else "")


# Etykiety jednostek niższych niż artykuł są w tekście do porównań opcjonalne
# (znacznik OPC): pdftotext wypisuje numery punktów osobno od ich treści, więc
# w warstwie tekstowej stoją w innym miejscu niż w odczycie.
_ETYKIETY = {"art": "Art. {n}.", "par": OPC + "§ {n}.", "ust": OPC + "{n}.",
             "pkt": OPC + "{n})", "lit": OPC + "{n})", "tir": "–"}
# Nagłówek jednostki systematyzującej („DZIAŁ PIĄTY”, „CZĘŚĆ PIERWSZA POSTĘPOWANIE
# ROZPOZNAWCZE”, „Rozdział I”), który konwerter potrafi przypisać jako tekst do
# poprzedzającego go artykułu — zwłaszcza po „(uchylony)”. Od niego w dół nic
# już nie należy do artykułu.
_NAGLOWEK_RE = re.compile(
    r"^(?:(?:DZIAŁ|ROZDZIAŁ|ODDZIAŁ|TYTUŁ|KSIĘGA|CZĘŚĆ)\s+[A-ZĄĆĘŁŃÓŚŹŻIVXLC\d]+\b"
    r"|(?:Dział|Rozdział|Oddział|Tytuł|Księga|Część)\s+(?:[IVXLC]+|\d+[a-z]?)\b\.?\s*$)")


_PODJEDNOSTKI = {"par": "§", "ust": "ust.", "pkt": "pkt", "lit": "lit."}
_WLASNY_RE = re.compile(r"\s*(?:\(\s*\w+(?:\s+\w+)?\s*\)\s*)?\[\^([^\]\s]+)\]")


def _wlasny_odnosnik(node: dict) -> str | None:
    """Numer odnośnika stojącego przy samym oznaczeniu jednostki („2c)[^27]
    przeciwdziałać…”, „(uchylony)[^68]”) — a nie gdziekolwiek w jej treści ani
    w podjednostkach."""
    m = _WLASNY_RE.match(node.get("text") or "")
    return m.group(1).split("_")[0] if m else None


def _wybierz_dzieci(dzieci: list[dict], wyb: dict) -> list[dict]:
    """Zostawia obowiązujące brzmienie podjednostki drukowanej kilka razy.

    Tekst jednolity drukuje czasem dwa brzmienia tego samego paragrafu albo
    ustępu: dotychczasowe (odnośnik „obowiązuje do wejścia w życie zmiany…”) i
    nowe („wejdzie w życie z dniem…”). Art. 131¹ᵃ § 1 k.p.c. w t.j. 2026: do
    31.05.2026 i od 1.06.2026. Rozstrzyga data z odnośnika przy jednostce.

    Pomija też podjednostkę wydrukowaną raz, ale dodaną nowelizacją, która
    jeszcze nie weszła w życie (art. 94 pkt 2c k.p. w t.j. 2026: od 5.11.2026)."""
    from legal_cite.core import (_data_wejscia, _jeszcze_nie, _uwaga_pominieta,
                                 _wybierz_brzmienie)

    # brzmienia tej samej jednostki stoją bezpośrednio po sobie
    grupy: list[tuple[tuple, list[int]]] = []
    for i, ch in enumerate(dzieci):
        if ch.get("type") not in _PODJEDNOSTKI:
            continue
        k = (ch["type"], str(ch.get("num")))
        if grupy and grupy[-1][0] == k and grupy[-1][1][-1] == i - 1:
            grupy[-1][1].append(i)
        else:
            grupy.append((k, [i]))
    pomin: set[int] = set()
    for (typ, num), idx in grupy:
        if len(idx) < 2:
            stan = _jeszcze_nie(wyb["przypisy"], _wlasny_odnosnik(dzieci[idx[0]]), wyb["dzis"])
            if stan and stan[1]:
                pomin.add(idx[0])
                wyb["uwagi"].append(_uwaga_pominieta(f"{_PODJEDNOSTKI[typ]} {num}", stan[0]))
            elif stan:
                wyb["niejednoznaczne"] = True
                wyb["uwagi"].append(f"{_PODJEDNOSTKI[typ]} {num}: jedyne wydrukowane brzmienie "
                                    f"obowiązuje dopiero od {stan[0]:%d.%m.%Y}")
            continue
        daty = []
        for i in idx:
            m = _PRZYPIS_RE.search(dzieci[i].get("text") or "")
            daty.append(_data_wejscia(wyb["przypisy"], m.group(1).split("_")[0]) if m else None)
        wybor, nieznane = _wybierz_brzmienie(daty, wyb["dzis"])
        opis = f"{_PODJEDNOSTKI[typ]} {num}"
        if nieznane:
            wyb["niejednoznaczne"] = True
            wyb["uwagi"].append(f"{opis}: {len(idx)} brzmienia bez czytelnej daty wejścia w życie")
            continue
        pomin.update(i for j, i in enumerate(idx) if j != wybor)
        d = daty[wybor]
        wyb["uwagi"].append(
            f"⚠ Tekst jednolity drukuje {len(idx)} brzmienia {opis}. "
            + (f"Powyżej brzmienie obowiązujące od {d:%d.%m.%Y}." if d else
               "Powyżej brzmienie obowiązujące w dniu tego tekstu jednolitego.")
            + "".join(f" Kolejne wchodzi w życie {x:%d.%m.%Y}." for x in daty if x and x > wyb["dzis"]))
    return [ch for i, ch in enumerate(dzieci) if i not in pomin]


def _wybierz_zdania(tekst: str, wyb: dict) -> str:
    """Zdanie wydrukowane w dwóch brzmieniach jedno po drugim: „stare.[^A] nowe.[^B]”,
    gdzie odnośnik A mówi „Zdanie … w tym brzmieniu obowiązuje do wejścia w życie
    zmiany, o której mowa w odnośniku B”, a B podaje datę nowego brzmienia (art. 505
    k.p.k., t.j. 2026: od 1.10.2029). Gdy nowe brzmienie jeszcze nie obowiązuje,
    wycinamy je (od A do B włącznie) — początek nowego zdania wyznacza odnośnik A.
    Gdy już obowiązuje, początku STAREGO zdania nie da się pewnie wyznaczyć, więc
    para zostaje i jednostka będzie niejednoznaczna (odmowa)."""
    from legal_cite.core import _ZDANIE_DO_ZMIANY_RE, _data_wejscia
    for m in list(_PRZYPIS_RE.finditer(tekst))[::-1]:  # od końca: wycięcia nie przesuwają wcześniejszych
        z = _ZDANIE_DO_ZMIANY_RE.search(wyb["przypisy"].get(m.group(1)) or "")
        if not z:
            continue
        nast = _PRZYPIS_RE.search(tekst, m.end())
        if not nast or nast.group(1) != z.group(2):
            continue
        d = _data_wejscia(wyb["przypisy"], z.group(2))
        if d is None or d <= wyb["dzis"]:
            continue
        tekst = tekst[:m.start()] + tekst[nast.end():]
        wyb["zdania_ok"].add(m.group(1))
        wyb["uwagi"].append(f"⚠ Zdanie {z.group(1)}: tekst jednolity drukuje dwa brzmienia; powyżej "
                            f"obowiązujące, nowe wchodzi w życie {d:%d.%m.%Y}.")
    return tekst


def _tekst_wezla(node: dict, odn: list[str], stop: list[bool], wyb: dict | None = None,
                 z_odnosnikami: bool = False) -> str:
    typ = node.get("type")
    czesci = []
    if typ in _ETYKIETY:
        czesci.append(_ETYKIETY[typ].format(n=node.get("num", "")))
    if node.get("text"):
        czesci.append(_wybierz_zdania(node["text"], wyb) if wyb is not None else node["text"])
    dzieci = node.get("children") or []
    if wyb is not None:
        dzieci = _wybierz_dzieci(dzieci, wyb)
    for ch in dzieci:
        if stop[0]:
            break
        if ch.get("type") in ("heading", "signature", "note"):
            stop[0] = True
            break
        if ch.get("type") == "text" and _NAGLOWEK_RE.match(_PRZYPIS_RE.sub("", ch.get("text") or "")):
            stop[0] = True
            break
        czesci.append(_tekst_wezla(ch, odn, stop, wyb, z_odnosnikami))
    s = " ".join(c for c in czesci if c)
    if not z_odnosnikami:       # z_odnosnikami: znaczniki [^n] zostają w tekście (kontekst)
        odn.extend(_PRZYPIS_RE.findall(s))
        s = _PRZYPIS_RE.sub("", s)
    s = re.sub(r"(?m)^\\(?=[>#])", "", s)
    return re.sub(r"\s+", " ", s).strip()


def jednostki_md(md: str, przypisy: dict[str, str],
                 dzis: _dt.date | None = None) -> tuple[list[Jednostka], bool]:
    """Artykuły z drzewa eli2md w kolejności dokumentu oraz flaga, czy ich
    numery rosną monotonicznie (drugie brzmienie tego samego artykułu jest
    dozwolone — stoi obok pierwszego). dzis — dzień, na który wybierane są
    obowiązujące brzmienia (domyślnie dzisiejszy)."""
    from eli2md.tree import md_to_tree
    from legal_cite.core import _data_wejscia, _zdania_dwa_brzmienia

    drzewo = md_to_tree(md)
    # Tekst jednolity jest załącznikiem do obwieszczenia Marszałka Sejmu, więc
    # artykuły ustawy stoją w załączniku, a nie w treści głównej. Bierzemy ten
    # blok dokumentu, w którym jest najwięcej artykułów.
    bloki = [drzewo.get("body") or []] + [a.get("body") or [] for a in drzewo.get("annexes") or []]
    # rozporządzenie nie ma artykułów — jednostką główną są paragrafy („par”)
    glowna = "art" if any(n.get("type") == "art" for b in bloki for n in b) else "par"
    i_bloku = max(range(len(bloki)), key=lambda i: sum(1 for n in bloki[i] if n.get("type") == glowna))
    wezly = bloki[i_bloku]
    tytuly = [None] + [a.get("heading") or "" for a in drzewo.get("annexes") or []]  # „Załącznik nr 1”
    out: list[Jednostka] = []
    monotonicznie, poprzedni = True, -1
    for poz_wezla, node in enumerate(wezly):
        if node.get("type") != glowna:
            continue
        num = str(node.get("num", ""))
        klucz = kanon_md(num)
        if not klucz:
            continue
        baza = int(re.match(r"\d+", klucz).group(0))
        if baza < poprzedni:
            monotonicznie = False
        poprzedni = baza
        odn: list[str] = []
        pelny = _tekst_wezla(node, odn, [False])
        wyb = {"przypisy": przypisy, "dzis": dzis or _dt.date.today(), "uwagi": [],
               "niejednoznaczne": False, "zdania_ok": set()}
        odn_wyb: list[str] = []
        tekst = _tekst_wezla(node, odn_wyb, [False], wyb)
        # data brzmienia artykułu: z odnośnika przy jego oznaczeniu, a nie z
        # pierwszego odnośnika w treści — ten bywa odnośnikiem paragrafu
        # (art. 860 k.c.: „Dodany…” przy § 3 nie datuje całego artykułu)
        wlasny = _wlasny_odnosnik(node)
        data = _data_wejscia(przypisy, wlasny) if wlasny else None
        zdania = _zdania_dwa_brzmienia(przypisy, odn_wyb)  # tylko nierozstrzygnięte wystąpienia (#13)
        if zdania:
            wyb["niejednoznaczne"] = True
            wyb["uwagi"] += zdania
        kontekst, odn_za, koniec = _kontekst_za(wezly, poz_wezla, glowna, bloki, i_bloku, tytuly)
        out.append(Jednostka(num, klucz, tekst, odn, data, pelny=pelny,
                             uwagi=wyb["uwagi"], niejednoznaczne=wyb["niejednoznaczne"],
                             wlasny_odnosnik=wlasny, kontekst_za=kontekst,
                             odnosniki_za=odn_za, koniec_dokumentu=koniec))
    return out, monotonicznie


# Ile słów następnej jednostki dopasowujemy za sprawdzaną; nagłówki działów i rozdziałów
# między nimi wchodzą w całości (do _MAX_KONTEKST słów łącznie).
_KONTEKST_SLOW = 10
_MAX_KONTEKST = 80


def _tekst_kontekstu(node: dict) -> str:
    """Tekst węzła ze znacznikami odnośników [^n] (odnośniki liczy _kontekst_za)."""
    if node.get("type") == "heading":
        return f"{node.get('label') or ''} {node.get('text') or ''}"
    return _tekst_wezla(node, [], [False], z_odnosnikami=True)


def _ogon_wezla(node: dict, stop: list[bool], out: list[str]) -> None:
    """Tekst dzieci węzła od miejsca, w którym _tekst_wezla (bez wyboru brzmień, jak dla
    `pelny`) przestaje czytać: nagłówek działu/rozdziału, podpis albo uwaga wpięte przez
    eli2md do ostatniego artykułu i wszystko za nimi. Warunki ucięcia jak w _tekst_wezla."""
    for ch in node.get("children") or []:
        if not stop[0]:
            if ch.get("type") in ("heading", "signature", "note") or (
                    ch.get("type") == "text"
                    and _NAGLOWEK_RE.match(_PRZYPIS_RE.sub("", ch.get("text") or ""))):
                stop[0] = True
            else:
                _ogon_wezla(ch, stop, out)
                continue
        out.append(_tekst_kontekstu(ch))


def _kontekst_za(wezly: list[dict], poz: int, glowna: str, bloki: list[list[dict]],
                 i_bloku: int, tytuly: list) -> tuple[str, list[str], bool]:
    """Tekst stojący w odczycie za jednostką wezly[poz]: wszystko do początku następnej
    jednostki głównej włącznie z jej pierwszymi słowami; za ostatnią jednostką bloku —
    początek następnego bloku (załącznika). Zwraca (tekst, odnośniki w nim, czy koniec
    dokumentu)."""
    czesci: list[str] = []
    odn: list[str] = []
    slow = 0

    def dodaj(tekst: str, limit: int) -> None:
        """Pierwsze `limit` słów tekstu (ze znacznikami [^n]); odnośniki liczą się tylko
        te, które stoją w dodanej części — reszta następnej jednostki nie jest sprawdzana."""
        nonlocal slow
        wszystkie: list[str] = []
        przy: list[tuple[int, str]] = []          # (słów przed odnośnikiem, numer)
        for kawalek in re.split(r"(\[\^[^\]\s]+\])", tekst):
            m = _PRZYPIS_RE.fullmatch(kawalek)
            if m:
                przy.append((len(wszystkie), m.group(1)))
            else:
                wszystkie += tokeny(kawalek, opcjonalne=True)
        # nie ucinamy między liczbą a jej indeksem górnym („art. 99 | ²” — w warstwie „992”)
        n = max(0, min(limit, len(wszystkie)))
        while 0 < n < len(wszystkie) and wszystkie[n].startswith(OPC):
            n += 1
        dodane = wszystkie[:n]
        # odnośnik za ostatnim dodanym słowem ucinanego tekstu leży poza sprawdzanym zakresem;
        # tekst dodany w całości (nagłówek „DZIAŁ JEDENASTY (uchylony)[^51]”) — wszystkie
        odn.extend(nr for przed, nr in przy if przed < n or n == len(wszystkie))
        if dodane:
            czesci.append(" ".join(dodane))
            slow += len(dodane)

    ogon: list[str] = []
    _ogon_wezla(wezly[poz], [False], ogon)
    for tekst in ogon:
        dodaj(tekst, _MAX_KONTEKST - slow)
    for i in range(poz + 1, len(wezly)):
        node = wezly[i]
        if slow >= _MAX_KONTEKST:
            return " ".join(czesci), odn, False
        tekst = _tekst_kontekstu(node)
        if node.get("type") == glowna:
            dodaj(tekst, _KONTEKST_SLOW)
            return " ".join(czesci), odn, False
        dodaj(tekst, _MAX_KONTEKST - slow)
    # za ostatnią jednostką bloku: początek następnego niepustego bloku (załącznika)
    for i in range(i_bloku + 1, len(bloki)):
        przed = slow
        if tytuly[i]:
            dodaj(tytuly[i], _MAX_KONTEKST - slow)
        for node in bloki[i]:
            if slow - przed >= _KONTEKST_SLOW:
                break
            dodaj(_tekst_kontekstu(node), _KONTEKST_SLOW - (slow - przed))
        if slow > przed:
            return " ".join(czesci), odn, False
    # dalej w odczycie nie ma już nic: za kontekstem warstwa może mieć tylko nagłówki i przypisy
    return " ".join(czesci), odn, True


# Definicja przypisu z kolejnymi akapitami: eli2md zapisuje je po pustym
# wierszu z wcięciem 4 spacji (składnia przypisów Markdown) — przypis 1 u.p.k.
# to lista wdrażanych dyrektyw, po jednej w akapicie.
_PRZYPIS_DEF_RE = re.compile(
    r"(?m)^\[\^([^\]\s]+)\]:\s*(.*(?:\n(?!\[\^|\n).*|\n(?:[ \t]*\n)+ {4}.*)*)")


def przypisy_md(md: str) -> dict[str, str]:
    mapa: dict[str, str] = {}
    for m in _PRZYPIS_DEF_RE.finditer(md):
        mapa.setdefault(m.group(1), re.sub(r"\s+", " ", m.group(2)).strip())
        # odesłania w przypisach używają numeru bez przyrostka strony
        mapa.setdefault(m.group(1).split("_")[0], mapa[m.group(1)])
    return mapa


# --- kontrola wierności: warstwa tekstowa PDF (pdftotext) -----------------

@dataclasses.dataclass
class WynikWiernosci:
    ok: bool
    powod: str = ""
    niewyjasnione: list[str] = dataclasses.field(default_factory=list)


def _styk_cyfr(a: str, b: str) -> bool:
    """Czy złączenie a+b skleiłoby dwie liczby („1” + „5” → „15”). Takiego złączenia nie
    tłumaczy łamanie wyrazu, a zaciera ono różnicę między „1,5%” a „15%”."""
    return bool(a) and bool(b) and a[-1].isdigit() and b[0].isdigit()


def _dopasuj(md_tok: list[str], raw_tok: list[str], start: int, max_przerwa: int,
             pomin: bytearray | None = None, znaczniki: bytearray | None = None,
             pominiete: list[tuple[int, str]] | None = None, granica: int | None = None,
             slad: dict | None = None) -> tuple[int, int, list[int]] | None:
    """Dopasowuje słowa artykułu jako uporządkowany podciąg warstwy tekstowej
    od pozycji start. Zwraca (pierwsza, za_ostatnią, pozycje_dopasowane) albo
    None. Toleruje wyraz złamany na końcu wiersza (dwa słowa warstwy = jedno
    słowo artykułu) i odwrotnie (słowo warstwy = dwa słowa artykułu). Słowo
    opcjonalne (indeks górny) może w warstwie nie wystąpić. Pozycje oznaczone
    w pomin (nagłówki stron, przypisy) nie są treścią: słowo artykułu nie może
    się do nich dopasować („w” z przypisu zamiast „W sprawach…” za nim).
    znaczniki — znaczniki warstwy (_tokeny_warstwy): liczba z doklejonym odnośnikiem
    musi mieć w warstwie znacznik ODN.
    pominiete — gdy podana, dostaje (indeks w md_tok, słowo, pozycja warstwy w chwili pominięcia)
    słów opcjonalnych, których nie dopasowano. granica + slad — slad["kontekst"] dostaje pozycję pierwszego słowa warstwy
    dopasowanego do md_tok[granica:] (kontekstu za jednostką), a slad["doklejone"] —
    pozycje liczb z doklejonym odnośnikiem (każda zużywa jeden zapas odnośników)."""
    i, j = start, 0
    pozycje: list[int] = []
    pierwsza = -1
    n_md, n_raw = len(md_tok), len(raw_tok)
    while j < n_md:
        t = md_tok[j]
        opcjonalne = t.startswith(OPC)
        t = t.lstrip(OPC)
        nast = md_tok[j + 1].lstrip(OPC) if j + 1 < n_md else None
        # warstwa gubi indeks („art. 6¹ ust. 1” → „art 6 ust 1”), a następne
        # słowo odczytu stoi w niej od razu: indeks pomijamy, zamiast dopasować
        # go do takiej samej cyfry o kilka słów dalej (tu: „1” z „ust. 1”)
        if opcjonalne and nast is not None and i < n_raw and raw_tok[i] == nast and t != nast:
            if pominiete is not None:
                pominiete.append((j, t, i))
            j += 1
            continue
        k, limit = i, min(n_raw, i + (3 if opcjonalne else max_przerwa) + 1)
        trafiony = None
        while k < limit:
            if pomin is not None and pomin[k]:
                k += 1
                limit = min(n_raw, limit + 1)
                continue
            r = raw_tok[k]
            if r == t:
                trafiony = (k + 1, 1)
                break
            # wyraz złamany: obie połowy muszą być treścią — „nie” + „Złożony” z przypisu
            # nie składa się w „niezłożony” (Astra)
            if (k + 1 < n_raw and raw_tok[k] + raw_tok[k + 1] == t
                    and not _styk_cyfr(raw_tok[k], raw_tok[k + 1])
                    and not (pomin is not None and pomin[k + 1])):
                # Drugiej połowy NIE liczymy jako użytej: bez dowodu łamania wyrazu (łącznik na
                # końcu wiersza skleja już _tokeny_warstwy) „Ponad to” w warstwie nie potwierdza
                # odczytu „Ponadto” (Astra 6.12, runda 2). Druga połowa zostaje do wyjaśnienia
                # jak każde inne słowo — zwykle więc takie złączenie kończy się odmową.
                trafiony = (k + 2, 1)
                break
            # słowo warstwy = dwa słowa odczytu; liczba z indeksem górnym („Art. 6¹.” →
            # „61”) łączy się tylko z indeksem (OPC), nigdy z kolejną zwykłą liczbą
            if (nast is not None and r == t + nast
                    and (not _styk_cyfr(t, nast) or md_tok[j + 1].startswith(OPC))):
                trafiony = (k + 1, 2)
                break
            # numer odnośnika doklejony do liczby bez odstępu („pkt 10–20⁵” → „205”):
            # liczba + 1–2 cyfry, tylko gdy warstwa zapisuje to jak odnośnik („20⁵⁾” →
            # „205)” bez odstępu, znacznik ODN), a tuż za nią następne słowo artykułu.
            # Bez znacznika „50” przechodziło jako „5” (Astra).
            # Numer odnośnika nie zaczyna się od zera („20)” to nie „2” + odnośnik „0”), a każde
            # takie dopasowanie zużywa zapas odnośników jednostki (slad["doklejone"]).
            if (t.isdigit() and r.startswith(t) and r[len(t):].isdigit() and len(r) - len(t) <= 2
                    and not r[len(t):].startswith("0")
                    and znaczniki is not None and znaczniki[k] == ODN
                    and nast is not None and k + 1 < n_raw and raw_tok[k + 1] == nast):
                trafiony = (k + 1, 1)
                if slad is not None:
                    slad.setdefault("doklejone", []).append(k)
                break
            k += 1
        if trafiony is None:
            if opcjonalne:
                if pominiete is not None:
                    pominiete.append((j, t, i))
                j += 1
                continue
            return None
        if pierwsza < 0:
            pierwsza = k
        if slad is not None and granica is not None and j >= granica and "kontekst" not in slad:
            slad["kontekst"] = k
        pozycje.append(k)
        i, skok = trafiony
        j += skok
    if pierwsza < 0:
        return None
    return pierwsza, i, pozycje


# Nagłówek strony „Dziennik Ustaw – 77 – Poz. 795” pdftotext wypisuje różnie:
# numer strony bywa przed nim albo za nim, a „Poz. 795” dopiero po pierwszym
# wierszu treści („Dziennik Ustaw – 77 – n – okres spłaty… Poz. 795”). Tyle
# słów może dzielić „Dziennik Ustaw” od „Poz. N”.
_MAX_ROZSUNIECIE = 80


def _ciag_przypisu(raw_tok: list[str], q: int, cel: str, stop: bytearray) -> tuple[int, int]:
    """Od pozycji q zbiera słowa warstwy, dopóki składają się na cel (słowa
    przypisu zlepione w jeden napis; liczby pomijane po obu stronach, bo
    pdftotext wypisuje numerację wyliczeń osobno od treści). Zwraca (pozycja
    za ostatnim zebranym słowem, liczba dopasowanych znaków)."""
    zebrane, n = 0, len(raw_tok)
    while q < n and zebrane < len(cel) and not stop[q]:
        t = raw_tok[q]
        if not t.isdigit():
            if not cel.startswith(t, zebrane):
                break
            zebrane += len(t)
        q += 1
    return q, zebrane


def wyjasnienia_warstwy(raw_tok: list[str], przypisy: dict[str, str], pos: str,
                        znaczniki: bytearray | None = None) -> bytearray:
    """Dla każdego słowa warstwy tekstowej: czy należy do nagłówka strony albo
    do przypisu wydrukowanego u dołu strony (1), czy do treści (0).

    Słowo warstwy pominięte w odczycie artykułu jest wytłumaczone tylko wtedy,
    gdy stoi w takim miejscu — nie wystarcza, że to samo słowo występuje
    w którymś przypisie aktu. Inaczej kontrola przepuszczała odczyt art. 80
    k.k. bez słowa „kary”, bo „kary” jest w innym przypisie tego kodeksu.

    Przypis to pełna treść któregoś przypisu aktu, słowo po słowie, w bloku
    przypisów sięgającym końca strony (za nim kolejny przypis albo nagłówek
    następnej strony; numery przypisów pdftotext wypisuje osobno, więc nie są
    wymagane). Przypis przeniesiony na następną stronę: początek kończy się
    nagłówkiem strony, a reszta stoi na następnej stronie w takim samym bloku
    — bez tej reszty ostatnie słowa treści przed końcem strony („…wskazany w”)
    uchodziłyby za początek przypisu „W brzmieniu…”."""
    n = len(raw_tok)
    maska = bytearray(n)
    naglowki = bytearray(n)
    poczatek_bloku = bytearray(n + 1)   # tu zaczyna się nagłówek strony albo przypis z bloku
    poczatek_bloku[n] = 1
    strony: list[int] = []              # pozycje nagłówków stron
    zakresy: list[tuple[int, int]] = []
    for k in range(n - 3):
        # nagłówek strony: „Dziennik Ustaw – 3 – Poz. 795” albo „Monitor Polski – 3 – Poz. 573”
        if (raw_tok[k], raw_tok[k + 1]) in (("dziennik", "ustaw"), ("monitor", "polski")):
            for q in range(k + 2, min(n - 1, k + 3 + _MAX_ROZSUNIECIE)):
                if raw_tok[q] == "poz" and raw_tok[q + 1] == pos:
                    for x in (k, k + 1, q, q + 1):
                        maska[x] = naglowki[x] = 1
                    poczatek_bloku[k] = 1
                    strony.append(k)
                    zakresy.append((k, q))
                    break
    strony.append(n)
    if znaczniki is not None:               # stopka strony tekstu ujednoliconego (data)
        for x in range(n):
            if znaczniki[x] == STOPKA:
                maska[x] = naglowki[x] = 1
                if x == 0 or znaczniki[x - 1] != STOPKA:
                    poczatek_bloku[x] = 1     # przypis tuż nad stopką kończy się na niej
    # Numer strony: strony idą kolejno, więc maskujemy tylko OCZEKIWANY numer — pdftotext
    # wstawia przed nim numery przypisów i inne słowa („Dziennik Ustaw 9) – 21 – Poz.”,
    # „Dziennik Ustaw 5) uchylony 6) uchylony – 87 – Poz.”). Dowolna liczba przed „Poz.”
    # mogłaby być treścią przepisu.
    przes = collections.Counter(int(raw_tok[k + 2]) - i for i, (k, q) in enumerate(zakresy)
                                if k + 2 < q and raw_tok[k + 2].isdigit())
    poprzednia = None
    for i, (k, q) in enumerate(zakresy):
        # oczekiwany: kolejny po poprzednim albo z przesunięcia całego dokumentu (gdy któryś
        # nagłówek nie został rozpoznany); bez zgadywania „pierwsza liczba za nagłówkiem”
        oczekiwane = {str(poprzednia + 1)} if poprzednia is not None else set()
        if przes:
            oczekiwane.add(str(i + przes.most_common(1)[0][0]))
        # numer tylko między „Dziennik Ustaw” a „Poz.”: liczba tuż przed nagłówkiem albo tuż za
        # nim może być treścią („Poz. 999⏎2 dni.” — Astra 15.12)
        miejsca = range(k + 2, q)
        x = next((x for x in miejsca if 0 <= x < n and not maska[x] and raw_tok[x] in oczekiwane),
                 None)
        # numer zapisany jak numer strony („– 41 –” w osobnym wierszu) tuż przed nagłówkiem
        # albo tuż za „Poz. N” — rozpoznany po zapisie warstwy, nie po samej pozycji
        if x is None and znaczniki is not None:
            x = next((x for x in (k - 1, q + 2) if 0 <= x < n and not maska[x]
                      and znaczniki[x] == STRONA), None)
        if x is not None:
            maska[x] = naglowki[x] = 1
            if x == k - 1:              # nagłówek zaczyna się numerem: tu kończy się blok przypisów
                poczatek_bloku[x] = 1
            poprzednia = int(raw_tok[x])

    def za_liczbami(q: int) -> int:
        while q < n and raw_tok[q].isdigit() and not naglowki[q]:
            q += 1
        return q

    po_slowie: dict[str, list[str]] = {}   # pierwsze słowo przypisu → treści zlepione w napis
    liczby_przypisu: dict[str, int] = {}   # treść → ile liczb ma przypis („str. 1”, „1) dyrektywę”)
    koncowe: dict[str, int] = {}           # treść → ile liczb kończy przypis („… poz. 176 i 340”)
    for tresc in przypisy.values():
        wszystkie = tokeny(tresc)
        slowa = [t for t in wszystkie if not t.isdigit()]
        if not slowa:
            continue
        cel = "".join(slowa)
        if cel not in po_slowie.setdefault(slowa[0], []):
            po_slowie[slowa[0]].append(cel)
        ile = len(wszystkie) - len(slowa)
        liczby_przypisu[cel] = min(liczby_przypisu.get(cel, ile), ile)
        ile = len(wszystkie) - 1 - max(i for i, t in enumerate(wszystkie) if not t.isdigit())
        koncowe[cel] = min(koncowe.get(cel, ile), ile)

    def oznacz(k: int, q: int, liczby: int = 0, poczatek: bool = True, na_koncu: int = 0) -> None:
        """Przypis od k do q oraz liczby tuż za nim: kończące jego treść („z 29.02.2024”,
        „str. 1”; _ciag_przypisu kończy na ostatnim słowie) albo numery jego wyliczenia,
        które pdftotext wypisał za treścią — najwyżej tyle, ile liczb ma przypis, a nie
        stoi w środku (k..q); nie dowolny ciąg cyfr za nim. Numer przypisu: jeden numer ETYK/WIERSZ tuż przed treścią
        („4)⏎Dodana…”, „103) Ze zmianą…”); gdy go tam nie ma (pdftotext wypisał numer gdzie
        indziej), początek przypisu dostaje POCZATEK_PRZYPISU, a kontrola daje za niego jeden
        zapas numeru. Reszta przypisu przeniesiona na następną stronę (poczatek=False) numeru
        nie ma; może się zaczynać numerem punktu wyliczenia („21) dyrektywy…”)."""
        # co najmniej liczby kończące sam tekst przypisu (warstwa bywa ma w środku więcej liczb)
        zostalo = max(na_koncu, liczby - sum(1 for x in range(k, q) if raw_tok[x].isdigit()))
        koniec = q
        while koniec < n and koniec - q < zostalo and raw_tok[koniec].isdigit() \
                and not naglowki[koniec]:
            koniec += 1
        maska[k:koniec] = b"\x01" * (koniec - k)
        numer = (znaczniki is not None and k > 0 and znaczniki[k - 1] in (ETYK, WIERSZ)
                 and not maska[k - 1])
        if numer:
            maska[k - 1] = 1
        elif poczatek:
            maska[k] = POCZATEK_PRZYPISU

    def reszta_na_stronie(naglowek: int, reszta: str) -> tuple[int, int] | None:
        """Reszta przeniesionego przypisu na stronie zaczynającej się nagłówkiem
        na pozycji naglowek: (początek, koniec) albo None."""
        koniec = strony[bisect.bisect_right(strony, naglowek)]
        for k in range(naglowek + 2, koniec):
            if maska[k] or raw_tok[k].isdigit() or not reszta.startswith(raw_tok[k]):
                continue
            q, zebrane = _ciag_przypisu(raw_tok, k, reszta, naglowki)
            if zebrane == len(reszta) and poczatek_bloku[za_liczbami(q)]:
                return k, q
        return None

    for k in range(n - 1, -1, -1):             # od końca: blok buduje się od nagłówka w górę
        if naglowki[k]:
            continue
        for cel in po_slowie.get(raw_tok[k], ()):
            q, zebrane = _ciag_przypisu(raw_tok, k, cel, naglowki)
            if zebrane == len(cel) and poczatek_bloku[za_liczbami(q)]:
                oznacz(k, q, liczby_przypisu.get(cel, 0), na_koncu=koncowe.get(cel, 0))
                poczatek_bloku[k] = 1
                break
            if 0 < zebrane < len(cel) and q < n and poczatek_bloku[q] and naglowki[q]:
                dalej = reszta_na_stronie(q, cel[zebrane:])
                if dalej:
                    oznacz(k, q)
                    oznacz(dalej[0], dalej[1], liczby_przypisu.get(cel, 0)
                           - sum(1 for x in range(k, q) if raw_tok[x].isdigit()), poczatek=False,
                           na_koncu=koncowe.get(cel, 0))
                    poczatek_bloku[k] = poczatek_bloku[dalej[0]] = 1
                    break
    return maska


def _drugi_poczatek(kontekst: list[str], raw_tok: list[str], start: int, za: int,
                    max_przerwa: int, wyjasnione: bytearray, znaczniki: bytearray | None) -> bool:
    """Czy początek kontekstu (nagłówek i do 10 pierwszych słów następnej jednostki) stoi
    w warstwie jeszcze raz, w zasięgu max_przerwa za pierwszym dopasowaniem. Dopasowanie
    ścisłe: słowa po kolei, pomijamy tylko nagłówki stron i przypisy; etykieta lub indeks
    z odczytu (OPC) może w warstwie stać albo nie. Krótki kontekst („Art. 2. Ustawa wchodzi
    w życie.”) też jest sprawdzany — od 3 słów, bo „art 2” samo trafiałoby w odesłania."""
    wzor = kontekst[:10]
    if sum(1 for t in wzor if not t.startswith(OPC)) < 3:
        return False
    koniec = min(len(raw_tok), za + max_przerwa)

    def pasuje(k: int) -> bool:
        i = k
        for n, t in enumerate(wzor):
            while i < len(raw_tok) and wyjasnione[i]:
                i += 1
            # pierwsze słowo (numer następnej jednostki, także opcjonalny „§ 3.”) jest wymagane:
            # bez niego wzorcem byłyby same słowa treści, powtarzające się w rozporządzeniach
            opc = t.startswith(OPC) and n > 0
            t = t.lstrip(OPC)
            if i < len(raw_tok) and raw_tok[i] == t:
                i += 1
            elif not opc:
                return False
        return True

    for k in range(start + 1, koniec):
        if wyjasnione[k] or raw_tok[k] != wzor[0].lstrip(OPC):
            continue
        if pasuje(k):
            return True
    return False


def wiernosc_pdftotext(jedn: Jednostka, raw_tok: list[str], wyjasnione: bytearray,
                       max_przerwa: int = _MAX_PRZERWA,
                       znaczniki: bytearray | None = None) -> WynikWiernosci:
    """wyjasnione — wynik wyjasnienia_warstwy() dla tej samej warstwy; znaczniki — drugi
    wynik _tokeny_warstwy() (bez nich odnośniki doklejone do tekstu nie są rozpoznawane
    i kontrola jest ostrzejsza)."""
    if znaczniki is not None and len(znaczniki) != len(raw_tok):
        raise TypeError("znaczniki: oczekiwano drugiego wyniku _tokeny_warstwy(…)")
    if len(wyjasnione) != len(raw_tok):
        raise TypeError("wyjasnione: oczekiwano wyniku wyjasnienia_warstwy(raw_tok, …)")
    # pełny tekst ze wszystkimi wydrukowanymi brzmieniami: wybór brzmienia nie
    # może wyglądać jak utrata słów
    md_tok = tokeny(jedn.pelny or jedn.tekst, opcjonalne=True)
    if len(md_tok) < 2:
        return WynikWiernosci(False, "pusty odczyt artykułu")
    # kandydaci na początek: wystąpienia „Art. N” w warstwie (także z numerem
    # zlepionym z indeksem: „15110”), od których pierwsze słowa artykułu
    # dopasowują się ciasno — odesłania „art. N” w zdaniach odpadają, bo po
    # nich nie następuje treść tego artykułu
    t0, t1 = md_tok[0].lstrip(OPC), md_tok[1].lstrip(OPC)
    t2 = md_tok[2].lstrip(OPC) if len(md_tok) > 2 else ""
    kandydaci = [k for k in range(len(raw_tok) - 1)
                 if raw_tok[k] == t0 and raw_tok[k + 1] in (t1, t1 + t2)]
    if not kandydaci:
        return WynikWiernosci(False, "nagłówka artykułu nie ma w warstwie tekstowej PDF")
    # głowa: ~10 pierwszych słów, wydłużona o słowo opcjonalne, które by ucięła
    # (indeks górny sklejony w warstwie z numerem: „art. 35¹⁹” → „3519”)
    n_glowy = min(10, len(md_tok))
    while n_glowy < len(md_tok) and md_tok[n_glowy].startswith(OPC):
        n_glowy += 1
    glowa = md_tok[:n_glowy]
    # Za jednostką dopasowujemy też to, co stoi za nią w odczycie (nagłówki, początek
    # następnej jednostki): słowa uciętej końcówki zostają wtedy w sprawdzanym zakresie
    # jako niewyjaśnione, zamiast leżeć za ostatnim dopasowanym słowem.
    kontekst = tokeny(jedn.kontekst_za, opcjonalne=True) if jedn.kontekst_za else []
    calosc = md_tok + kontekst
    najlepszy: WynikWiernosci | None = None
    for k in kandydaci:
        if _dopasuj(glowa, raw_tok, k, 3, wyjasnione, znaczniki) is None:
            continue
        pominiete: list[tuple[int, str, int]] = []
        slad: dict = {}
        wynik = _dopasuj(calosc, raw_tok, k, max_przerwa, wyjasnione, znaczniki, pominiete,
                         granica=len(md_tok), slad=slad)
        if wynik is None:
            powod = ("słowa odczytu nie układają się w kolejności warstwy tekstowej PDF"
                     if not kontekst or _dopasuj(md_tok, raw_tok, k, max_przerwa, wyjasnione,
                                                 znaczniki) is None
                     else "nie da się potwierdzić końca jednostki: za odczytem warstwa tekstowa "
                          "PDF nie przechodzi w to, co według odczytu stoi dalej")
            najlepszy = najlepszy or WynikWiernosci(False, powod)
            continue
        pierwsza, za, pozycje = wynik
        # Początek następnej jednostki dopasował się, ale ten sam początek stoi w warstwie
        # jeszcze raz niedaleko dalej: pierwsze trafienie może być cytatem wewnątrz artykułu
        # (przepis zmieniający), a ucięta reszta artykułu — za nim. Granicy nie da się wtedy
        # ustalić z samej kolejności słów, więc odmawiamy (Astra 15.12).
        if kontekst and _drugi_poczatek(kontekst, raw_tok, slad.get("kontekst", za), za,
                                        max_przerwa, wyjasnione, znaczniki):
            najlepszy = najlepszy or WynikWiernosci(
                False, "granica jednostki niejednoznaczna: początek następnej jednostki występuje "
                       "w warstwie tekstowej PDF dwa razy (np. cytat w przepisie zmieniającym)")
            continue
        # Zakres jednostki sięga do PIERWSZEGO słowa dopasowanego do kontekstu, nie do końca
        # dopasowania odczytu: słowa uciętej końcówki leżą właśnie w tej luce i nie mogą
        # korzystać z etykiet następnej jednostki (Astra 15.12: zgubione ostatnie „a”
        # tłumaczone przez „a)” art. 2).
        granica = slad.get("kontekst", za)
        # bez kontekstu (ostatnia jednostka): odnośnik doklejony do ostatniego słowa
        # („…ogłoszenia¹³⁾”) należy jeszcze do jednostki
        if "kontekst" not in slad and granica < len(raw_tok) and znaczniki is not None \
                and znaczniki[granica] == ODN:
            granica += 1
        if jedn.koniec_dokumentu:       # za jednostką nic już nie ma: reszta warstwy też się liczy
            za = len(raw_tok)
        uzyte = set(pozycje)
        # Pominięte słowo warstwy jest wyjaśnione tylko przez: nagłówek strony lub przypis
        # w tym miejscu (wyjasnione), etykietę punktu/litery, której przy dopasowaniu nie
        # dopasowano (pdftotext wypisuje je gdzie indziej niż treść), albo numer odnośnika
        # (znacznik ODN/ETYK z warstwy). Zapasy rozliczamy OSOBNO dla jednostki i dla
        # kontekstu: etykieta następnej jednostki nie może wyjaśnić słowa zgubionego w tej
        # (Astra, 6.12: „a” z „lit. a” art. 2 tłumaczyło zgubione „a” art. 1). Każda etykieta
        # i każdy odnośnik tłumaczy jedno wystąpienie; liczby nie są pomijane z góry.
        n_md = len(md_tok)
        # etykieta tłumaczy słowo warstwy tylko blisko miejsca, w którym ją pominięto (pdftotext
        # przestawia etykiety lokalnie): „1” z etykiety „§ 1.” na początku jednostki nie tłumaczy
        # zgubionego „1” z odesłania „w § 1.” dalej w tekście (mutacja KPC art. 1013¹, 15.12)
        etykiety: tuple[dict, dict] = ({}, {})
        for j, t, poz in pominiete:
            etykiety[int(j >= n_md)].setdefault(t, []).append(poz)
        odnosniki = [len(jedn.odnosniki), len(jedn.odnosniki_za)]
        # przypis wydrukowany w zakresie, którego numer nie stoi tuż przed treścią: jeden zapas
        def strona(p: int) -> int:     # 0 — jednostka (z luką przed kontekstem), 1 — kontekst
            return int(p >= granica)

        for p in range(pierwsza, za):
            if wyjasnione[p] == POCZATEK_PRZYPISU:
                odnosniki[strona(p)] += 1
        niewyjasnione = []
        for p in slad.get("doklejone", ()):
            if odnosniki[strona(p)] > 0:
                odnosniki[strona(p)] -= 1
            else:
                niewyjasnione.append(raw_tok[p])
        for p in range(pierwsza, za):
            if p in uzyte or wyjasnione[p]:
                continue
            strona_p = strona(p)
            # słowo zapisane w warstwie jak etykieta (początek wiersza: „2)”, „a)”, „§ 3.”) —
            # dowolna etykieta tej strony; inne słowo — tylko blisko miejsca pominięcia
            jak_etykieta = znaczniki is not None and znaczniki[p] in (ETYK, WIERSZ)
            bliskie = [x for x in etykiety[strona_p].get(raw_tok[p], ())
                       if jak_etykieta or abs(x - p) <= _ZASIEG_ETYKIETY]
            if bliskie:
                etykiety[strona_p][raw_tok[p]].remove(min(bliskie, key=lambda x: abs(x - p)))
                continue
            if (znaczniki is not None and znaczniki[p] in (ODN, ETYK) and raw_tok[p].isdigit()
                    and odnosniki[strona_p] > 0):
                odnosniki[strona_p] -= 1
                continue
            niewyjasnione.append(raw_tok[p])
        if len(niewyjasnione) <= _MAX_NIEWYJASNIONE:
            return WynikWiernosci(True)
        # drugie brzmienie tego samego artykułu stoi tuż za pierwszym: dopasowanie
        # od pierwszego „przeskakuje” jego treść — próbujemy od kolejnego kandydata
        if najlepszy is None or len(niewyjasnione) < len(najlepszy.niewyjasnione):
            najlepszy = WynikWiernosci(
                False, "warstwa tekstowa PDF zawiera w obrębie artykułu słowa, których nie ma "
                f"w odczycie: {niewyjasnione[:6]}", niewyjasnione)
    return najlepszy or WynikWiernosci(
        False, "słowa odczytu nie układają się w kolejności warstwy tekstowej PDF")


# --- pobranie, konwersja, cache -------------------------------------------

@dataclasses.dataclass
class OdczytPDF:
    ident: str                       # DU/2026/1245
    url_pdf: str
    sha256: str
    data_tj: str                     # announcementDate tekstu jednolitego
    adres: str                       # „Dz.U. 2026 poz. 1245”
    konwerter: str
    pdftotext: str | None
    jednostki: list[Jednostka]
    przypisy: dict[str, str]
    monotoniczne: bool
    raw_tok: list[str]
    wyjasnienia: bytearray           # które słowa warstwy to nagłówki stron i przypisy
    md: str = ""                     # drzewo eli2md — do wyboru brzmień na inny dzień (na_dzien)
    znaczniki: bytearray = dataclasses.field(default_factory=bytearray)  # ODN/ETYK słów warstwy
    dzien: _dt.date | None = None    # dzień, na który wybrano brzmienia w jednostkach

    def wiernosc(self, jedn: Jednostka) -> WynikWiernosci:
        """Kontrola jednostki na warstwie tekstowej tego odczytu."""
        return wiernosc_pdftotext(jedn, self.raw_tok, self.wyjasnienia, znaczniki=self.znaczniki)

    def znajdz(self, klucz: str) -> list[Jednostka]:
        return [j for j in self.jednostki if j.klucz == klucz]


_odczyty: dict[str, OdczytPDF] = {}


def _na_dzis(od: OdczytPDF) -> bool:
    return od.dzien is None or od.dzien == _dt.date.today()


_blokady: dict[str, asyncio.Lock] = {}
# Konwersja eli2md to minuta CPU i setki MB; przy dowolnych ustawach (adres Dz.U.,
# katalog) seria zapytań o różne akty uruchamiała je równolegle — jedna naraz.
_KONWERSJE = asyncio.Semaphore(1)


# --- trwały cache w Cloud Storage (opcjonalny) ------------------------------
#
# Katalog CACHE_DIR jest per instancja: po wygaszeniu instancji Cloud Run
# pierwsze zapytanie o kodeks znów konwertuje PDF (do ~2,5 min dla k.p.c.).
# Gdy ustawiono LEGAL_CITE_GCS_BUCKET, gotowe konwersje i warstwa tekstowa są
# trzymane także w zasobniku, pod tą samą nazwą co lokalnie — w nazwie jest
# suma PDF (i wersja konwertera dla Markdown), więc plik z zasobnika odpowiada
# dokładnie temu PDF i tej wersji konwertera. Kontrole wierności biegną na
# pobranym pliku tak samo jak na świeżej konwersji. Każdy błąd zasobnika jest
# tylko logowany: narzędzie wraca wtedy do konwersji, nigdy nie odmawia z jego
# powodu. Bez zmiennej (domyślnie, np. instalacja lokalna) zasobnik nie jest używany.

GCS_BUCKET = os.environ.get("LEGAL_CITE_GCS_BUCKET") or None
GCS_PREFIX = "pdf-tj/"
_gcs_bucket_obj = None


def _gcs():
    """Obiekt zasobnika albo None (brak zmiennej, brak biblioteki, błąd)."""
    global _gcs_bucket_obj
    if not GCS_BUCKET:
        return None
    if _gcs_bucket_obj is None:
        try:
            from google.cloud import storage
            _gcs_bucket_obj = storage.Client().bucket(GCS_BUCKET)
        except Exception as e:
            logger.warning("gcs niedostepny bucket=%s blad=%s", GCS_BUCKET, type(e).__name__)
            return None
    return _gcs_bucket_obj


def _gcs_pobierz(path: pathlib.Path) -> bool:
    b = _gcs()
    if b is None:
        return False
    try:
        blob = b.blob(GCS_PREFIX + path.name)
        if not blob.exists():
            return False
        blob.download_to_filename(str(path))
        logger.info("gcs pobrano %s", path.name)
        return True
    except Exception as e:
        logger.warning("gcs pobranie %s blad=%s", path.name, type(e).__name__)
        path.unlink(missing_ok=True)
        return False


def _gcs_zapisz(path: pathlib.Path) -> None:
    b = _gcs()
    if b is None:
        return
    try:
        b.blob(GCS_PREFIX + path.name).upload_from_filename(str(path))
        logger.info("gcs zapisano %s", path.name)
    except Exception as e:
        logger.warning("gcs zapis %s blad=%s", path.name, type(e).__name__)


def _czytaj_utf8(path: pathlib.Path) -> str:
    """Odczyt pliku UTF-8 odporny na CESU-8. W przypadku z issue #15 warstwa
    pdftotext w Windows (Poppler 26.09.0) miała znaki spoza BMP (kursywa
    matematyczna we wzorach, np. U+1D45B) zapisane jako pary surogatów kodowane
    osobno — zwykły odczyt UTF-8 rzucał UnicodeDecodeError i odmawiał całego
    aktu. Pary scalamy z powrotem w jeden znak."""
    dane = path.read_bytes()
    try:
        tekst = dane.decode("utf-8")
    except UnicodeDecodeError:
        tekst = dane.decode("utf-8", "surrogatepass")
        tekst = tekst.encode("utf-16", "surrogatepass").decode("utf-16")
    # jak read_text(): końce linii CRLF i CR → LF (parser przypisów, łamanie wyrazów)
    return tekst.replace("\r\n", "\n").replace("\r", "\n")


def _tymczasowy(cel: pathlib.Path) -> pathlib.Path:
    """Unikalny plik obok celu, w tym samym katalogu — os.replace jest wtedy
    atomowy, a równoległe wątki tego samego procesu nie piszą do jednego pliku."""
    fd, nazwa = tempfile.mkstemp(dir=cel.parent, prefix=cel.name + ".", suffix=".tmp")
    os.close(fd)  # Windows: pdftotext nie otworzy pliku z otwartym uchwytem
    return pathlib.Path(nazwa)


def _konwertuj(pdf_path: pathlib.Path, md_path: pathlib.Path) -> str:
    if md_path.exists() or _gcs_pobierz(md_path):
        return _czytaj_utf8(md_path)
    from eli2md.pdf import convert, to_markdown
    md = to_markdown(convert(str(pdf_path)))
    # zapis przez plik tymczasowy: przerwany proces nie zostawia uciętego cache
    tmp = _tymczasowy(md_path)
    try:
        tmp.write_text(md, encoding="utf-8")
        os.replace(tmp, md_path)
    finally:
        tmp.unlink(missing_ok=True)
    _gcs_zapisz(md_path)
    return md


def _warstwa(pdf_path: pathlib.Path, txt_path: pathlib.Path) -> str | None:
    if txt_path.exists() or _gcs_pobierz(txt_path):
        return _czytaj_utf8(txt_path)
    if not shutil.which("pdftotext"):
        return None
    tmp = _tymczasowy(txt_path)
    try:
        subprocess.run(["pdftotext", "-enc", "UTF-8", str(pdf_path), str(tmp)],
                       check=True, timeout=120, capture_output=True)
        os.replace(tmp, txt_path)
    finally:
        tmp.unlink(missing_ok=True)
    _gcs_zapisz(txt_path)
    return _czytaj_utf8(txt_path)


class NiePDF(httpx.HTTPError):
    """Odpowiedź bez błędu HTTP, która nie jest całym plikiem PDF (strona błędu, 206 z fragmentem). Należy do błędów HTTP,
    żeby każdy wywołujący obsłużył ją tak samo jak 404 czy przerwane połączenie."""


_PRZERWY_PDF = (1, 3)    # sekundy przed drugą i trzecią próbą


async def pobierz_pdf(c: httpx.AsyncClient, url: str) -> bytes:
    """Treść PDF z ELI. Po niepowodzeniu ponawia próbę dwa razy, także po 404: ELI zwraca je czasem chwilowo
    dla istniejącego pliku. Gdy zawiodą wszystkie próby, zgłasza ostatni błąd. Limit czasu pierwszej próby
    ustala klient, każdej następnej — 20 s."""
    for przerwa in (*_PRZERWY_PDF, None):
        try:
            r = await (c.get(url) if przerwa == _PRZERWY_PDF[0] else c.get(url, timeout=20))
            r.raise_for_status()
            if r.status_code != 200 or not r.content.startswith(b"%PDF"):
                raise NiePDF(f"{url}: odpowiedź API nie jest całym plikiem PDF")
            return r.content
        except httpx.HTTPError as e:
            if przerwa is None:
                raise
            logger.warning("pobranie pdf %s blad=%s — ponawiam za %d s", url.removeprefix(BASE), type(e).__name__, przerwa)
        await asyncio.sleep(przerwa)
    raise AssertionError("nieosiągalne")


async def odczyt(ident: str, meta_tj: dict | None = None, plik_u: str | None = None) -> OdczytPDF:
    """Pobiera PDF tekstu jednolitego ident (np. DU/2026/1245), konwertuje go
    (w wątku, bo trwa to do ponad minuty) i przygotowuje dane do kontroli.
    Wynik trzymany w pamięci procesu i na dysku. plik_u — zamiast tekstu
    z Dz.U. plik typu „U” z ELI (tekst ujednolicony Kancelarii Sejmu, np.
    Konstytucja: D19970483Lj.pdf); pamięć podręczna osobna."""
    klucz = ident + ("#U" if plik_u else "")
    if klucz in _odczyty and _na_dzis(_odczyty[klucz]):
        return _odczyty[klucz]
    lock = _blokady.setdefault(klucz, asyncio.Lock())
    async with lock:
        if klucz in _odczyty:
            od = _odczyty[klucz]
            if not _na_dzis(od):    # konwersja zostaje, brzmienia wybieramy na nowy dzień
                dzien = _dt.date.today()
                jednostki, monotoniczne = await asyncio.to_thread(jednostki_md, od.md, od.przypisy, dzien)
                od = _odczyty[klucz] = dataclasses.replace(
                    od, jednostki=jednostki, monotoniczne=monotoniczne, dzien=dzien)
            return od
        pub, year, pos = ident.split("/")
        url_pdf = (f"{BASE}/{pub}/{year}/{pos}/text/U/{plik_u}" if plik_u
                   else f"{BASE}/{pub}/{year}/{pos}/text.pdf")
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        pos = pos + ("U" if plik_u else "")  # nazwy plików w pamięci podręcznej
        pdf_path = CACHE_DIR / f"{pub}_{year}_{pos}.pdf"
        async with httpx.AsyncClient(follow_redirects=True, timeout=60, headers=_HEADERS) as c:
            if meta_tj is None:
                meta_tj = (await c.get(f"{BASE}/{ident}")).json()
            if not pdf_path.exists() or pdf_path.stat().st_size == 0:
                pdf_path.write_bytes(await pobierz_pdf(c, url_pdf))
        sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
        wersja = wersja_konwertera()
        stempel = hashlib.sha256((sha + wersja).encode()).hexdigest()[:16]
        md_path = CACHE_DIR / f"{pub}_{year}_{pos}_{stempel}.md"
        txt_path = CACHE_DIR / f"{pub}_{year}_{pos}_{sha[:16]}.txt"
        async with _KONWERSJE:
            md, raw = await asyncio.gather(
                asyncio.to_thread(_konwertuj, pdf_path, md_path),
                asyncio.to_thread(_warstwa, pdf_path, txt_path))
        przypisy = przypisy_md(md)
        dzien = _dt.date.today()
        jednostki, monotoniczne = jednostki_md(md, przypisy, dzien)
        raw_tok, znaczniki = _tokeny_warstwy(raw) if raw else ([], bytearray())
        wyjasnienia = wyjasnienia_warstwy(raw_tok, przypisy, pos.rstrip("U"), znaczniki)
        wynik = OdczytPDF(ident=ident, url_pdf=url_pdf, sha256=sha,
                          data_tj=meta_tj.get("announcementDate") or "",
                          adres=meta_tj.get("displayAddress") or ident,
                          konwerter=wersja, pdftotext=wersja_pdftotext() if raw else None,
                          jednostki=jednostki, przypisy=przypisy, monotoniczne=monotoniczne,
                          raw_tok=raw_tok, wyjasnienia=wyjasnienia, md=md, znaczniki=znaczniki,
                          dzien=dzien)
        logger.info("odczyt pdf %s: artykulow=%d monotonicznie=%s pdftotext=%s",
                    ident, len(jednostki), monotoniczne, bool(raw))
        _odczyty[klucz] = wynik
        return wynik


# --- kontrola względem starszego tekstu jednolitego w HTML ------------------

def porownaj_z_html(jedn: Jednostka, html_teksty: list[str]) -> str:
    """'identyczny' — te same słowa co w starszym t.j. HTML (także gdy warstwa
    PDF skleja wyrazy: „niewięcej”); 'rozny' — inna treść; 'brak' — artykułu
    nie ma w starszym tekście (dodany później)."""
    if not html_teksty:
        return "brak"
    moje = klucz_porownania(jedn.tekst)
    for h in html_teksty:
        if klucz_porownania(h) == moje:
            return "identyczny"
    return "rozny"


def roznice_pisowni(a: str, b: str) -> list[tuple[str, str]]:
    """Miejsca, w których ten sam ciąg liter ma inne odstępy: [(zapis w a, zapis w b)], bez powtórzeń.
    „nie później” / „niepóźniej”: porównanie treści tego nie widzi, bo pomija odstępy (#17).
    Zakłada równe klucz_porownania(a) i klucz_porownania(b); przy innych słowach zwraca []."""
    ta, tb = tokeny(a), tokeny(b)
    if "".join(ta) != "".join(tb):
        return []
    out, i, j = [], 0, 0
    while i < len(ta) and j < len(tb):
        ga, gb = [ta[i]], [tb[j]]
        i, j = i + 1, j + 1
        while (d := sum(map(len, ga)) - sum(map(len, gb))):
            if d < 0:
                ga.append(ta[i]); i += 1
            else:
                gb.append(tb[j]); j += 1
        # odstęp przy cyfrach to skład (indeksy górne, numery), nie pisownia wyrazów
        if ga != gb and "".join(ga).isalpha():
            out.append((" ".join(ga), " ".join(gb)))
    return list(dict.fromkeys(out))


def _litery(s: str) -> list[tuple[str, int]]:
    """Litery tekstu (NFKC, małe) z pozycją w oryginale."""
    return [(z, i) for i, ch in enumerate(s) for z in unicodedata.normalize("NFKC", ch).lower() if z.isalpha()]


def lacz_nie_jak_w_druku(html: str, druk: str, raw_tok: list[str]) -> tuple[str, list[tuple[str, str]]]:
    """Tekst z HTML, w którym „nie” jest złączone z następnym wyrazem tam, gdzie łączy je odczyt PDF („nie
    dłużej” → „niedłużej”, #17), i lista wykonanych zmian [(zapis w HTML, zapis po zmianie)] bez powtórzeń.
    Tylko ten rodzaj różnicy i tylko formy, które ma też pdftotext: w ustawach ze słownika chodziło o „nie”
    w 329 z 330 artykułów z różnicą, a inny odstęp bywa wadą jednego ze źródeł (HTML ustawy o PIT, art. 1:
    „solidar nościową”). Gdy ciągi liter nie są równe, tekst zostaje bez zmian."""
    a, b = _litery(html), _litery(druk)
    if [x for x, _ in a] != [x for x, _ in b]:
        return html, []
    slowa, zmiany = set(raw_tok), []
    for m in re.finditer(r"(?<![^\W_])(nie)\s+([^\W\d_]+)(?![^\W_])", html, re.I):
        if not m.group(2).isalpha():    # „½” i „²” pasują do wzorca, a w mapie liter ich nie ma
            continue
        k = bisect.bisect_left(a, m.start(2), key=lambda x: x[1])   # pierwsza litera wyrazu po „nie”
        od, do = b[k - 3][1], b[k + len(m.group(2)) - 1][1] + 1
        nowy = m.group(1) + m.group(2)
        # w druku to też musi być osobny wyraz: „niepóźniejniż” to zgubiony odstęp, nie pisownia
        if (druk[od:do].lower() == nowy.lower() and nowy.lower() in slowa
                and not druk[od - 1:od].isalnum() and not druk[do:do + 1].isalnum()):
            zmiany.append((m.span(), m.group(0), nowy))
    for (od, do), _, nowy in reversed(zmiany):
        html = html[:od] + nowy + html[do:]
    return html, list(dict.fromkeys((" ".join(stary.split()), nowy) for _, stary, nowy in zmiany))


def uwaga_pisowni(pary: list[tuple[str, str]], gdzie: str) -> str:
    opis = "; ".join(f"„{tam}” zamiast „{tu}”" for tu, tam in pary[:10])
    wiecej = f" i {len(pary) - 10} innych" if len(pary) > 10 else ""
    return f"\n\n⚠ Pisownia łączna i rozdzielna: {gdzie} artykuł ma zapis {opis}{wiecej}."


def uwaga_przeniesienia(pary: list[tuple[str, str]], najnowszy: str, starszy: str) -> str:
    opis = "; ".join(f"„{tam}” (HTML: „{tu}”)" for tu, tam in pary[:10])
    wiecej = f" i {len(pary) - 10} innych" if len(pary) > 10 else ""
    return (f"\n\n⚠ Pisownia „nie” jak w najnowszym t.j. ({najnowszy}), inna niż w HTML t.j. {starszy}: "
            f"{opis}{wiecej}.")


# wyrażenie liczbowe z tym, co zmienia jego wartość: znak, separator dziesiętny, ułamek, %/‰
_LICZBA_RE = re.compile(r"(?:(?<![\w.,])[-−][ \u00a0]?(?=\d))?\d+(?:[.,/]\d+)*(?:[ \u00a0]?[%‰])?")


def klucz_porownania(s: str) -> str:
    """Słowa sklejone bez odstępów (sklejki druku „niewięcej” = „nie więcej”), ale między
    dwiema liczbami zostaje separator: „1,5%” i „15%” to nie to samo brzmienie (Astra).
    Na końcu klucza — wyrażenia liczbowe ze znakiem, separatorem, ułamkiem i %/‰, które
    tokenizacja gubi: „-5” ≠ „5”, „1/5” ≠ „1,5”, „1,5%” ≠ „1,5‰”."""
    out: list[str] = []
    for t in tokeny(s):
        if out and _styk_cyfr(out[-1], t):
            out.append(" ")
        out.append(t)
    # indeksy górne i zapis „6[1]” jak w tokeny(): „art. 6¹” = „art. 6[1]” = „art. 6 1”
    bez_odn = re.sub(r"\s+", " ", _NOTKA_RE.sub(" ", _PRZYPIS_RE.sub(" ", s)))
    bez_odn = re.sub(r"\[(\d+[a-z]*)\]", r" \1", bez_odn)
    bez_odn = unicodedata.normalize("NFKC", _rozdziel_indeksy(bez_odn)).replace(OPC, " ")
    liczby = [re.sub(r"[ \u00a0]", "", m.group(0)).replace("−", "-") for m in _LICZBA_RE.finditer(bez_odn)]
    return "".join(out) + "#" + "|".join(liczby)
