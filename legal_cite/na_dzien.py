"""Brzmienie przepisu PL na wskazany dzień (verify_article z na_dzien).

Podstawą jest tekst jednolity ogłoszony najpóźniej w tym dniu ("przed") i
pierwszy ogłoszony po nim ("po"). Teksty jednolite zamrażają stan prawny na
dzień obwieszczenia, a wykaz aktów zmieniających w API ELI podaje daty wejścia
w życie nowelizacji. Brzmienie jest POTWIERDZONE tylko wtedy, gdy wynika z dat
i porównania tekstów:

1. między tekstem "przed" a wskazanym dniem nie weszła w życie żadna
   nowelizacja ustawy → brzmienie z "przed";
2. artykuł brzmi tak samo w "przed" i "po", a po jednej stronie dnia żadna
   nowelizacja z okresu nie mogła go dotknąć → to brzmienie (samo A = A nie
   wyklucza zmiany przed dniem cofniętej po nim: A → B → A);
3. wszystkie nowelizacje z okresu między "przed" a "po" weszły w życie najpóźniej
   we wskazanym dniu → brzmienie z "po".

W pozostałych przypadkach narzędzie podaje dostępne brzmienia i nowelizacje z
datami. Wzmianka o artykule w treści nowelizacji („art. 118 otrzymuje
brzmienie”) jest tylko wskazówką: zmiana może też dotknąć artykułu pośrednio
(„uchyla się rozdział 3”), więc brak wzmianki nigdy nie znaczy „bez zmian”.
Gdy wszystkie nowelizacje wymieniające artykuł leżą po jednej stronie dnia,
podajemy brzmienie z tej strony jako USTALONE Z TREŚCI NOWELIZACJI — słabiej
niż potwierdzone i tak opisane.
"""
from __future__ import annotations

import asyncio
import datetime as _dt
import html as _html
import logging
import re
import subprocess
import time

import httpx

from legal_cite import core

logger = logging.getLogger(__name__)

BASE = "https://api.sejm.gov.pl/eli/acts"
_TTL = 6 * 3600
_TTL_BRAKU = 300   # jak długo pamiętamy „brak fragmentu” w dodatku (przejściowo błędna treść nie zostaje do restartu)
_akty: dict[str, tuple[float, dict]] = {}       # ident → (czas, metadane)
_html_tj: dict[str, str] = {}                   # ident → surowy HTML tekstu
_segmenty: dict[tuple[str, str], str | None] = {}  # (nowelizacja, akt) → fragment zmieniający akt
_segmenty_tematu: dict[tuple[str, str, str], tuple[float, str | None]] = {}  # (nowelizacja, akt, przedmiot) → fragment (dodatek)


def _adres(ident: str) -> str:
    pub, year, pos = ident.split("/")
    return f"{'Dz.U.' if pub == 'DU' else 'M.P.'} {year} poz. {pos}"


def _data(s: str | None) -> _dt.date | None:
    try:
        return _dt.date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


async def _meta(c: httpx.AsyncClient, ident: str) -> dict:
    """Metadane aktu z pamięci albo z ELI; core.AwariaMetadanych, gdy odpowiedź nie opisuje TEGO aktu. Cudzy
    wykaz tekstów jednolitych dawał przepis innej ustawy pod nazwą pytanej."""
    hit = _akty.get(ident)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    meta = await core._pobierz_metadane(c, ident)
    _akty[ident] = (time.monotonic(), meta)
    return meta


async def _teksty(c: httpx.AsyncClient, info: dict) -> tuple[dict, list[dict]]:
    """Metadane ustawy i wszystkie jej teksty jednolite z tekstem (HTML albo PDF),
    od najstarszego. Pierwotny tekst ustawy stoi na początku jako stan z dnia
    wejścia w życie."""
    ident = f"{info['pub']}/{info['year']}/{info['pos']}"
    meta = await _meta(c, ident)
    out = []
    if meta.get("textHTML"):
        out.append({"id": ident, "data": _data(meta.get("entryIntoForce") or meta.get("promulgation")),
                    "html": True, "pdf": False, "meta": meta, "pierwotny": True})
    for ent in (meta.get("references") or {}).get("Inf. o tekście jednolitym", []):
        tj_id = ent.get("id") or ""
        if tj_id.count("/") != 2:
            continue
        m = await _meta(c, tj_id)
        data = _data(m.get("announcementDate"))
        # obwieszczenie bywa w rejestrze, zanim API ma jego pliki (k.k. 2026/1342)
        pdf = bool(m.get("textPDF") and m.get("texts"))
        if data and (m.get("textHTML") or pdf):
            out.append({"id": tj_id, "data": data, "html": bool(m.get("textHTML")), "pdf": pdf,
                        "meta": m, "pierwotny": False})
    out.sort(key=lambda w: w["data"] or _dt.date.min)
    return meta, out


async def _artykul(c: httpx.AsyncClient, info: dict, wpis: dict, art: str,
                   dzien: _dt.date) -> tuple[str, str | None]:
    """(stan, tekst) artykułu w danym tekście na dany dzień. stan: 'ok', 'brak'
    (artykułu nie ma), 'nie_obowiazuje' (wydrukowany z wyprzedzeniem),
    'niejednoznaczne', 'blad'."""
    klucz = core._kanon_art(art)
    token = core._NA_DZIEN.set(dzien)
    try:
        if wpis["html"]:
            ident = wpis["id"]
            if ident not in _html_tj:
                r = await c.get(f"{BASE}/{ident}/text.html")
                if r.status_code != 200:
                    return "blad", f"HTTP {r.status_code}"
                _html_tj[ident] = r.text
            key = f"{core._klucz_pl(info)}@{ident}@{dzien}"
            raw = _html_tj[ident]
            try:
                tekst = core.extract_pl_article_html(key, raw, art, None)
            except core.JeszczeNieObowiazuje as e:
                return "nie_obowiazuje", f"{e.data:%d.%m.%Y}"
            except core.Niejednoznaczne as e:
                return "niejednoznaczne", str(e)
            if tekst:
                return "ok", tekst
            jednostki = core._jednostki_html(key, raw)
            if any(n == klucz for n, *_ in jednostki):
                return "blad", "nie udało się wyciąć artykułu"
            # artykuł bez własnego znacznika (art. 15 u.ś.u.d.e. stoi w bloku art. 14)
            # albo starszy HTML bez znaczników: wycinek po nagłówku „Art. N.”, jak w core
            tekst = core.extract_pl_article(core._strip_html(raw), art, None)
            if tekst:
                return "ok", tekst
            return ("brak", None) if jednostki else ("blad", "tekst bez znaczników jednostek")
        from legal_cite import pdf_tj
        if not pdf_tj.konwerter_dostepny():
            return "blad", "brak konwertera PDF"
        od = await pdf_tj.odczyt(wpis["id"], wpis["meta"])
        jednostki, _ = pdf_tj.jednostki_md(od.md, od.przypisy, dzien)
        trafienia = [j for j in jednostki if j.klucz == klucz]
        if not trafienia:
            return "brak", None
        _zmiany_pdf[(wpis["id"], klucz)] = _daty_z_przypisow(od.przypisy, [n for j in trafienia for n in j.odnosniki])
        wybor, nieznane = core._wybierz_brzmienie([j.data for j in trafienia], dzien)
        jedn = trafienia[wybor]
        if core._jeszcze_nie(od.przypisy, jedn.wlasny_odnosnik, dzien):
            return "nie_obowiazuje", None
        if jedn.niejednoznaczne or nieznane:
            return "niejednoznaczne", "; ".join(jedn.uwagi)
        if not od.raw_tok or not od.wiernosc(jedn).ok:
            return "blad", "odczyt PDF nie przeszedł kontroli warstwy tekstowej"
        return "ok", jedn.czysty()
    except httpx.HTTPError as e:
        return "blad", type(e).__name__
    finally:
        core._NA_DZIEN.reset(token)


# przypis t.j. o zmianie przepisu („Dodany przez art. 1 pkt 4 ustawy…”, „W brzmieniu ustalonym przez…”); przypisy
# „Obecnie: …” i „Ustawa utraciła moc…” też mają daty, ale nie mówią o zmianie tekstu artykułu
_PRZYPIS_ZMIANY_RE = re.compile(r'\bprzez\s+(?:art\.|§|pkt|lit\.|ustaw|rozporządz)|^\s*(?:wszed|wesz|wejd|wchodz)\w*\s+w\s+życie', re.I)
_zmiany_pdf: dict[tuple[str, str], list[_dt.date | None]] = {}   # (t.j. w PDF, artykuł) → daty z przypisów


def _daty_z_przypisow(mapa: dict[str, str], numery: list[str]) -> list[_dt.date | None]:
    """Daty wejścia w życie z przypisów o zmianie przepisu; None = przypis o zmianie bez czytelnej daty."""
    return [core._data_wejscia(mapa, nr) for nr in dict.fromkeys(numery)
            if _PRZYPIS_ZMIANY_RE.search(mapa.get(nr) or "") and not re.match(r'\s*Obecnie\b', mapa[nr])
            and not core._DO_WEJSCIA_RE.search(mapa[nr])]


def _daty_zmian(wpis: dict, art: str) -> list[_dt.date | None]:
    """Kiedy wg przypisów tekstu jednolitego weszły w życie zmiany artykułu. Wykaz ELI ma jedną datę na nowelizację,
    a jej przepisy miewają różne terminy (k.k.w. i Dz.U. 2022 poz. 1855; ustawa o cudzoziemcach, art. 252)."""
    klucz = core._kanon_art(art)
    if not wpis["html"]:
        return _zmiany_pdf.get((wpis["id"], klucz), [])
    raw = _html_tj.get(wpis["id"], "")
    mapa = core._odnosniki(f"przypisy@{wpis['id']}", raw)
    jedn_re = core._UNIT_RE if 'class="unit unit_arti' in raw else core._UNIT_PARA_RE
    numery: list[str] = []
    for m in jedn_re.finditer(raw):
        if 'pass_' not in m.group(1) and re.sub(r'_(\d+)_([a-z]+)$', r'_\1\2', m.group(2).lower()) == klucz:
            numery += core._SUP_NR_RE.findall(raw[m.start():core._koniec_div(raw, m.start())])
    return _daty_z_przypisow(mapa, numery)


_RE_ZNACZNIK_HTML = re.compile(r'</?(?:p|div|span|a|sup|sub|br|table|tr|td|th|li|ul|ol|body|html|h[1-6]|em|strong|b|i)\b[^>]*>', re.I)


_NA_INDEKS = str.maketrans("1234567890abcdefghijklmnoprstuvwxyz+-−", "¹²³⁴⁵⁶⁷⁸⁹⁰ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ⁺⁻⁻")
_NA_DOLNY = str.maketrans("1234567890+-−", "₁₂₃₄₅₆₇₈₉₀₊₋₋")


def _indeks(m: re.Match, mapa: dict, znak: str) -> str:
    """Indeks z HTML jako znaki indeksu („<sup>2</sup>” → „²”, „<sub>2</sub>” → „₂”): m², 2¹⁰, 10⁻³,
    art. 385¹ᵃ — znaczenie zachowane w cytacie. Znak bez odpowiednika (wielka litera, „q”) → cały indeks
    dosłownie w zapisie „^(N)” albo „_(N)”, bez zmiany wielkości liter."""
    x = _html.unescape(m.group(1))
    g = x.translate(mapa)
    return g if not any(z.isascii() or z == "−" for z in g) else f"{znak}({x})"


def _tekst_plaski(tekst: str, html: bool | None = None) -> str:
    """Tekst nowelizacji do przeszukiwania. HTML: bez skryptów, odnośników redakcyjnych z dymkami (jak w
    core._strip_html), z zachowaniem INDEKSÓW: „131<sup>1</sup><sup>a</sup>” → „131¹ᵃ”, „m<sup>2</sup>” → „m²”
    (`_indeks`), bez znaczników i z odkodowanymi encjami. Tekst z PDF (warstwa tekstowa) NIE jest HTML-em: znaki „<”, „>” i „&” w przepisie
    („x < 5, a y > 10”) zostają dosłownie; zdejmujemy tylko nagłówki i stopki stron Dz.U. (przegląd bramki)."""
    # html=None: rozpoznanie po treści (tryb na dzień); dodatek podaje rodzaj źródła wprost (PDF → False)
    if html if html is not None else _RE_ZNACZNIK_HTML.search(tekst[:20000]):
        t = re.sub(r'<(script|style)\b[^>]*>.*?</\1>', ' ', tekst, flags=re.I | re.S)
        t = re.sub(r'<a\b[^>]*class="[^"]*gloss-link[^"]*"[^>]*>.*?</a>', ' ', t, flags=re.I | re.S)
        t = re.sub(r'</sup>\s*<sup>', '', t, flags=re.I)                       # kolejne indeksy: „1” „a” → „1a”
        t = re.sub(r'<sup>\s*([0-9A-Za-z+\-−]{1,6}|&minus;[0-9]{1,4})\s*</sup>',
                   lambda m: _indeks(m, _NA_INDEKS, "^"), t, flags=re.I)
        t = re.sub(r'<sub>\s*([0-9A-Za-z+\-−]{1,6})\s*</sub>', lambda m: _indeks(m, _NA_DOLNY, "_"), t, flags=re.I)
        t = _html.unescape(re.sub(r'<[^>]+>', ' ', t))
    else:
        t = tekst
    return re.sub(r'\s+', ' ', _STOPKA_DZU.sub(' ', t))


def _slowa(tekst: str) -> list[str]:
    """Wszystkie wyrazy tytułu w kolejności (małe litery, bez interpunkcji i myślników) — przedmiot ustawy
    porównujemy w całości: „o podatku od gier” ≠ „o podatku od psów” ani „… publicznych i niepublicznych”."""
    return re.findall(r'[a-ząćęłńóśźż0-9]+', (tekst or "").lower())


def _segment(tekst_html: str, data_ustawy: str, temat: str | None = None,
             html: bool | None = None) -> str | None:
    """Część nowelizacji zmieniająca naszą ustawę: od „W ustawie z dnia …” do
    następnego artykułu nowelizacji. Z `temat` (część tytułu po dacie, np. „o kredycie konsumenckim”) wybiera
    tylko fragment, w którym zaraz po dacie stoi DOKŁADNIE ten przedmiot (równość listy wyrazów: „Kodeks cywilny” ≠ „Przepisy wprowadzające Kodeks cywilny”) — dwie ustawy tej samej daty nie mogą się
    zamienić (przegląd bramki 2026-12-20); bez dopasowania → None."""
    tekst = _tekst_plaski(tekst_html, html)
    kandydaci = list(re.finditer(r'[Ww] ustawie z dnia ' + re.escape(data_ustawy), tekst))
    if temat and _slowa(temat):
        # początek zmiany to zdanie „W ustawie z dnia …” (wielka litera); „…w ustawie z dnia …” w treści
        # przepisu to odesłanie, nie kandydat (DU/2019/1655 miało ich kilkadziesiąt obok „Art. 1. W ustawie…”)
        kandydaci = [k for k in kandydaci if k.group(0)[0] == "W"]
        potrzebne = _slowa(temat)
        kandydaci = [k for k in kandydaci
                     if potrzebne == _slowa(re.split(r'\(|wprowadza\s+się|zmiany\s*:', tekst[k.end():k.end() + 300])[0])]
        if len(kandydaci) > 1:
            return None   # ta sama ustawa wymieniona kilka razy albo wieloznaczność — nie zgadujemy
    return _segment_od(tekst, kandydaci[0]) if kandydaci else None


def _segment_od(tekst: str, m: re.Match) -> str:
    """Fragment od „W ustawie z dnia …” (dopasowanie m) do następnego artykułu nowelizacji."""
    reszta = tekst[m.end():]
    # granica to kolejny artykuł nowelizacji, nie „Art. 5a. Przepis…” w cudzysłowie
    # (treść dodawanego artykułu) — inaczej dalsze zmiany wypadłyby z segmentu
    koniec = len(reszta)
    for k in re.finditer(r'Art\.\s*\d+[a-z]*\s*\.\s+(?:W\s+ustawie|Do\s|Przepis|Ustawa\s+wchodzi|Traci\s+moc)',
                         reszta):
        if reszta.count("„", 0, k.start()) <= reszta.count("”", 0, k.start()):
            koniec = k.start()
            break
    return tekst[m.start():m.end() + koniec]


def _segmenty_ustawy(tekst_html: str, data_ustawy: str, temat: str) -> tuple[str, str] | None:
    """(zmiany bezpośrednie, zmiany w cytatach) ustawy z tą datą i tym przedmiotem; None, gdy nowelizacja jej
    nie zmienia. Cytat to nowe brzmienie przepisu INNEJ nowelizacji („art. 2 otrzymuje brzmienie: „Art. 2.
    W ustawie z dnia …”, np. DU/2020/288): ma własny termin wejścia w życie, więc świadczy tylko o możliwej
    zmianie. Przedmiot porównujemy bez odstępów („opodatku dochodowym” w HTML DU/2023/1617)."""
    tekst, wzor = _tekst_plaski(tekst_html), "".join(_slowa(temat))
    wprost, cytaty = [], []
    for m in re.finditer(r'W ustawie z dnia ' + re.escape(data_ustawy), tekst):
        przedmiot = re.split(r'\(|wprowadza\s+się|zmiany\s*:', tekst[m.end():m.end() + 300])[0]
        if "".join(_slowa(przedmiot)) == wzor:
            # cudzysłów tuż przed artykułem; liczenie par w całym tekście zawodzi, bo w źródłach się nie bilansują
            w_cytacie = re.search(r'„\s*(?:Art\.\s*\d+[a-z]*\s*\.\s*)?(?:\d+\.\s*)?$', tekst[max(0, m.start() - 40):m.start()])
            (cytaty if w_cytacie else wprost).append(_segment_od(tekst, m))
    return ("\n".join(wprost), "\n".join(cytaty)) if wprost or cytaty else None


def _numer(art: str) -> str | None:
    """Wzorzec numeru artykułu w tekście nowelizacji: „118”, „36a”, „59aa”, a dla 117¹ / 117[1] także „117 1”
    (PDF), „117¹” (`_tekst_plaski` z „117<sup>1</sup>”), „117[1]”, „117(1)” i „117^1”. Sufiks literowy należy
    do numeru („36a”), indeks stoi po nim („36a¹”). Numer bazowy nie pasuje do numeru z indeksem
    („art. 385” ≠ „art. 385¹”), a numer z indeksem nie pasuje do dłuższego numeru („art. 51” ≠ art. 5¹)."""
    art = re.sub(rf'[{_SUP}]+', lambda m: "[" + m.group().translate(_SUP_NA_ZWYKLE) + "]", art.strip())
    m = re.match(r'(\d+[a-z]*)(.*)$', art, re.S)
    if not m:
        return None
    baza = re.escape(m.group(1))
    rest = re.sub(r'[\[\]()^\s]', '', m.group(2))
    if not rest:
        return (rf'(?<!\d){baza}(?![\d\w{_SUP}])(?!\s\d)(?!\s*\[)(?!\s*\^)(?!\s*\(\d)')
    sup = rest.lower().translate(_NA_INDEKS)
    r = re.escape(rest)
    # w zapisie z PDF znaki indeksu bywają rozdzielone odstępem („art. 131 1 a” = 131[1a])
    r_pdf = r'\s*'.join(re.escape(z) for z in rest)
    # cyfry indeksu bez odstępu („art. 51”) to inny numer, nie 5¹ — w zapisie z PDF wymagamy odstępu
    return (rf'(?<!\d){baza}(?:\s+{r_pdf}|\s*{re.escape(sup)}|\s*\[{r}\]|\s*\({r}\)|\s*\^{r})'
            rf'(?![\d\w\[{_SUP}])')


def _wymienia(segment: str, art: str) -> bool:
    """Czy nowelizacja wymienia artykuł: „art. 118”, zakres „art. 12–15” albo wyliczenie
    „w art. 1 i 2”, „art. 5, 7–9 oraz 12a”, „art. 1 i 6¹”, „art. 1 i 6 1.” (ten sam parser
    numerów co wybór przepisów zmieniających, `_art_w_glowie`). Bez wyliczeń „art. 1 i 2”
    dawało dla art. 2 „nie wymienia”, a to wykluczało A → B → A."""
    numer = _numer(art)
    if not numer:
        return False
    if re.search(rf'(?<![\w.])art\.\s*{numer}', segment, re.I):
        return True
    try:
        return _art_w_glowie(segment, art)
    except NiepewnyOdczyt:
        return True     # niepełny zapis indeksu: „mogła zmienić”, nie „nie wymienia”


def _uchyla(segment: str, art: str, rozdzial: str | None) -> bool:
    """Czy nowelizacja wprost uchyla artykuł: „uchyla się art. 14”, „art. 14
    uchyla się”, „uchyla się art. 12–15”, „uchyla się rozdział 3”."""
    numer = _numer(art)
    # „w art. 78 uchyla się § 2” uchyla tylko jednostkę artykułu, nie cały artykuł
    # (k.c. art. 78 na 31.12.2016 wychodził jako „nie obowiązuje”, test k.c. 2026-11-10)
    jednostka = r'(?!\s*(?:§|ust\.|pkt|lit\.|zdani|część|wyraz))'
    if numer and re.search(rf'uchyla\s+się\s+art\.\s*{numer}{jednostka}'
                           rf'|(?<![\w.])(?<!\bw\s)art\.\s*{numer}\s+uchyla\s+się{jednostka}', segment):
        return True
    if re.fullmatch(r'\d+', art) and any(
            int(a) <= int(art) <= int(b)
            for a, b in re.findall(r'uchyla\s+się\s+art\.\s*(\d+)\s*[–-]\s*(\d+)', segment)):
        return True
    return bool(rozdzial and re.search(rf'uchyla\s+się\s+rozdział\s+{re.escape(rozdzial)}(?![\d\w])', segment))


def _nowe_brzmienie(segment: str, art: str) -> str | None:
    """Całe nowe brzmienie artykułu nadane nowelizacją („art. 118 otrzymuje
    brzmienie: „Art. 118. …”", „dodaje się art. 117¹ w brzmieniu: „…”") —
    tekst w cudzysłowie, z zagnieżdżonymi cudzysłowami w środku."""
    numer = _numer(art)
    if not numer:
        return None
    m = re.search(rf'(?<![\w.])art\.\s*{numer}\s+otrzymuje\s+brzmienie\s*:?\s*„', segment) or \
        re.search(rf'dodaje\s+się\s+art\.\s*{numer}\s+w\s+brzmieniu\s*:?\s*„', segment)
    if not m:
        return None
    glebokosc, i = 1, m.end()
    while i < len(segment) and glebokosc:
        glebokosc += {"„": 1, "”": -1}.get(segment[i], 0)
        i += 1
    return segment[m.end():i - 1] if glebokosc == 0 else None


def _calosciowa(segment: str) -> bool:
    """Zmiana bez wskazania artykułów: „w całej ustawie wyrazy … zastępuje się”,
    „użyte w ustawie”, nowe brzmienie całej ustawy albo działu/tytułu. Wtedy
    brak numeru artykułu w nowelizacji niczego nie dowodzi."""
    return bool(re.search(r'(?i)w\s+całej\s+ustawie|użyt\w*\s+w\s+(?:całej\s+)?ustawie'
                          r'|ustawa\s+otrzymuje\s+brzmienie|(?:dział|tytuł|księg\w*)\s+[IVXLC\d]+\w*\s+otrzymuje',
                          segment))


# Uchylenie albo zastąpienie całej jednostki wyższego rzędu („uchyla się dział II¹”, „rozdział 3 otrzymuje
# brzmienie”). Usuwa albo zastępuje wszystkie artykuły tej jednostki, choć żaden nie pada w nowelizacji.
_NR_JEDN = (r'(?:(?:pierwsz|drug|trzec|czwart|piąt|szóst|siódm|ósm|dziewiąt|dziesiąt|dwudziest|\w+nast)\w{1,3}(?:\s+[a-h](?![\w)]))?'
            r'|[\dIVXLC]+[a-z]*[¹²³⁴⁵⁶⁷⁸⁹⁰ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ]*(?:\[\w+\])?(?:\s+\d{1,2}[a-z]?(?=\s*[;.,]|\s+(?:uchyla|otrzymuje)))?)(?![\w])')
_CALA_JEDNOSTKA = re.compile(
    rf'(?i)uchyla\s+się\s+(?P<t1>dział|tytuł|księg|rozdział|oddział)(?P<m1>y|i)?[ęa]?\s+(?P<n1>{_NR_JEDN})'
    rf'|(?<!tytuł\s)\b(?P<t2>dział|tytuł|księg|rozdział|oddział)(?P<m2>y|i)?a?\s+(?P<n2>{_NR_JEDN})[^;„”.]{{0,40}}?\s+'
    rf'(?:uchyla\s+się|otrzymuj[eą]\s+brzmienie)')
_TYP_JEDN = {"dzia": "bran", "tytu": "titl", "księ": "book", "rozd": "chpt", "oddz": "schp"}


def _nr_jedn(x: str) -> str:
    """Numer jednostki do porównania: „II¹”, „II 1” i „II_1” → „II1”; „jedenasty”, „JEDENASTEGO” → „JEDENAST”."""
    x = re.sub(r'[\s_\[\]]', ' ', x.translate(_SUP_NA_ZWYKLE)).upper().split()
    if x and len(x[0]) > 3 and not re.fullmatch(r'[\dIVXLC]+[A-Z]?\d*', x[0]):
        x[0] = re.sub(r'(?:IEGO|IEJ|EGO|EJ|YM|IM|IĄ|IA|IE|Y|I|A|Ą|E)$', '', x[0])
    return "".join(x)


def _cala_jednostka(segment: str, struktura: dict | None) -> bool:
    """Czy nowelizacja uchyla albo zastępuje jednostkę wyższego rzędu, w której może stać artykuł.
    `struktura` z `_struktura` (podstawa w HTML): jednostka musi mieć numer jednostki artykułu, a przy
    „w tytule XI uchyla się dział II¹” także tytuł. Bez struktury (podstawa z PDF) każda taka zmiana może
    dotyczyć artykułu; księgi — zawsze. Przy wyliczeniu („uchyla się działy II i III”) numerów nie
    porównujemy: wystarczy, że artykuł stoi w jednostce tego typu. Tak samo, gdy jeden numer jest słowny,
    a drugi nie."""
    for m in _CALA_JEDNOSTKA.finditer(segment):
        typ = _TYP_JEDN[(m.group("t1") or m.group("t2"))[:4].lower()]
        if struktura is None or typ == "book":
            return True
        if struktura.get(typ) is None:
            continue
        numer, wlasny = _nr_jedn(m.group("n1") or m.group("n2")), _nr_jedn(struktura[typ])
        slowny = [not re.match(r'[\dIVXLC]+[A-Z]?\d*$', x) for x in (numer, wlasny)]
        if not (m.group("m1") or m.group("m2")) and numer != wlasny and slowny[0] == slowny[1]:
            continue
        kontekst = segment[max(0, m.start() - 150):m.start()].rsplit(";", 1)[-1]
        tytul = re.search(rf'(?i)w\s+tytule\s+({_NR_JEDN})', kontekst)
        if typ != "titl" and tytul and struktura.get("titl") and _nr_jedn(tytul.group(1)) != _nr_jedn(struktura["titl"]):
            continue
        return True
    return False


# stopka/nagłówek strony Dz.U. w warstwie PDF — w obu układach: „Dziennik Ustaw – 12 – Poz. 815”, „– 45 – Dziennik Ustaw Poz. 252”
_STOPKA_DZU = re.compile(r'Dziennik\s+Ustaw\s*[–-]\s*\d+\s*[–-]\s*Poz\.\s*\d+|[–-]\s*\d+\s*[–-]\s*Dziennik\s+Ustaw\s+Poz\.\s*\d+')
_MAKS_PRZEPIS = 4000  # znaków jednego przepisu zmieniającego w odpowiedzi; dłuższy → ucięty z adnotacją


# indeks górny po numerze („Rozdział 4¹”) to znak słowa: bez niego „\b” po „4” nie pasuje
_GRANICA_ZMIAN = re.compile(r'\s(?:Rozdział|DZIAŁ|Dział)\s+[\dIVXLC]+[¹²³⁴⁵⁶⁷⁸⁹⁰ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ]*\b|\sArt\.\s*\d+[a-z]*\s*\.\s')


class NiepewnyOdczyt(Exception):
    """Części zmieniającej ustawę nie da się podzielić pewnie (np. niedomknięty cytat) — wycinka nie publikujemy."""


def _operacje(segment: str) -> list[str]:
    """Zmiany w ustawie z części nowelizacji, podzielone wg techniki prawodawczej, ZAWSZE poza cudzysłowem:
    punkt wykazu kończy się średnikiem, cała zmiana (albo wykaz) — „”.”, a granicą jest też następny rozdział
    albo artykuł nowelizacji („Rozdział 10”, „Art. 125.”). Numeracja punktów nie jest podstawą podziału:
    w warstwie tekstowej PDF etykieta „3)” bywa przestawiona („…, c) 3) w ust. 7 …”, ustawa o KSC, Dz.U. 2026 poz. 815).
    Fragment bez wzmianki o artykule (kolejna litera punktu) dołączany jest do poprzedniego."""
    naglowek_do = segment.find("„")
    m = re.search(r'zmiany\s*:', segment[:naglowek_do] if naglowek_do >= 0 else segment)  # tylko przed pierwszym cytatem
    tekst = segment[m.end():] if m else re.sub(r'^[Ww] ustawie z dnia .*?\)\s*', '', segment, count=1)
    # wprowadzenie dotyczące artykułu („… (Dz. U. poz. 1) w art. 5 wprowadza się następujące zmiany:”):
    # podpunkty dotyczą jednostek tego artykułu, więc każdy dostaje DOSŁOWNE wprowadzenie i znak pominięcia
    # „[…]” — bez składania zdania z fragmentów; odesłanie do innego artykułu w podpunkcie kontekstu nie znosi
    wstep = ""
    if m:
        poczatek_wstepu = re.match(r'[Ww] ustawie z dnia .*?\)\s*', segment)
        wstep = segment[poczatek_wstepu.end() if poczatek_wstepu else 0:m.end()].strip()
        if not re.search(r'(?<![\w.])art\.', wstep, re.I):
            wstep = ""
    granica = _GRANICA_ZMIAN.search(tekst)
    glebokosc, czesci, poczatek, i = 0, [], 0, 0
    while i < len(tekst):
        ch = tekst[i]
        # HTML ELI zapisuje czasem ZAMKNIĘCIE znakiem otwierającym („… dalej „adresami …” „; 2) w art. 26”,
        # k.s.h. Dz.U. 2020 poz. 2320): „ po zamknięciu ” i przed interpunkcją to zamknięcie. Zagnieżdżony cytat
        # z interpunkcją w środku („Art. 5. Stosuje się znak „;”. …”) zostaje otwarciem
        zamkniecie = ch == "”" or (ch == "„" and glebokosc > 0 and tekst[:i].rstrip().endswith("”")
                                   and re.match(r'\s*[;,.:)]', tekst[i + 1:i + 8]))
        if ch == "„" and not zamkniecie:
            glebokosc += 1
        elif zamkniecie:
            if glebokosc == 0:
                raise NiepewnyOdczyt("nadmiarowe zamknięcie cytatu")
            glebokosc -= 1
            kropka = re.match(r'\s*\.', tekst[i + 1:i + 4])
            if glebokosc == 0 and kropka:  # koniec wykazu: „”.”, w HTML także „” .”
                czesci.append(tekst[poczatek:i + 1 + kropka.end()]); poczatek = len(tekst); break
        elif glebokosc == 0 and ch == ";":
            czesci.append(tekst[poczatek:i + 1]); poczatek = i + 1
        elif glebokosc == 0 and granica and i == granica.start():
            break
        if glebokosc == 0 and granica and granica.start() < i:
            granica = _GRANICA_ZMIAN.search(tekst, i)  # granica wewnątrz cudzysłowu się nie liczy
        i += 1
    if glebokosc > 0:
        # cytat niedomknięty do końca tekstu: granice operacji (także następna ustawa) są nierozstrzygnięte
        raise NiepewnyOdczyt("niedomknięty cytat")
    if poczatek < len(tekst):
        czesci.append(tekst[poczatek:i])
    if '"' in tekst[:i]:
        raise NiepewnyOdczyt("cudzysłowy proste — granice cytatów nierozstrzygnięte")
    wynik: list[str] = []
    for c in (x.strip() for x in czesci):
        if not c:
            continue
        glowa = c.split("„", 1)[0]
        nowa = (re.search(r'(?<![\w.])art\.', glowa, re.I) or _JEDNOSTKA_WYZSZA.search(glowa)
                or re.match(r'\d+[a-z]?\)\s', c))
        if wynik and not nowa:
            wynik[-1] = f"{wynik[-1]} {c}"
        else:
            wynik.append(c)
    if wstep:
        wynik = [f"{wstep} […] {op}" for op in wynik]
    for op in wynik:
        glowa = op.split("„", 1)[0]
        # przyimek lub spójnik po indeksie („art. 385 1 w § 1”, „576 1 i 576 2”) to nie litera indeksu
        if re.search(r'(?<![\w.])art\.\s*\d+[a-z]*\s+\d+\s+(?!(?:w|i|z|o|oraz|lub)\b)[a-z]\b(?!\.\s*\d)',
                     glowa, re.I):
            raise NiepewnyOdczyt("niejednoznaczny zapis indeksu artykułu (np. „131 1 a”)")
        if re.search(r'brzmieni\w*\s*:', glowa) and "„" not in op:
            raise NiepewnyOdczyt("„otrzymuje brzmienie:” bez cytowanego brzmienia")
    return wynik


_SUP = "¹²³⁴⁵⁶⁷⁸⁹⁰ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ"
_SUP_NA_ZWYKLE = str.maketrans("¹²³⁴⁵⁶⁷⁸⁹⁰ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ", "1234567890abcdefghijklmnoprstuvwxyz")
_SEP_ART = r'(?:,|\bi\b|\boraz\b|\blub\b|[–-])'
# numer artykułu w tekście nowelizacji: „5”, „12a”, „6¹”, „6[1]”, „385 5” (indeks górny po zdjęciu znaczników HTML)
_NR_ART = (rf'\d+[a-z]*(?:\s?[{_SUP}]+|\s*\[\d+[a-z]*\]|\s*\(\d+[a-z]*\)|\s*\^\d+[a-z]*'
           rf'|\s\d+[a-z]?(?=\s|[,.;:)–-]|$))?')
# po numerze artykułu początek indeksu, którego wzorzec nie przyjął („131[1a;”, „131^”) — zapis uszkodzony
_RESZTA_INDEKSU = re.compile(r'\s*[\[^]|\(\d')   # litera po „[5]” to brak spacji w HTML ELI, nie indeks
_WYLICZENIE = re.compile(rf'(?<![\w.])art\.\s*(?:art\.\s*)?({_NR_ART}(?:\s*{_SEP_ART}\s*{_NR_ART})*)', re.I)
_NAGLOWEK_ART = re.compile(rf'(?<![\w.])Art\.\s*({_NR_ART})\s*\.')
_KLUCZ_ART = re.compile(rf'(\d+)([a-z]*)(?:\s?([{_SUP}]+)|\s*[\[(](\d+[a-z]*)[\])]|\s*\^(\d+[a-z]*)|\s(\d+[a-z]?))?')


def _klucz_art(x: str) -> tuple | None:
    """Numer artykułu → klucz porównywalny (podstawa, litery, indeks): „6¹” = „6[1]” = „6 1” = (6, '', (1, 1, '')).
    None, gdy to nie numer artykułu."""
    m = _KLUCZ_ART.fullmatch((x or "").strip().lower())
    if not m:
        return None
    ind = (m.group(3) or "").translate(_SUP_NA_ZWYKLE) or m.group(4) or m.group(5) or m.group(6) or ""
    cyfry = re.match(r'\d*', ind).group()
    return (int(m.group(1)), m.group(2), (1, int(cyfry or 0), ind[len(cyfry):]) if ind else (0, 0, ""))


def _art_w_glowie(glowa: str, art: str) -> bool:
    """Czy głowa przepisu zmieniającego wymienia artykuł — także w wyliczeniu („w art. 5, 6 i 7”)
    i zakresie („art. 12–15”, „art. 576 1 –576 5”). Zakres obejmuje artykuł, gdy leży między jego końcami."""
    cel = _klucz_art(art)
    if cel is None:
        return False
    for m in _WYLICZENIE.finditer(glowa):
        if _RESZTA_INDEKSU.match(glowa, m.end()):
            raise NiepewnyOdczyt("niepełny zapis indeksu artykułu (np. „131[1a”)")
        czesci = re.split(rf'\s*({_SEP_ART})\s*', m.group(1), flags=re.I)
        pozycje, separatory = czesci[0::2], czesci[1::2]
        for i, poz in enumerate(pozycje):
            k = _klucz_art(poz)
            if k is None:
                continue
            if k == cel:
                return True
            if i > 0 and separatory[i - 1] in "–-":
                lo = _klucz_art(pozycje[i - 1])
                if lo is not None and lo <= cel <= k:
                    return True
    return False


_JEDNOSTKA_WYZSZA = re.compile(r'(?i)\b(?:rozdzia\w*|dzia\w*|oddzia\w*|tytu\w*|ksi[ęe]g\w*)\s+[\dIVXLC]+[a-z]*[¹²³⁴⁵⁶⁷⁸⁹⁰ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ]*\b')


def _zmienia_cale_jednostki(segment: str) -> bool:
    """Nowelizacja zastępuje albo uchyla CAŁY rozdział/dział (głowa bez artykułów) — taka zmiana może dotyczyć
    artykułu, którego treść nie pada w nowelizacji (np. uchylenie rozdziału)."""
    return any(_JEDNOSTKA_WYZSZA.search(op.split("„", 1)[0])
               and re.search(r'otrzymuj|dodaje\s+się|uchyla\s+się', op.split("„", 1)[0])
               for op in _operacje(segment))


def _calosciowo(segment: str) -> bool:
    """Zmiana całościowa (wyrazy w całej ustawie, nowe brzmienie rozdziału/działu) — liczona WYŁĄCZNIE na
    operacjach tej ustawy (`_operacje`), nie na surowym segmencie: przy nierównych cudzysłowach z HTML ELI
    segment bywa rozciągnięty na następne ustawy nowelizacji i cudze „w całej ustawie” dawało fałszywy alarm."""
    try:
        return _calosciowa(" ".join(_operacje(segment))) or _zmienia_cale_jednostki(segment)
    except NiepewnyOdczyt:
        return False


def _w_zmienionej_jednostce(glowa: str, pkt: str, art: str) -> bool:
    """Zmiana CAŁEJ jednostki wyższego rzędu z nową treścią („rozdział IIc otrzymuje brzmienie: „Rozdział IIc …
    Art. 67¹⁸. …””): artykuł jest objęty tylko wtedy, gdy NAGŁÓWEK jednostki w nowej treści („Art. 67¹⁸.”)
    ma dokładnie jego numer. Odesłanie w treści („zgodnie z art. 900”) ani zakres liczony po numerze bazowym
    nie rozstrzygają (przegląd bramki 2026-12-20). Artykuły usunięte przez zastąpienie rozdziału (są w starej
    strukturze, nie ma ich w nowej) zgłasza `_zmienia_cale_jednostki` jako zmianę, która „mogła dotyczyć”."""
    if not (_JEDNOSTKA_WYZSZA.search(glowa) and re.search(r'otrzymuj|dodaje\s+się', glowa)):
        return False
    cel = _klucz_art(art)
    return cel is not None and any(_klucz_art(n) == cel for n in _NAGLOWEK_ART.findall(pkt[len(glowa):]))


def przepisy_zmieniajace(segment: str, art: str) -> list[str]:
    """Dosłowne przepisy nowelizacji wymieniające artykuł — z części zmieniającej naszą ustawę (`_segment`).
    Punkt wykazu trafia do wyniku, gdy jego CZĘŚĆ PRZED cudzysłowem wymienia artykuł (także w wyliczeniu lub
    zakresie: „w art. 26: a) …”, „w art. 5, 6 i 7 …”, „uchyla się art. 12–15”) albo gdy zmienia cały rozdział,
    a nagłówek jednostki w nowej treści ma numer artykułu; wzmianka w treści nowego przepisu nie wystarcza.
    Etap 1 (2026-12-20): tekst dla czytającego, bez ustalania brzmienia po zmianach."""
    wynik = []
    for pkt in _operacje(segment):
        glowa = pkt.split("„", 1)[0]
        if _art_w_glowie(glowa, art) or _w_zmienionej_jednostce(glowa, pkt, art):   # jeden parser numerów
            pkt = re.sub(r'\s+', ' ', _STOPKA_DZU.sub(' ', pkt)).strip().rstrip(";").rstrip()
            if len(pkt) > _MAKS_PRZEPIS:
                pkt = pkt[:_MAKS_PRZEPIS].rstrip() + " … [UCIĘTO — pełny tekst w nowelizacji]"
            wynik.append(pkt)
    return wynik


async def _tekst_nowelizacji(c: httpx.AsyncClient, ident: str) -> str | None:
    """Treść nowelizacji: HTML, a gdy API daje tylko PDF (Dz.U. od 2025 r.) —
    warstwa tekstowa PDF przez pdftotext, z indeksami górnymi z układu strony (`_warstwa_z_indeksami`)."""
    m = await _meta(c, ident)
    if m.get("textHTML"):
        r = await c.get(f"{BASE}/{ident}/text.html")
        return r.text if r.status_code == 200 else None
    if not (m.get("textPDF") and m.get("texts")):
        return None
    from legal_cite import pdf_tj
    pdf_tj.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    pdf = pdf_tj.CACHE_DIR / f"nowelizacja_{ident.replace('/', '_')}.pdf"
    if not pdf.exists():
        try:
            tresc = await pdf_tj.pobierz_pdf(c, f"{BASE}/{ident}/text.pdf")
        except (httpx.HTTPStatusError, pdf_tj.NiePDF):
            return None
        pdf.write_bytes(tresc)
    return await asyncio.to_thread(_warstwa_z_indeksami, pdf)


_FRAGMENT_XML = re.compile(r'<text top="(-?\d+)" left="(-?\d+)" width="(-?\d+)" height="(-?\d+)" font="\d+">(.*?)</text>', re.S)
_MAKS_ODSTEP = 3    # px między numerem a indeksem w układzie pdftohtml


def _warstwa_z_indeksami(pdf) -> str | None:
    """Warstwa tekstowa PDF z indeksami górnymi. pdftotext skleja „art. 22¹” w „art. 221”, czyli w numer innego
    artykułu (Dz.U. 2025 poz. 807, art. 22¹ k.p.); wielkość czcionki podaje pdftohtml z tego samego pakietu."""
    from legal_cite import pdf_tj
    tekst = pdf_tj._warstwa(pdf, pdf.with_suffix(".txt"))
    if tekst is None:
        return None
    try:
        xml = subprocess.run(["pdftohtml", "-xml", "-i", "-stdout", "-enc", "UTF-8", str(pdf)], check=True, timeout=120,
                             capture_output=True).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError) as e:
        logger.warning("indeksy pdf %s blad=%s", pdf.name, type(e).__name__)
        return None         # bez indeksów „nie wymienia art. 22¹” byłoby zgadywaniem: lepiej „treści nie sprawdzono”
    return _wstaw_indeksy(tekst, xml)


def _wstaw_indeksy(tekst: str, xml: str) -> str | None:
    """„221” → „22¹” tam, gdzie w układzie strony „1” jest mniejsze i stoi tuż za „22”. Gdy ten sam ciąg jest w
    dokumencie także zwykłym numerem, rozstrzyga otoczenie (najbliższe litery i cyfry). None, gdy układu nie ma albo
    numeru artykułu nie da się rozstrzygnąć: „nie wymienia” byłoby wtedy zgadywaniem."""
    fragmenty = [(*map(int, m.groups()[:4]), _html.unescape(re.sub(r'<[^>]+>', '', m.group(5))))
                 for m in _FRAGMENT_XML.finditer(xml)]
    if not fragmenty:
        return None
    czesci: list[str] = []
    zlepki: set[str] = set()
    k = 0
    while k < len(fragmenty):
        gora, lewa, szer, wys, t = fragmenty[k]
        poprz = fragmenty[k - 1] if k else None
        obok = bool(poprz) and abs(lewa - poprz[1] - poprz[2]) <= _MAKS_ODSTEP and abs(gora - poprz[0]) < max(poprz[3], wys)
        czesci.append(("" if obok else "\n") + t)
        k += 1
        # ciąg małych, podniesionych fragmentów tuż za numerem: indeks bywa rozbity („3” i „c” w osobnych czcionkach)
        baza = re.search(r'(?<![\w.,])\d+[a-z]{0,3}$', t)
        prawa, n, maly, wys_ind = lewa + szer, k, "", 0
        while baza and n < len(fragmenty):
            g2, l2, s2, w2, t2 = fragmenty[n]
            if not (w2 < 0.8 * wys and abs(l2 - prawa) <= _MAKS_ODSTEP and gora - 0.4 * wys <= g2 <= gora + 0.3 * wys):
                break
            # za indeksem mała kropka, odstęp albo zwykły tekst o niższym wierszu niż numer („Art. 18³ᶜᵃ.”, „art. 22² w”)
            if maly and (maly[-1].isspace() or w2 > 1.2 * wys_ind or not re.match(r'[\w)]', t2)):
                break
            wys_ind = wys_ind if maly else w2
            maly, prawa, n = maly + t2, l2 + s2, n + 1
        indeks = maly.strip()
        # „1)” podniesione w całości to odsyłacz przypisu, także gdy nawias jest osobnym fragmentem
        if indeks and re.fullmatch(r'\d{0,3}[a-z]{0,3}', indeks) and not any(x.isascii() for x in indeks.translate(_NA_INDEKS)):
            czesci.append(maly.translate(_NA_INDEKS))
            zlepki.add(baza.group() + indeks)
            k = n
    uklad = "".join(czesci)
    for zlepek in sorted(zlepki, key=len, reverse=True):
        # wszystkie podziały zlepka na numer i indeks obok zapisu zwykłego: „221”, „22¹”, „2²¹”
        formy = [zlepek] + [zlepek[:i] + zlepek[i:].translate(_NA_INDEKS) for i in range(1, len(zlepek))]
        granice = rf'(?<![\w{_SUP}])(?:{{}})(?![\w{_SUP}])'
        wzor = re.compile(granice.format("|".join(map(re.escape, formy))))
        zwykly = re.compile(granice.format(re.escape(zlepek)))
        wystapienia = list(wzor.finditer(uklad))
        znane = {m.group() for m in wystapienia}
        if len(znane) == 1:
            tekst = zwykly.sub(znane.pop(), tekst)
            continue
        otoczenia: dict[tuple[str, str], set[str]] = {}
        for m in wystapienia:
            for klucz in _otoczenie(uklad, m):
                otoczenia.setdefault(klucz, set()).add(m.group())
        kawalki, koniec = [], 0
        for m in zwykly.finditer(tekst):
            obie, lewo, prawo = (otoczenia.get(o, set()) for o in _otoczenie(tekst, m))
            # pełne otoczenie; inaczej jedna strona, o ile druga jej nie przeczy
            mozliwe = obie or (lewo & prawo if lewo and prawo else lewo or prawo)
            if len(mozliwe) == 1:
                kawalki += [tekst[koniec:m.start()], next(iter(mozliwe))]
                koniec = m.end()
            elif _PO_ARTYKULE.search(tekst[max(0, m.start() - 80):m.start()]):
                return None
        tekst = "".join(kawalki) + tekst[koniec:]
    return tekst


# numer stoi po „art.”, także dalej w wyliczeniu albo zakresie („art. 5, 12a i …”)
_PO_ARTYKULE = re.compile(rf'(?i)\bart\.\s*(?:\d+[a-z]*[{"¹²³⁴⁵⁶⁷⁸⁹⁰ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ"}]*\s*(?:,|–|-|\bi\b|\boraz\b|\blub\b|\balbo\b)\s*)*$')


def _otoczenie(tekst: str, m: re.Match) -> list[tuple[str, str]]:
    """Klucze otoczenia numeru: litery i cyfry przed nim i za nim, bez odstępów, łamania wierszy i indeksów."""
    def gole(t: str) -> str:
        return re.sub(r'[\W_]+', '', t.translate(_SUP_NA_ZWYKLE)).lower()
    przed, za = gole(tekst[max(0, m.start() - 60):m.start()])[-14:], gole(tekst[m.end():m.end() + 60])[:14]
    return [(przed, za), (przed, "|"), ("|", za)]


_RE_POLA_NOWEL = re.compile(r'nowelizacje_po_tj=([^;\s]+); nowelizacje_oczekujace=([^;\s]+)')
_MAKS_NOWEL = 6      # ile nowelizacji po t.j. czytamy w trybie domyślnym; więcej → odesłanie do na_dzien
# limit OCZEKIWANIA odpowiedzi głównej na dodatek „przepisy zmieniające”. Parsowanie idzie w wątku
# (asyncio.to_thread), więc limit działa także przy dużym dokumencie; rozpoczęty wątek i pdftotext
# (własny limit 120 s) kończą pracę w tle — wynik po limicie nie trafia do odpowiedzi
_BUDZET_S = 75.0


def _nowele_z_pol(odpowiedz: str) -> list[tuple[str, str, bool]]:
    """(id, data ISO, czy_oczekuje) z pól [dla modelu] odpowiedzi trybu domyślnego; nowelizacje bez daty
    w wykazie ELI na końcu, z pustą datą."""
    m = _RE_POLA_NOWEL.search(odpowiedz)
    if not m:
        return []
    out = []
    for grupa, oczek in ((m.group(1), False), (m.group(2), True)):
        for x in grupa.split(","):
            if "@" in x:
                ident, data = x.split("@", 1)
                out.append((ident, data, oczek))
    m = re.search(r'; nowelizacje_bez_daty=([^;\s]+)', odpowiedz[m.end():])
    return out + [(x, "", False) for x in (m.group(1).split(",") if m else [])]


def _opis_bez_daty(meta: dict) -> str:
    """Co ELI mówi o nowelizacji, przy której wykaz nie podaje daty zmian: ogłoszenie, status, adnotacja o wejściu
    w życie (dosłownie, skrócona). Daty całej nowelizacji nie podajemy jako daty zmian tej ustawy."""
    czesci = ["wykaz ELI nie podaje daty zmian tej ustawy"]
    if _data(meta.get("promulgation")):
        czesci.append(f"ogłoszona {_data_pl(meta['promulgation'])}")
    if "uchylon" in (meta.get("status") or "").lower():
        czesci.append("wg ELI akt uchylony")
    uwaga = " ".join((meta.get("comments") or "").split())
    if uwaga:
        czesci.append(f"adnotacja ELI: „{uwaga[:300]}{'…' if len(uwaga) > 300 else ''}”")
    return "; ".join(czesci)


def dolacz_sekcje(odpowiedz: str, sekcja: str, pole: str) -> str:
    """Sekcja tekstowa przed linią [dla modelu] + pole przepisy_zmieniajace=… w tej linii."""
    przed, _, po = odpowiedz.rpartition("\n\n[dla modelu] ")
    return f"{przed}{sekcja}\n\n[dla modelu] {pole}; {po}" if przed else odpowiedz + sekcja


def _temat_ustawy(tytul: str) -> str:
    """„Ustawa z dnia 5 lipca 2018 r. o krajowym systemie cyberbezpieczeństwa” → „o krajowym systemie …”."""
    return re.sub(r'^.*?z dnia \d{1,2} \w+ \d{4} r\.\s*[–-]?\s*', '', tytul or "").strip()


_UWAGA_KONCOWA = ("Brzmienia po zmianach NIE ustalam: sprawdź pełny tekst każdej nowelizacji (przepisy przejściowe, "
                  "wyjątki w przepisie o wejściu w życie); tekst jednolity mógł już uwzględniać część tych zmian.")


async def _segment_nowelizacji(c: httpx.AsyncClient, ident: str, ident_aktu: str, data_ustawy: str,
                               temat: str) -> tuple[str | None, str, str]:
    """(segment, status, rodzaj źródła). status: ok | brak_dokumentu | brak_fragmentu | blad. Do pamięci
    podręcznej trafia tylko wynik ustalony (tekst został pobrany); chwilowy błąd pobrania nie jest zapamiętywany."""
    klucz = (ident, ident_aktu, temat)   # osobny słownik niż `_segmenty` trybu na_dzień (tam segment bez tematu)
    meta = await _meta(c, ident)
    zrodlo = "tekst HTML z ELI" if meta.get("textHTML") else "NIEURZĘDOWY odczyt PDF (pdftotext)"
    hit = _segmenty_tematu.get(klucz)
    if hit and time.monotonic() - hit[0] < (_TTL if hit[1] else _TTL_BRAKU):
        return hit[1], ("ok" if hit[1] else "brak_fragmentu"), zrodlo
    tekst = await _tekst_nowelizacji(c, ident)
    if not tekst:
        return None, "brak_dokumentu", zrodlo
    seg = await asyncio.to_thread(_segment, tekst, data_ustawy, temat, bool(meta.get("textHTML")))
    _segmenty_tematu[klucz] = (time.monotonic(), seg)   # brak fragmentu krócej: strona błędu z HTTP 200 nie zatruwa cache
    return seg, ("ok" if seg else "brak_fragmentu"), zrodlo


async def _wiersz_nowelizacji(c: httpx.AsyncClient, ident: str, data: str, oczek: bool, art: str,
                              ident_aktu: str, data_ustawy: str, temat: str) -> tuple[str, str]:
    """(wiersz tekstu, kod pola) dla jednej nowelizacji."""
    if data:
        termin = ("data zmian tej ustawy wg wykazu ELI: "
                  + (f"{_data_pl(data)} (data jeszcze przyszła)" if oczek else _data_pl(data)))
    else:
        termin = _opis_bez_daty(await _meta(c, ident))
    seg, status, zrodlo = await _segment_nowelizacji(c, ident, ident_aktu, data_ustawy, temat)
    pdf = f"https://api.sejm.gov.pl/eli/acts/{ident}/text.pdf"
    naglowek = (f"• {_adres(ident)} — {termin}; terminu wejścia w życie "
                f"przytoczonego przepisu nie ustalono — sprawdź przepis końcowy i wyjątki; źródło: {zrodlo}; pełny tekst: {pdf}")
    if seg is None:
        powod = ("nie udało się pobrać tekstu nowelizacji" if status == "brak_dokumentu"
                 else "nie ustalono jednoznacznie części zmieniającej tę ustawę (inny tytuł albo kilka ustaw tej samej daty)")
        return f"{naglowek}\n  → {powod}; art. {art} niesprawdzony.", f"{ident}:nieodczytana"
    try:
        przepisy = await asyncio.to_thread(przepisy_zmieniajace, seg, art)
    except NiepewnyOdczyt as e:
        return (f"{naglowek}\n  → odczyt niepewny ({e}) — nie przytaczam wycinka; art. {art} niesprawdzony, "
                "przeczytaj pełny tekst nowelizacji."), f"{ident}:niepewny"
    ucieto = any("[UCIĘTO" in p for p in przepisy)
    if przepisy:
        return (f"{naglowek}\n" + "\n".join(f"  {x}" for x in przepisy)
                + ("\n  → przepis ucięty — przeczytaj pełny tekst nowelizacji." if ucieto else "")), \
            f"{ident}:wymienia" + (":ucieto" if ucieto else "")
    if await asyncio.to_thread(_calosciowo, seg):
        return (f"{naglowek}\n  → nie rozpoznano przepisu dotyczącego art. {art}, ale nowelizacja zmienia ustawę "
                "całościowo albo zastępuje całe rozdziały — może go dotyczyć."), f"{ident}:calosciowa"
    return (f"{naglowek}\n  → nie rozpoznano przepisu dotyczącego art. {art} (nie wykluczam zmiany pośredniej ani nierozpoznanego "
            "zapisu)."), f"{ident}:nie_rozpoznano"


async def dopisz_przepisy_zmieniajace(info: dict, art: str, odpowiedz: str) -> str:
    """Tryb domyślny (etap 1, 2026-12-20): gdy po tekście jednolitym weszły w życie (albo czekają) nowelizacje,
    pod brzmieniem z t.j. dopisujemy DOSŁOWNE przepisy każdej z nich dotyczące artykułu — z datą zmian tej
    ustawy wg wykazu ELI. Brzmienia po zmianach nie ustalamy. Tylko dla ustaw; łączny budżet czasu `_BUDZET_S`;
    każda nowelizacja osobno (awaria jednej nie przerywa następnych)."""
    nowele = _nowele_z_pol(odpowiedz)
    if not nowele or "[dla modelu]" not in odpowiedz or not re.match(r'\d+', art or ""):
        return odpowiedz
    dopisek = " i nowelizacji bez daty w wykazie ELI" if any(not d for _, d, _ in nowele) else ""
    # limit liczy tylko nowelizacje z datą: wpis bez daty nie może odebrać odpowiedzi ich wycinków
    z_data = sum(1 for _, d, _ in nowele if d)
    if z_data > _MAKS_NOWEL:
        osobno = (f", a przy {len(nowele) - z_data} wykaz ELI nie podaje daty zmian" if dopisek else "")
        return dolacz_sekcje(
            odpowiedz, f"\n\nPrzepisy zmieniające: po tym tekście jednolitym jest {z_data} nowelizacji{osobno} — nie "
            "przytaczam ich treści; możesz użyć verify_article z na_dzien (narzędzie spróbuje ustalić brzmienie "
            "i wskaże niepewności).", "przepisy_zmieniajace=pominiete_za_duzo")
    start = time.monotonic()
    wiersze, pola = [], []
    async with httpx.AsyncClient(timeout=40, follow_redirects=True) as c:
        ident_aktu = f"{info['pub']}/{info['year']}/{info['pos']}"
        try:
            meta = await asyncio.wait_for(_meta(c, ident_aktu), _BUDZET_S)
        except Exception as e:  # noqa: BLE001
            logger.warning("przepisy zmieniajace meta blad=%s", type(e).__name__)
            return dolacz_sekcje(odpowiedz, "\n\nPrzepisy zmieniające: nie sprawdzono (metadane aktu niedostępne: "
                                 f"{type(e).__name__}).", "przepisy_zmieniajace=blad_metadanych")
        tytul = meta.get("title") or ""
        data_m = re.search(r'z dnia (\d{1,2} \w+ \d{4} r\.)', tytul)
        if not data_m or not re.match(r'(?i)\s*(ustawa|kodeks)\b', tytul):
            return dolacz_sekcje(odpowiedz, "\n\nPrzepisy zmieniające: dodatek obsługuje tylko ustawy — dla tego aktu "
                                 "nie sprawdzono nowelizacji po tekście jednolitym.",
                                 "przepisy_zmieniajace=nieobslugiwane_nie_ustawa")
        temat = _temat_ustawy(tytul)
        for ident, data, oczek in nowele:
            if ident.count("/") != 2:   # wadliwy wpis ELI bez identyfikatora: nie ma czego pobrać ani zalinkować
                wiersze.append("• wpis bez identyfikatora w wykazie ELI — niesprawdzony.")
                pola.append("?:brak_identyfikatora")
                continue
            zostalo = _BUDZET_S - (time.monotonic() - start)
            try:
                if zostalo <= 1:
                    raise asyncio.TimeoutError
                wiersz, pole = await asyncio.wait_for(
                    _wiersz_nowelizacji(c, ident, data, oczek, art, ident_aktu, data_m.group(1), temat), zostalo)
            except asyncio.TimeoutError:
                wiersz, pole = (f"• {_adres(ident)} — niesprawdzona (przekroczono limit czasu dodatku); pełny tekst: "
                                f"https://api.sejm.gov.pl/eli/acts/{ident}/text.pdf"), f"{ident}:limit_czasu"
            except Exception as e:  # noqa: BLE001 — jedna nowelizacja nie przerywa pozostałych
                logger.warning("przepisy zmieniajace %s blad=%s", ident, type(e).__name__)
                wiersz, pole = (f"• {_adres(ident)} — niesprawdzona ({type(e).__name__}); pełny tekst: "
                                f"https://api.sejm.gov.pl/eli/acts/{ident}/text.pdf"), f"{ident}:blad"
            wiersze.append(wiersz)
            pola.append(pole)
    sekcja = (f"\n\nSprawdzenie nowelizacji po tym tekście jednolitym{dopisek} pod kątem art. {art} (wycinki, w których pada "
              "numer artykułu — dosłownie z tekstu nowelizacji; samo wymienienie numeru nie przesądza, że zmieniono "
              "jego treść; wiążący jest tekst w Dz.U.):\n" + "\n".join(wiersze) + "\n" + _UWAGA_KONCOWA)
    return dolacz_sekcje(odpowiedz, sekcja, "przepisy_zmieniajace=" + ",".join(pola))


def _data_pl(iso: str) -> str:
    d = _data(iso)
    return f"{d:%d.%m.%Y}" if d else (iso or "data nieznana")


def _pozycja_art(raw_html: str, art: str) -> int:
    """Pozycja znacznika artykułu w HTML tekstu jednolitego (-1, gdy go nie ma)."""
    klucz = core._kanon_art(art)
    poz = raw_html.find(f'data-id="arti_{klucz}"') if klucz else -1
    if poz < 0 and klucz and re.search(r'_\d+[a-z]+$', klucz):  # t.j. 2024: „arti_131_1_a”
        poz = raw_html.find('data-id="arti_' + re.sub(r'_(\d+)([a-z]+)$', r'_\1_\2', klucz) + '"')
    if poz < 0 and klucz and klucz.isdigit():  # artykuł bez własnego znacznika: nagłówek w tekście
        m = re.search(rf'Art\.(?:\s|&nbsp;)*{klucz}\s*\.', raw_html)
        poz = m.start() if m else -1
    return poz


def _rozdzial(raw_html: str, art: str) -> str | None:
    """Numer rozdziału, w którym stoi artykuł (wg znaczników HTML tekstu)."""
    return ((_struktura(raw_html, art) or {}).get("chpt") or "").replace(" ", "") or None


def _struktura(raw_html: str, art: str) -> dict | None:
    """Jednostki wyższego rzędu, w których stoi artykuł, wg znaczników HTML tekstu jednolitego:
    {"book": …, "titl": …, "bran": …, "chpt": …, "schp": …} (księga, tytuł, dział, rozdział, oddział),
    numer z odstępem zamiast „_” („bran_II_1” → „II 1”), None przy typie, w którym artykuł nie stoi.
    None, gdy artykułu nie znaleziono albo tekst nie ma znaczników jednostek — położenia nie znamy."""
    poz = _pozycja_art(raw_html, art)
    if poz < 0:
        return None
    if not re.search(r'data-id="(?:book|titl|bran|chpt|schp)_', raw_html):
        return None    # tekst bez znaczników jednostek: nie wiemy, czy artykuł stoi w dziale
    wynik = dict.fromkeys(("book", "titl", "bran", "chpt", "schp"))
    for m in re.finditer(r'<div class="unit unit_(book|titl|bran|chpt|schp)[^"]*" id="[^"]*" data-id="\1_([^"]+)"',
                         raw_html[:poz]):
        if wynik[m.group(1)] is None and poz < core._koniec_div(raw_html, m.start()):
            wynik[m.group(1)] = m.group(2).replace("_", " ")
    return wynik


_WEJSCIE_RE = re.compile(r'ustawa wchodzi w życie (?:po upływie|z dniem|z upływem|(?:od )?pierwszego dnia)\b[^;:„]*?'
                         r'(?:ogłoszenia|\d{4} r|miesiąca[^.;]{0,60})\.', re.IGNORECASE)
_bez_odroczen: dict[str, bool] = {}   # adres nowelizacji → przepis końcowy wprowadza całą ustawę jednego dnia


def _jeden_termin(tekst: str) -> bool:
    """Czy przepis końcowy nowelizacji wprowadza w życie całą ustawę jednego dnia. True tylko przy pełnym zdaniu
    z terminem, bez wyjątku, zastrzeżenia i bez innego „wchodzi w życie” w całym akcie; w każdej wątpliwości False."""
    czysty = re.sub(r'\s+', ' ', core._strip_html(tekst) if "<" in tekst else tekst)
    m = None
    for m in _WEJSCIE_RE.finditer(czysty):
        pass
    if m is None or re.search(r'(?i)wyjątk|zastrzeż|z tym,? że|przy czym|z mocą|warunk|\bart\. ', m.group(0)):
        return False
    reszta = czysty[:m.start()] + " " + czysty[m.end():]
    # „… 2009 r., z wyjątkiem …”, „… 2009 r. z mocą od …”: kropka skrótu nie kończy zdania
    return not re.match(r'\s*[^\sA-ZĄĆĘŁŃÓŚŹŻ„”"\d(\[*]', czysty[m.end():]) and not re.search(r'(?i)\b(?:wchodz|wejd|wesz)\w+ w życie', reszta)


def _zakres_wyroku(tekst: str, data_ustawy: str) -> str:
    """Treść wyroku TK do szukania artykułu. Sentencja o całej ustawie („ustawa z dnia … jest niezgodna”) nie wymienia
    artykułów, więc dopisujemy znacznik zmiany całej ustawy."""
    czysty = re.sub(r'\s+', ' ', core._strip_html(tekst))
    cala = re.search(rf'(?i)\bustaw[aęą] z dnia {re.escape(data_ustawy)}', czysty)
    return czysty + (" @CALA_USTAWA@" if cala else "")


_koncowe_nowel: dict[tuple[str, str], tuple[dict | None, list[str | None]]] = {}
# (nowelizacja, akt) → przepis końcowy nowelizacji i numery jej artykułów, które zmieniają ten akt


def _artykuly_zmieniajace(tekst: str, segment: str) -> list[str | None]:
    """Numery artykułów nowelizacji, od których zaczynają się przepisy zmieniające ustawę („Art. 4. W ustawie
    z dnia …”); None, gdy numeru nie ma tuż przed nimi."""
    plaski, out = _tekst_plaski(tekst), []
    for wiersz in segment.split("\n"):
        i = plaski.find(wiersz) if wiersz.startswith("W ustawie") else -1
        m = re.search(r'\bArt\.\s*(\d+[a-z]*)\s*\.\s*(?:1\.\s*)?$', plaski[max(0, i - 40):i]) if i > 0 else None
        out.append(m[1] if m else None)
    return out


def _punkty_uchylenia(segment: str, art: str, rozdzial: str | None) -> set[int] | None:
    """Punkty przepisu zmieniającego, które uchylają artykuł albo jego rozdział; None, gdy któregoś nie rozpoznano."""
    out = set()
    for czesc in re.split(r'(?<![\w.])(?=\d+[a-z]*\)\s)', segment):
        if _uchyla(czesc, art, rozdzial):
            m = re.match(r'(\d+)[a-z]*\)\s', czesc)
            if not m:
                return None
            out.add(int(m[1]))
    return out or None


def _uchylenie_najpozniej(koncowy: dict | None, artykuly: list[str | None], punkty: set[int] | None,
                          wejscie: _dt.date | None, ogloszenie: _dt.date | None) -> _dt.date | None:
    """Najpóźniejszy dzień, w którym mogło wejść w życie uchylenie; None, gdy nie da się go ustalić.
    Wykaz ELI ma jedną datę na całą nowelizację: Dz.U. 2023 poz. 240 stoi w nim z datą 21.02.2023, a przepisy
    o telepracy (rozdział IIb k.p., art. 1 pkt 2) uchyliła dopiero po upływie 2 miesięcy od ogłoszenia."""
    if not koncowy or not wejscie or not artykuly or None in artykuly:
        return None
    zdanie, *wyjatki = re.split(r'(?i)wyjątk\w*', koncowy["terminy"], maxsplit=1)
    # odroczenie zapisane inaczej niż „z wyjątkiem” albo dla całej jednostki aktu („działu III”, „części czwartej”)
    if (re.search(r'(?i)\bz tym|przy czym|zastrzeż|\bart\.|(?:wchodz|wejd)\w+ w życie', zdanie)
            or re.search(r'(?i)\b(?:dział(?:u|ów|em|y)?|tytuł(?:u|ów|em)?|częś\w+|ksi[ęą]g\w*|przepis\w*)\s', " ".join(wyjatki))):
        return None
    czlony = re.split(r'(?i)(\b(?:wchodz|wejd)\w+ w życie)', wyjatki[0] if wyjatki else "")
    terminy, artykul = [wejscie], None
    for nr_czlonu in range(0, len(czlony), 2):
        # człon zaczyna się od terminu poprzedniego wyjątku; dalszy „pkt 2, który…” dziedziczy po nim artykuł
        czego = czlony[nr_czlonu]
        if nr_czlonu:
            czego = (re.split(r'[,;]|\boraz\b|\bi\s+(?=art\.|pkt)', czego, maxsplit=1) + [""])[1]
        przed_pkt, *reszta = re.split(r'\bpkt\b|\blit\.', czego, maxsplit=1)
        if artykul and reszta and "art." not in przed_pkt:
            czego = f"art. {artykul} {czego}"
        artykul = (re.findall(r'\bart\.\s*(\d+[a-z]*)', re.sub(r'(?i)w zakresie.*', '', czego)) or [artykul])[-1]
        for nr in artykuly:
            if not _wymienia(czego, nr):
                continue
            # Liczba po „pkt”, która nie jest numerem artykułu, ustępu ani paragrafu, może być punktem (także punktem
            # następnego artykułu z wyliczenia): zostaje więc za dużo wyjątków, nie za mało.
            m = re.search(rf'(?i)\bart\.\s*{nr}(?!\w)\s*pkt\b(.*)', czego)
            if m and punkty is not None and len(re.findall(rf'(?i)\bart\.\s*{nr}(?!\w)', czego)) == 1:
                zakresy = [(int(a), int(b or a)) for a, b in re.findall(
                    r'(\d+)[a-z]*(?:\s*[-–]\s*(\d+))?', re.sub(r'(?:art\.|ust\.|§)\s*\d+\S*', ' ', m[1]))]
                if not any(a <= p <= b for a, b in zakresy for p in punkty):
                    continue
            if nr_czlonu + 2 >= len(czlony) or re.search(r'(?i)z dniem|po upływie', czego):
                return None     # wyjątek bez „wchodzi w życie” albo z drugim terminem w środku („pkt 2 – z dniem …”)
            terminy.append(_termin(czlony[nr_czlonu + 2], ogloszenie))
    return None if None in terminy else max(terminy)


_MAKS_OKRES = 20     # ile nowelizacji między tekstami jednolitymi czytamy w całości
_MAKS_WOKOL_DNIA = 40   # a gdy jest ich więcej — ile po wskazanym dniu i niedawnych (k.c. na 1.01.2010: 20)
# Nowelizacja sprzed dnia mogła mieć przepis, który wszedł w życie po nim (wykaz ELI podaje jedną datę).
_ODROCZENIE = _dt.timedelta(days=3 * 366)    # około 3 lat


async def _nowelizacje(c: httpx.AsyncClient, meta: dict, od: _dt.date, do: _dt.date,
                       art: str, sprawdzaj: bool, rozdzial: str | None = None,
                       ogloszone_do: _dt.date | None = None,
                       bez_daty: list[dict] | None = None, struktura: dict | None = None,
                       dzien: _dt.date | None = None) -> list[dict]:
    """Nowelizacje ustawy wchodzące w życie w (od, do], z datą i — gdy sprawdzaj —
    informacją, czy wymieniają artykuł albo jego rozdział (None = nie dało się
    sprawdzić). Z listą `bez_daty` dopisuje do niej nowelizacje, dla których wykaz ELI
    nie podaje daty zmian (np. wejście warunkowe, np. ustawa o systemie EES), ogłoszone
    najpóźniej `do` — przeczytane tak samo, z polem data=None. Gdy nowelizacji jest za dużo,
    a podano `dzien`, czytamy tylko te po nim, z ok. 3 lat przed nim i bez daty; pozostałe mają wymienia=None."""
    data_ustawy = re.search(r'z dnia (\d{1,2} \w+ \d{4} r\.)', meta.get("title") or "")
    temat = _temat_ustawy(meta.get("title") or "")
    out = []
    wpisy = [(ent, _data(ent.get("date"))) for ent in (meta.get("references") or {}).get("Akty zmieniające", [])]
    if bez_daty is not None:
        wpisy = [(ent, d) for ent, d in wpisy if d is None or od < d <= do]
    else:
        wpisy = [(ent, d) for ent, d in wpisy if d and od < d <= do]
    if ogloszone_do:  # wstępnie po roku z adresu (DU/RRRR/poz.), dokładnie po dacie ogłoszenia niżej
        wpisy = [(ent, d) for ent, d in wpisy
                 if not re.match(r'\w+/(\d{4})/', ent["id"]) or int(ent["id"].split("/")[1]) <= ogloszone_do.year]
    # przy setkach nowelizacji (stan sprzed pierwszego t.j. w ELI) nie pobieramy każdej; o brzmieniu z kolejnego
    # tekstu rozstrzygają nowelizacje po dniu (k.c. na 1.01.2010: 6 z ponad 90) i niedawne z odroczonym przepisem
    czytane = wpisy if len(wpisy) <= _MAKS_OKRES else [
        (ent, d) for ent, d in wpisy if dzien and (d is None or d > dzien - _ODROCZENIE)]
    czytane = {ent["id"] for ent, _ in czytane} if sprawdzaj and len(czytane) <= _MAKS_WOKOL_DNIA else set()
    for ent, d in wpisy:
        sprawdzaj = ent["id"] in czytane
        poz = {"id": ent["id"], "data": d, "wymienia": None, "nowe_brzmienie": None, "uchyla": False,
               "calosciowa": False, "wejscie_aktu": None, "ogloszenie": None, "jeden_termin": False,
               "przeczytana": False, "uchyla_najpozniej": None}
        m = None    # po błędzie pobrania nie mogą zostać metadane poprzedniej nowelizacji
        if sprawdzaj or ogloszone_do or d is None:
            # data z wykazu dotyczy zmian TEJ ustawy; cała nowelizacja może wejść
            # w życie wcześniej (np. ustawa o AI: całość 11.08.2026, rozdział
            # „Zmiany w przepisach” 28.10.2026)
            try:
                m = await _meta(c, ent["id"])
                poz["wejscie_aktu"] = _data(m.get("entryIntoForce"))
                poz["ogloszenie"] = _data(m.get("announcementDate"))
            except (httpx.HTTPError, ValueError):
                pass
            if ogloszone_do and poz["ogloszenie"] and poz["ogloszenie"] > ogloszone_do:
                continue
            if d is None:   # „announcementDate” ustawy to data uchwalenia; w Dz.U. ogłoszono ją później
                poz["ogloszenie"] = _data(m.get("promulgation")) if m else None
            if d is None and poz["ogloszenie"] and poz["ogloszenie"] > do:
                continue    # ogłoszona po tym dniu: wtedy jeszcze nie obowiązywała
        if sprawdzaj and data_ustawy:
            kl = (ent["id"], meta.get("ELI") or "")
            if kl not in _segmenty:
                _segmenty[kl] = None
                try:
                    tekst = await _tekst_nowelizacji(c, ent["id"])
                    if tekst:
                        _bez_odroczen[ent["id"]] = _jeden_termin(tekst)
                        # wyrok TK stoi w wykazie jak nowelizacja, ale nie ma części „w ustawie … wprowadza się
                        # zmiany”: artykuł, którego dotyczy, wymienia w sentencji, więc czytamy całość
                        wyrok = re.match(r'(?:Wyrok|Orzeczenie|Postanowienie) Trybunału Konst', (m or {}).get("title") or "")
                        _segmenty[kl] = ((_zakres_wyroku(tekst, data_ustawy.group(1)), "") if wyrok else
                                         _segmenty_ustawy(tekst, data_ustawy.group(1), temat))
                        if _segmenty[kl] and "uchyla" in _segmenty[kl][0]:
                            _koncowe_nowel[kl] = _przepis_koncowy(tekst), _artykuly_zmieniajace(tekst, _segmenty[kl][0])
                except (httpx.HTTPError, OSError, subprocess.SubprocessError, ValueError) as e:
                    logger.warning("nowelizacja %s blad=%s", ent["id"], type(e).__name__)
            if _segmenty[kl] is not None:
                poz["przeczytana"], poz["jeden_termin"] = True, _bez_odroczen.get(ent["id"], False)
                seg, cytaty = _segmenty[kl]
                poz["wymienia"] = _wymienia(seg, art) or bool(
                    rozdzial and re.search(rf'(?i)rozdzia\w*\s+{re.escape(rozdzial)}(?![\d\w])', seg))
                poz["nowe_brzmienie"] = _nowe_brzmienie(seg, art)
                poz["uchyla"] = _uchyla(seg, art, rozdzial)
                if poz["uchyla"] and m and not poz["jeden_termin"]:
                    koncowy, artykuly = _koncowe_nowel.get(kl, (None, []))
                    termin = _uchylenie_najpozniej(koncowy, artykuly, _punkty_uchylenia(seg, art, rozdzial),
                                                   poz["wejscie_aktu"], _data(m.get("promulgation")))
                    # przepis końcowy też bywa zmieniany: uchylenie art. 55 i 57 ustawy o KRS (Dz.U. 2018 poz. 398)
                    # przesunięto z 1.02.2019 na 1.12.2020
                    if termin and (not koncowy["artykul"] or await _zmiany_przepisu_koncowego(c, m, koncowy["artykul"], termin)):
                        termin = None
                    poz["uchyla_najpozniej"] = termin
                poz["calosciowa"] = "@CALA_USTAWA@" in seg or _calosciowa(seg) or _cala_jednostka(seg, struktura)
                if _wymienia(cytaty, art) or _calosciowa(cytaty) or _cala_jednostka(cytaty, struktura):
                    # zmiana innej nowelizacji: możliwa, termin nieznany (także obok zmiany bezpośredniej)
                    poz["wymienia"] = poz["wymienia"] or None
                    poz["jeden_termin"] = False
        if d is None:
            bez_daty.append(poz)
            continue
        out.append(poz)
    return sorted(out, key=lambda p: p["data"])


def _opis_nowelizacji(lista: list[dict], art: str, rozdzial: str | None = None) -> str:
    if not lista:
        return ""
    wiersze = []
    for p in lista[:15]:
        w = {True: f"wymienia art. {art}" + (f" lub jego rozdział {rozdzial}" if rozdzial else ""),
             False: f"nie wymienia art. {art} wprost",
             None: "treści nie sprawdzono"}[p["wymienia"]]
        if p.get("uchyla"):
            w = f"UCHYLA art. {art}" + (f" (uchyla rozdział {rozdzial})" if rozdzial else "")
        cala = p.get("wejscie_aktu")
        inna = f"; cała ustawa zmieniająca od {cala:%d.%m.%Y}" if cala and cala != p["data"] else ""
        wiersze.append(f"- {_adres(p['id'])}, wejście w życie zmian {p['data']:%d.%m.%Y}{inna} ({w})")
    if len(lista) > 15:
        wiersze.append(f"- … i {len(lista) - 15} kolejnych")
    wiersze.append("Daty wg wykazu ELI to wejście w życie zmian w tej ustawie — może być inne niż wejście "
                   "w życie całej ustawy zmieniającej; pojedyncze przepisy zmieniające mogą mieć jeszcze "
                   "inne terminy (sprawdź przepis końcowy nowelizacji).")
    return "\n".join(wiersze)


def _zrodlo(wpis: dict) -> str:
    adres = wpis["meta"].get("displayAddress") or _adres(wpis["id"])
    if wpis["pierwotny"]:
        return f"tekst pierwotny ustawy ({adres}, HTML)"
    rodzaj = "tekst urzędowy HTML" if wpis["html"] else "NIEURZĘDOWY odczyt urzędowego PDF"
    return f"t.j. {adres} z {wpis['data']:%d.%m.%Y}, {rodzaj}"


def _sama_tresc(s: str | None) -> str:
    """Artykuł bez nagłówka „Art. N.” — źródło czasem myli „l” z „1” w numerze („Art. 5891.” = art. 589l) —
    i bez adnotacji narzędzia o naprawionym numerze i o dopisanym odstępie."""
    return re.sub(r'\n\n⚠ (?:Źródło drukuje numer|HTML z ELI ma tu sklejone)[^\n]*', '',
                  re.sub(r'^\s*Art\.\s*\S+?\s*\.', '', s or ""))


_UCHYLONY_RE = re.compile(r'(?i)\W*\(\s*uchylon[ya]\s*\)(?:\s*⚠.*)?\s*', re.S)


def _pisownia_w_kolejnym(a: str, b: str, nast: dict) -> str:
    """Uwaga, gdy kolejny tekst ma tę samą treść z innymi odstępami („niepóźniej”); inaczej ""."""
    from legal_cite import pdf_tj
    pary = pdf_tj.roznice_pisowni(_sama_tresc(a), _sama_tresc(b))
    return pdf_tj.uwaga_pisowni(pary, f"w kolejnym tekście ({_zrodlo(nast)})") if pary else ""


def _taki_sam(a: str, b: str) -> bool:
    from legal_cite import pdf_tj
    return pdf_tj.klucz_porownania(_sama_tresc(a)) == pdf_tj.klucz_porownania(_sama_tresc(b))


def _dotyka(p: dict) -> bool:
    """Czy nowelizacja mogła zmienić artykuł: wymienia go, uchyla albo zmienia całą ustawę;
    nowelizacja nieprzeczytana (wymienia=None) też — nie wiemy, że go nie zmienia."""
    return p["wymienia"] is not False or p["uchyla"] or p["calosciowa"]


async def _akt_ue_na_dzien(act: str, dzien: _dt.date) -> dict | str | None:
    """Akt UE z cytatu (kod ze słownika, numer, CELEX, traktat) sprawdzony pod kątem
    obowiązywania we wskazanym dniu; None, gdy to nie akt UE."""
    klucz = core._resolve(act, core.EU_ACTS)
    if klucz:
        info = core.EU_ACTS[klucz]
        meta = (await core._metadane_ue([info["celex"]])).get(info["celex"], {})
        return core._wynik_ue(info["celex"], meta, nazwa=info["name"], dzien=dzien)
    return await core._akt_ue_z_cytatu(act, dzien)


_ZDANIE_WEJSCIA = re.compile(r'(?:\bArt\.\s*\d+[a-z]*\.\s*(?:1\.\s*)?)?\b(?:Ustawa|Kodeks|Przepisy ustawy|Rozporządzenie|Zarządzenie|Uchwała)\b'
                             r'[^.;„”]{0,80}?\bwchodz\w+ w życie')
# koniec zdania: kropka przed nowym zdaniem, przypisem „1) Niniejsza…” albo końcem tekstu, ale nie „Dz. U.” ani „r. o”
_KONIEC_ZDANIA = re.compile(r'(?<!\bDz)(?<!\bU)(?<!\bz)\.(?=\s*$|\s+(?:[A-ZŁŚŻ]|\d+\)\s+[A-ZŁŚŻ]))')
_MAKS_CYTAT = 1200


# wyjątek z samych oznaczeń przepisów i terminów; „w zakresie…”, „od art. 3 do art. 8”, „rozdziału 2” wymagają lektury
_ZWYKLY_WYJATEK = re.compile(
    r'(?i)(?:\s+|[,;:.–-]|\d+[a-z]{0,3}(?![\w])\)?|[⁰¹²³⁴⁵⁶⁷⁸⁹]+|z wyjątkiem|przepis(?:u|ów)(?=\s+art\.)|art\.|ust\.|pkt|lit\.|§|tiret|zdani[ea]|[a-z](?![\w])'
    r'|oraz|a także|któr[yae]|wchodz\w+ w życie|z dniem|z upływem|po upływie|pierwszego dnia|(?:od|do) dnia|ogłoszenia(?: ustawy)?|następując\w+ po (?:dniu|upływie)'
    r'|uzyskania przez Rzeczpospolitą Polską członkostwa w Unii Europejskiej|dwóch|trzech|czterech|pięciu|sześciu|dziewięciu|dwunastu'
    r'|dni|tygodni|miesi[ąę]c\w*|roku|lat|r\.|stycznia|lutego|marca|kwietnia|maja|czerwca|lipca|sierpnia|września|października|listopada|grudnia)*')


def _przepis_koncowy(tekst: str) -> dict | None:
    """Zdanie o wejściu aktu w życie (ostatnie w akcie), razem z wyjątkami; None, gdy go nie rozpoznano.
    `terminy`: część zdania po „wchodzi w życie”; `pelny`: zdanie składa się z samych oznaczeń przepisów i terminów,
    a w akcie nie ma innego „wchodzi w życie”; `wsteczna`: gdziekolwiek w akcie jest „z mocą od”; `artykul`: jego numer."""
    plaski = _tekst_plaski(tekst)
    trafienia = list(_ZDANIE_WEJSCIA.finditer(plaski))
    if not trafienia:
        return None
    m = trafienia[-1]
    koniec = _KONIEC_ZDANIA.search(plaski, m.end())
    kon = koniec.end() if koniec else len(plaski)
    zdanie, terminy = plaski[m.start():kon].strip(), plaski[m.end():kon]
    numery = re.findall(r'\bArt\.\s*(\d+[a-z]*)\.', plaski[:m.end()])
    inne = re.search(r'(?i)\b(?:wchodz|wejd|wesz)\w+ w życie', plaski[:m.start()] + " " + plaski[kon:])
    return {"cytat": zdanie if len(zdanie) <= _MAKS_CYTAT else zdanie[:_MAKS_CYTAT].rstrip() + " …", "terminy": terminy,
            # wyjątki od terminu zasadniczego i dalsze zdania przepisu końcowego
            "wyjatki": (re.split(r'(?i)wyjątk\w*', terminy, maxsplit=1) + [""])[1] + " " + plaski[kon:kon + 1500],
            "pelny": bool(koniec and not inne and _ZWYKLY_WYJATEK.fullmatch(terminy)),
            "wsteczna": bool(re.search(r'(?i)\bz mocą (?:od|obowiązując|wsteczn)', plaski)),
            "artykul": numery[-1] if numery else None}


async def _zmiany_przepisu_koncowego(c: httpx.AsyncClient, meta: dict, numer: str, wejscie: _dt.date) -> list[str]:
    """Nowelizacje sprzed wejścia aktu w życie, które zmieniły (albo mogły zmienić) przepis o wejściu w życie:
    art. 93 ustawy o dowodach osobistych zmieniano trzykrotnie, zanim zaczęła obowiązywać."""
    bez_daty: list[dict] = []
    lista = await _nowelizacje(c, meta, _dt.date.min, _dt.date.max, numer, sprawdzaj=True, ogloszone_do=wejscie, bez_daty=bez_daty)
    return [_adres(p["id"]) for p in lista + bez_daty if _dotyka(p)]


_MIESIACE = ("stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września",
             "października", "listopada", "grudnia")
_SLOWNIE = {"jednego": 1, "dwóch": 2, "trzech": 3, "czterech": 4, "pięciu": 5, "sześciu": 6, "dziewięciu": 9, "dwunastu": 12}


def _termin(tekst: str, ogloszenie: _dt.date | None) -> _dt.date | None:
    """Data z początku tekstu po „wchodzi w życie”: „z dniem 1 stycznia 2023 r.”, „po upływie 6 miesięcy od dnia
    ogłoszenia”, „z dniem następującym po dniu ogłoszenia”; None, gdy nie da się jej obliczyć."""
    m = re.match(r'\s*(?:z dniem|od dnia)\s+(\d{1,2})\s+(\w+)\s+(\d{4})', tekst)
    if m:
        try:
            return _dt.date(int(m[3]), _MIESIACE.index(m[2]) + 1, int(m[1]))
        except ValueError:
            return None
    if not ogloszenie:
        return None
    if re.match(r'\s*z dniem uzyskania przez Rzeczpospolitą Polską członkostwa w Unii Europejskiej', tekst):
        return _dt.date(2004, 5, 1)
    m = re.match(r'\s*z dniem\s+(następującym po dniu\s+)?ogłoszenia(?!\s+(?!ustawy|z mocą|i |oraz )\w)', tekst)
    if m:
        return ogloszenie + _dt.timedelta(days=1 if m[1] else 0)
    m = re.match(r'\s*po upływie\s+(?:(\w+)\s+)?(dni|tygodni|miesi[ęą]c\w*|lat|roku)\s+od dnia\s+ogłoszenia', tekst)
    if not m:
        return None
    n = 1 if not m[1] else int(m[1]) if m[1].isdigit() else _SLOWNIE.get(m[1])
    if not n:
        return None
    if m[2] in ("dni", "tygodni"):
        return ogloszenie + _dt.timedelta(days=n * (7 if m[2] == "tygodni" else 1) + 1)
    mies = ogloszenie.month - 1 + n * (1 if m[2].startswith("mies") else 12)
    rok, mies = ogloszenie.year + mies // 12, mies % 12 + 1
    dzien = min(ogloszenie.day, 29 if mies == 2 and rok % 4 == 0 and (rok % 100 or rok % 400 == 0) else 28 if mies == 2
                else 30 if mies in (4, 6, 9, 11) else 31)      # termin upływa z końcem tego dnia
    return _dt.date(rok, mies, dzien) + _dt.timedelta(days=1)


def _w_rozdzialach(wyliczenie: str, rozdzial: str) -> bool:
    """Czy „3–5, 8 i 9” (po słowie „rozdziałów”) obejmuje rozdział."""
    if re.search(rf'(?<![\d\w]){re.escape(rozdzial)}(?![\d\w])', wyliczenie):
        return True
    rzymskie = {n: i for i, n in enumerate(("I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX "
                                            "XXI XXII XXIII XXIV XXV XXVI XXVII XXVIII XXIX XXX").split(), 1)}
    nr = rzymskie.get(rozdzial) or (int(rozdzial) if rozdzial.isdigit() else None)
    return nr is not None and any((rzymskie.get(a) or (int(a) if a.isdigit() else 999)) <= nr <= (rzymskie.get(b) or (int(b) if b.isdigit() else 0))
                                  for a, b in re.findall(r'(?<![\d\w])(\d+|[IVX]+)\s*[–-]\s*(\d+|[IVX]+)(?!\w)', wyliczenie))


def _osobne_terminy(material: str, art: str, rozdzial: str | None, ogloszenie: _dt.date | None) -> list[_dt.date | None]:
    """Terminy z przepisu końcowego dla artykułu albo jego rozdziału (None: termin, którego nie umiemy obliczyć).
    Wyjątek bez numerów artykułów („przepisów dotyczących rejestru”) też może obejmować artykuł."""
    out, poczatek, nadrzedny = [], 0, ""
    for m in re.finditer(r'(?i)\b(?:wchodz|wejd)\w+ w życie', material):
        czego, poczatek = material[poczatek:m.start()], m.end()
        punkt = re.split(r'[;.]\s+(?=\d+[a-z]*\)\s|Art\.|Przepis)', czego)[-1]    # bez końcówki poprzedniego terminu
        if re.search(r'(?i)\bart\.|rozdzia|przepis', punkt):
            nadrzedny = punkt
        else:       # „art. 55: a) pkt 1, który…, b) pkt 2, który…”: podpunkt dziedziczy artykuł
            punkt = nadrzedny + " " + punkt
        zakres = re.search(r'(?i)\bod art\.\s*(\d+)[a-z]*\s+do art\.\s*(\d+)', punkt)
        nr = re.match(r'\d+', art)
        rozdzialy = re.search(r'(?i)\brozdzia\w*\s', punkt)
        if (_wymienia(punkt, art) or (zakres and nr and int(zakres[1]) <= int(nr[0]) <= int(zakres[2]))
                or (rozdzialy and (not rozdzial or _w_rozdzialach(punkt[rozdzialy.end():], rozdzial)))
                or (not rozdzialy and "przepis" in punkt.lower() and "art." not in punkt)):
            out.append(_termin(material[m.end():], ogloszenie))
    if not out and _wymienia(re.split(r'\.\s+(?=[A-ZŁŚŻ]|\d+\))', material)[0], art) and re.search(r'z dniem|po upływie', material):
        out.append(None)        # „z wyjątkiem art. 5 — z dniem…”: wymieniony, a terminu nie rozpoznano
    return out


_koncowe: dict[str, tuple[dict | None, str]] = {}     # adres aktu → przepis końcowy (tekst ogłoszony się nie zmienia)


async def _pozniejszy_termin(c: httpx.AsyncClient, meta: dict, info: dict, ref: str, art: str,
                             dzien: _dt.date, wejscie: _dt.date) -> str | None:
    """Zastrzeżenie, gdy przepis końcowy ustawy odracza artykuł (albo jego część) poza wskazany dzień; inaczej None.
    Ustawa o zwalczaniu nieuczciwej konkurencji weszła w życie 8.12.1993, ale jej art. 28 dopiero 1.01.1995."""
    ident = f"{info['pub']}/{info['year']}/{info['pos']}"
    blisko = dzien < wejscie + _ODROCZENIE
    if ident not in _koncowe:
        try:
            tekst = await _tekst_nowelizacji(c, ident)
        except (httpx.HTTPError, OSError, subprocess.SubprocessError, ValueError) as e:
            logger.warning("przepis koncowy %s blad=%s", ident, type(e).__name__)
            tekst = None
        if tekst:       # nieudany odczyt nie trafia do pamięci
            k = _przepis_koncowy(tekst)
            # tekst potrzebny później tylko do ustalenia rozdziału artykułu
            _koncowe[ident] = k, tekst if k and "<" in tekst and re.search(r'(?i)rozdzia', k["wyjatki"]) else ""
            while len(_koncowe) > 200:
                _koncowe.pop(next(iter(_koncowe)))
    if ident not in _koncowe:
        return (f"nie udało się odczytać przepisu o wejściu ustawy w życie ({_adres(ident)}), a {ref} mógł mieć termin "
                f"późniejszy niż cała ustawa ({wejscie:%d.%m.%Y})") if blisko else None
    koncowy, tekst = _koncowe[ident]
    if not koncowy:
        return (f"w tekście aktu ({_adres(ident)}) nie rozpoznano przepisu o wejściu w życie (kodeksy wprowadza zwykle osobna "
                f"ustawa), a {ref} mógł mieć termin późniejszy niż cały akt ({wejscie:%d.%m.%Y})") if blisko else None
    struktura = _struktura(tekst, art) if tekst else None
    rozdzial = ((struktura or {}).get("chpt") or "").replace(" ", "") or None
    terminy = _osobne_terminy(koncowy["wyjatki"], art, rozdzial, _data(meta.get("promulgation")))
    if not terminy:
        return None
    zrodlo = f"Przepis końcowy ({_adres(ident)}): „{koncowy['cytat']}”"
    dalej = koncowy["wyjatki"][-1500:].strip()
    if not re.search(r'(?i)wyjątk', koncowy["terminy"]) and dalej:      # termin z osobnego zdania
        zrodlo += f" i dalej: „{dalej[:300]}…”"
    pozne = [d for d in terminy if d and d > dzien]
    if pozne:
        return f"wg przepisu o wejściu w życie {ref} albo jego część może obowiązywać dopiero od {max(pozne):%d.%m.%Y}. {zrodlo}"
    if None in terminy:
        return f"przepis o wejściu w życie ma dla {ref} albo jego części osobny termin, którego nie obliczono. {zrodlo}"
    znane = [d for d in terminy if d]
    if znane and max(znane) > wejscie and dzien < max(znane) + _ODROCZENIE and koncowy["artykul"]:
        zmiany = await _zmiany_przepisu_koncowego(c, meta, koncowy["artykul"], max(znane))
        if zmiany:
            return (f"{ref} albo jego część miał wejść w życie {max(znane):%d.%m.%Y}, ale przepis o wejściu w życie mógł zostać "
                    f"zmieniony ({', '.join(zmiany[:5])}). {zrodlo}")
    return None


async def _przed_wejsciem(c: httpx.AsyncClient, meta: dict, info: dict, nazwa: str, ref: str, art: str,
                          dzien: _dt.date, wejscie: _dt.date) -> str:
    """Odpowiedź na pytanie o dzień sprzed wejścia aktu w życie. ELI podaje termin zasadniczy, a pojedyncze przepisy
    bywają wcześniejsze (ustawa o KRS: całość 1.01.2001, art. 6 już 14 dni po ogłoszeniu w 1997 r.). Odmawiamy tylko
    wtedy, gdy przepis końcowy odczytano w całości i nie zmieniono go przed wejściem aktu w życie."""
    odmowa = (f"❌ {ref} {nazwa}: w dniu {dzien:%d.%m.%Y} jeszcze nie obowiązywał. Akt co do zasady wszedł w życie "
              f"{wejscie:%d.%m.%Y}.")
    wstep = (f"❌ {ref} {nazwa}, brzmienie na dzień {dzien:%d.%m.%Y}: nieustalone. Akt co do zasady wszedł w życie "
             f"{wejscie:%d.%m.%Y} (data z ELI), ")
    ogloszenie = _data(meta.get("promulgation"))
    ident = f"{info['pub']}/{info['year']}/{info['pos']}"
    try:
        tekst = await _tekst_nowelizacji(c, ident)
    except (httpx.HTTPError, OSError, subprocess.SubprocessError, ValueError) as e:
        logger.warning("przepis koncowy %s blad=%s", ident, type(e).__name__)
        tekst = None
    if not tekst:
        return (f"{wstep}ale nie udało się odczytać jego tekstu, więc nie wykluczam innego terminu dla {ref}. "
                "Sprawdź przepis końcowy w Dz.U.")
    koncowy = _przepis_koncowy(tekst)
    if not koncowy:
        return (f"{wstep}ale w jego tekście nie rozpoznano przepisu o wejściu w życie (kodeksy wprowadza zwykle osobna "
                f"ustawa), więc nie wykluczam innego terminu dla {ref}. Sprawdź przepisy wprowadzające.")
    if ogloszenie and dzien < ogloszenie and not koncowy["wsteczna"]:
        return f"{odmowa} Ogłoszono go {ogloszenie:%d.%m.%Y}."
    cytat = f"„{koncowy['cytat']}”"
    zmiany = await _zmiany_przepisu_koncowego(c, meta, koncowy["artykul"], wejscie) if koncowy["artykul"] else []
    if zmiany:
        return (f"{wstep}ale przepis o wejściu w życie mógł zostać zmieniony wcześniej ({', '.join(zmiany[:5])}"
                f"{' i inne' if len(zmiany) > 5 else ''}). Sprawdź te zmiany. Brzmienie pierwotne: {cytat}")
    struktura = _struktura(tekst, art) if "<" in tekst else None
    rozdzial = ((struktura or {}).get("chpt") or "").replace(" ", "")
    if _wymienia(koncowy["terminy"], art):
        return f"{wstep}ale przepis o wejściu w życie wymienia {ref}. Ustal termin z tego przepisu: {cytat}"
    if rozdzial and re.search(rf'(?i)rozdzia\w*\s+{re.escape(rozdzial)}(?![\d\w])', koncowy["terminy"]):
        return f"{wstep}ale przepis o wejściu w życie wymienia rozdział {rozdzial}, w którym jest {ref}. Ustal termin z tego przepisu: {cytat}"
    if koncowy["pelny"] and koncowy["artykul"] and not koncowy["wsteczna"]:
        return odmowa if "wyjątk" not in koncowy["terminy"] else f"{odmowa} Wyjątki nie wymieniają {ref}: {cytat}"
    return f"{wstep}ale nie udało się ustalić, czy {ref} nie miał innego terminu. Sprawdź przepisy końcowe, w tym: {cytat}"


async def verify_article_na_dzien(citation: str, na_dzien: str) -> str:
    dzien = _data(na_dzien)
    if not dzien:
        return f"❌ Nierozpoznana data: '{na_dzien}'. Użyj formatu RRRR-MM-DD, np. 2018-07-01."
    # Akty UE: wersja skonsolidowana obowiązująca w tym dniu (core._odpowiedz_eu)
    pelny = core.parse_citation(citation)
    if pelny:
        try:
            ue = await _akt_ue_na_dzien(pelny["act"], dzien)
        except httpx.HTTPError:
            return f"❌ Nie udało się ustalić aktu UE „{pelny['act']}” w CELLAR (Urząd Publikacji UE)"
        if isinstance(ue, str):
            return ue
        if ue:
            ref = f"art. {pelny['art']}" + (f" ust. {pelny['ustep']}" if pelny["ustep"] else "")
            return await core._odpowiedz_eu(ue, pelny["art"], pelny["ustep"], ref, dzien)
    # Na dzień zwracamy zawsze cały artykuł, więc jednostkę odcinamy przed
    # parsowaniem (parser nie zna jednostek z indeksem górnym: „§ 1¹”).
    jednostka = re.search(r'\s(?:ust\.|§+|pkt|lit\.)\s*\S+(?:\s(?:pkt|lit\.)\s*\S+)*', citation)
    parsed = core.parse_citation(citation[:jednostka.start()] + citation[jednostka.end():]
                                 if jednostka else citation)
    if not parsed:
        return (f"❌ Nierozpoznany format: '{citation}'\nUżyj: 'art. N [ust. M] KOD' — np. "
                f"'art. 118 KC'.\nLista kodów: list_acts().")
    act, art = parsed["act"], parsed["art"]
    ustep = jednostka.group().strip() if jednostka else None
    pl_key = core._resolve(act, core.PL_ACTS)
    if pl_key:
        info = core.PL_ACTS[pl_key]
    else:
        try:
            info = await core._akt_z_adresu(act)
            if info is None:
                info = await core._rozporzadzenie_z_tytulu(act)
            if info is None:
                info = await core._akt_z_tytulu(act)
        except (httpx.HTTPError, core.AwariaMetadanych):
            return f"❌ Nie udało się pobrać metadanych aktu {act} z api.sejm.gov.pl"
        if isinstance(info, str):
            return info
        if not info:
            known = ", ".join(core.PL_ACTS)
            return (f"❌ Nieznany kod aktu: '{act}'\nObsługiwane: {known}\n"
                    f"Dowolną ustawę można wskazać adresem Dz.U., np. 'art. 5 Dz.U. 2024 poz. 1061'.")
    if info.get("tekst_u"):
        return (f"❌ Brzmienie na dzień nie jest dostępne dla {info['name']} — narzędzie podaje "
                f"tylko aktualny tekst ujednolicony (bez dat zmian w tekście).")
    ref = f"art. {art}"
    nazwa = info["name"]
    naglowek_dnia = f"brzmienie na dzień {dzien:%d.%m.%Y}"
    uwaga_jedn = (f"\n(zapytano o {ref} {ustep} — podaję cały artykuł; wskaż jednostkę z treści)"
                  if ustep else "")

    async with httpx.AsyncClient(follow_redirects=True, timeout=60, headers=core._HEADERS) as c:
        try:
            meta, teksty = await _teksty(c, info)
        except (httpx.HTTPError, ValueError) as e:
            powod = e if isinstance(e, core.AwariaMetadanych) else type(e).__name__
            return f"❌ Nie udało się pobrać metadanych {nazwa} z api.sejm.gov.pl ({powod})"
        wejscie = _data(meta.get("entryIntoForce"))
        if wejscie and dzien < wejscie:
            return await _przed_wejsciem(c, meta, info, nazwa, ref, art, dzien, wejscie)
        odroczony = await _pozniejszy_termin(c, meta, info, ref, art, dzien, wejscie) if wejscie else None
        # akt wykonawczy po uchyleniu ustawy upoważniającej: ELI nadal podaje „obowiązujący” (#20)
        podstawa = await core._stan_podstawy(c, meta) or {}
        if podstawa.get("stan") == "uchylona" and all(not d or (_data(d) or dzien) <= dzien for _, d in podstawa["akty"]):
            odroczony = core._opis_uchylonej_podstawy(podstawa["akty"]) + "."
        elif podstawa.get("stan") == "nieznana":
            odroczony = odroczony or "nie udało się sprawdzić, czy w tym dniu obowiązywała podstawa prawna tego aktu."
        przed = [w for w in teksty if w["data"] and w["data"] <= dzien]
        po = [w for w in teksty if w["data"] and w["data"] > dzien]
        # najbliższy czytelny tekst przed dniem
        baza = stan_b = tekst_b = None
        for wpis in reversed(przed):
            stan_b, tekst_b = await _artykul(c, info, wpis, art, dzien)
            if stan_b != "blad":
                baza = wpis
                break
        nast = stan_n = tekst_n = None
        for wpis in po:
            stan_n, tekst_n = await _artykul(c, info, wpis, art, dzien)
            if stan_n != "blad":
                nast = wpis
                break
        # Bez tekstu sprzed dnia (ELI go nie ma albo chwilowo nie oddaje) zostaje kolejny: albo ustala brzmienie
        # razem z nowelizacjami po dniu, albo jest pokazany jako nieustalony.
        powod_braku = (f"nie udało się odczytać tekstu sprzed tego dnia ({tekst_b})" if przed else
                       "w API ELI nie ma czytelnego tekstu sprzed tego dnia")
        if baza is None and (nast is None or stan_n != "ok"):
            return f"❌ {ref} {nazwa}, {naglowek_dnia}: {powod_braku}, więc brzmienia nie ustalam."
        if baza is None and not wejscie:
            return (f"❌ {ref} {nazwa}, {naglowek_dnia}: {powod_braku}, a ELI nie podaje daty wejścia ustawy w życie, "
                    "więc brzmienia nie ustalam.")
        poczatek = baza["data"] if baza else dzien - _ODROCZENIE

        dzis = _dt.date.today()
        przyszly = dzien > dzis
        okno_do = nast["data"] if nast else dzien
        struktura = _struktura(_html_tj.get(baza["id"], ""), art) if baza and baza["html"] else None
        if struktura is None and stan_b != "ok" and nast and nast["html"]:   # artykuł dodany później albo brak bazy
            struktura = _struktura(_html_tj.get(nast["id"], ""), art)
        rozdzial = ((struktura or {}).get("chpt") or "").replace(" ", "") or None
        bez_daty: list[dict] = []
        lista = await _nowelizacje(c, meta, poczatek, max(okno_do, dzien), art, sprawdzaj=True,
                                   rozdzial=rozdzial, bez_daty=bez_daty, struktura=struktura, dzien=dzien)
        # na dziś i na przyszłość: zmiany już ogłoszone, które wejdą w życie później
        zapowiedzi = (await _nowelizacje(c, meta, max(okno_do, dzien), _dt.date.max, art, sprawdzaj=True,
                                         rozdzial=rozdzial, struktura=struktura) if dzien >= dzis else [])
        # Kolejny t.j. może drukować z wyprzedzeniem zmiany ogłoszone przed nim, a wchodzące
        # w życie po nim (k.p.c. art. 560²–560¹² w t.j. z 07.08.2020, Dz.U. 2020 poz. 956 od 30.11.2020)
        wyprzedzone = []
        if nast and not zapowiedzi:
            wyprzedzone = await _nowelizacje(c, meta, okno_do, _dt.date.max, art, sprawdzaj=True,
                                             rozdzial=rozdzial, ogloszone_do=nast["data"], struktura=struktura)
            wyprzedzone = [p for p in wyprzedzone if p["ogloszenie"] and _dotyka(p)]
            zapowiedzi = wyprzedzone
    zapowiedziane_uchylenie = next((p for p in zapowiedzi if p["uchyla"]), None)
    termin_zapowiedzi = bool(zapowiedziane_uchylenie and (
        zapowiedziane_uchylenie["jeden_termin"] or zapowiedziane_uchylenie["uchyla_najpozniej"] == zapowiedziane_uchylenie["data"]))
    do_dnia = [p for p in lista if p["data"] <= dzien]
    po_dniu = [p for p in lista if p["data"] > dzien] + wyprzedzone
    niedawne = [p for p in do_dnia if p["data"] > dzien - _ODROCZENIE]
    niepelne = baza is None or len(lista) + len(bez_daty) > _MAKS_OKRES    # nie wszystkie nowelizacje przeczytane

    # Daty zmian artykułu z przypisów kolejnego tekstu. Późniejsze niż ten tekst dotyczą brzmień drukowanych z
    # wyprzedzeniem, które wybiera już `_artykul`.
    rozne = bool(baza and nast and not (stan_b == stan_n == "ok" and _taki_sam(tekst_b, tekst_n)))
    z_przypisow = _daty_zmian(nast, art) if nast and stan_n == "ok" else []
    zmiany = sorted({d for d in z_przypisow if d and (baza is None or d > baza["data"]) and d <= nast["data"]})
    # termin zmiany znany: z przypisu albo dlatego, że każda możliwa nowelizacja weszła w życie jednego dnia
    termin_znany = ((bool(zmiany) and None not in z_przypisow)
                    or not any(_dotyka(p) and not p["jeden_termin"] for p in do_dnia))

    # Nowelizacje bez daty w wykazie ELI (np. wejście warunkowe), które mogły dotknąć artykułu: nie wiemy, po
    # której stronie dnia weszły w życie. Ogłoszone do tego dnia podważają każde ustalenie; ogłoszone później
    # mogły zmienić tylko kolejny tekst jednolity, więc podważają ustalenie oparte na nim.
    bez_daty_dotyka = [p for p in bez_daty if _dotyka(p)]

    def _do_pokazania(wpis: dict, tekst: str | None) -> str:
        """Treść z indeksami górnymi ze źródła („§ 1¹.”); porównania brzmień działają na tekście bez nich."""
        if not tekst or not wpis["html"]:
            return tekst or ""
        token = core._NA_DZIEN.set(dzien)
        try:
            return core._z_indeksami(f"{core._klucz_pl(info)}@{wpis['id']}@{dzien}", _html_tj.get(wpis["id"]), art, tekst)
        finally:
            core._NA_DZIEN.reset(token)

    def _drugie_brzmienie(ktory: str, wpis: dict, stan: str, tekst: str | None) -> str:
        tresc = {"ok": _do_pokazania(wpis, tekst) if stan == "ok" else None, "brak": f"(w tym tekście nie ma {ref})",
                 "nie_obowiazuje": "(artykuł wydrukowany z wyprzedzeniem)"}.get(stan, f"({tekst})")
        return f"\n\nBrzmienie w {ktory} tekście ({_zrodlo(wpis)}):\n{tresc}"

    def wynik(ustalenie: str, kod: str, wpis: dict, stan: str, tekst: str | None, dodatek: str = "",
              wokol_dnia: bool = False) -> str:
        sporne = ([d for d in zmiany if d > dzien] if wpis is nast else
                  [d for d in zmiany if d <= dzien] if wpis is baza and rozne else
                  # to samo brzmienie, ale przed dniem możliwa inna zmiana, a przypis mówi o zmianie po nim: A → B → A
                  [d for d in zmiany if d > dzien] if wpis is baza and any(_dotyka(p) for p in do_dnia) else [])
        # także „artykuł nie istniał”: dodany wcześniej, niż wynika z wykazu (stan „brak” w poprzednim tekście)
        if sporne and kod not in ("nieustalone", "ustalone_uchylony"):
            ustalenie = (f"nieustalone — wg przypisów kolejnego tekstu ({_zrodlo(nast)}) {ref} zmieniono z dniem "
                         f"{', '.join(f'{d:%d.%m.%Y}' for d in sporne)}, "
                         + ("po dniu, o który pytasz, więc jego brzmienie mogło wtedy jeszcze nie obowiązywać."
                            if sporne[0] > dzien else
                            "nie później niż w dniu, o który pytasz, więc brzmienie sprzed zmiany mogło już nie obowiązywać.")
                         + " Wykaz ELI podaje jedną datę dla całej nowelizacji, a jej przepisy mogą mieć różne terminy.")
            kod = "nieustalone"
            if baza:
                dodatek = (_drugie_brzmienie("poprzednim", baza, stan_b, tekst_b) if wpis is nast
                           else _drugie_brzmienie("kolejnym", nast, stan_n, tekst_n))
        if odroczony and stan == "ok" and kod not in ("nieustalone", "ustalone_uchylony"):
            ustalenie, kod = f"nieustalone — {odroczony}", "nieustalone"
            if rozne:
                dodatek = (_drugie_brzmienie("poprzednim", baza, stan_b, tekst_b) if wpis is nast
                           else _drugie_brzmienie("kolejnym", nast, stan_n, tekst_n))
        z_kolejnego = wpis is nast or "kolejny" in kod or kod == "potwierdzone_brak_artykulu"
        niepewne = [p for p in bez_daty_dotyka
                    if z_kolejnego or p["ogloszenie"] is None or p["ogloszenie"] <= dzien]
        if niepewne and kod != "nieustalone":
            ustalenie = (f"nieustalone — zmiany z nowelizacji: {', '.join(_adres(p['id']) for p in niepewne)} mogą "
                         f"dotyczyć {ref}, a wykaz ELI nie podaje daty ich wejścia w życie. "
                         f"Przy pominięciu tych zmian: {ustalenie}")
            kod = "nieustalone"
            if rozne:
                dodatek = (_drugie_brzmienie("poprzednim", baza, stan_b, tekst_b) if wpis is nast
                           else _drugie_brzmienie("kolejnym", nast, stan_n, tekst_n))
        elif niepewne:
            ustalenie += (f" Zmiany bez daty wejścia w życie w wykazie ELI, które mogą dotyczyć {ref}: "
                          f"{', '.join(_adres(p['id']) for p in niepewne)}.")
        # o stanie w danym dniu mówimy wprost tylko przy ustaleniu, nie przy „nieustalone”
        pewne = kod != "nieustalone"
        if stan == "brak":
            tresc = f"W tym tekście nie ma {ref}" + (
                f" — w dniu {dzien:%d.%m.%Y} artykuł nie istniał." if pewne else ".")
            if stan_n != "ok":      # kolejny tekst nie potwierdził artykułu: możliwy zgubiony indeks górny (3851)
                tresc += core._wskazowka_indeksu(art)
        elif stan == "nie_obowiazuje":
            tresc = (f"Tekst drukuje {ref} z wyprzedzeniem"
                     + (f" (wchodzi w życie {tekst})" if tekst else "")
                     + (f" — w dniu {dzien:%d.%m.%Y} jeszcze nie obowiązywał." if pewne else "."))
        elif stan == "niejednoznaczne":
            tresc = f"Tekst drukuje kilka brzmień i z odnośników nie da się ustalić, które obowiązywało ({tekst})."
        else:
            tresc = _do_pokazania(wpis, tekst)
        znak = "📜" if wpis["html"] else "📄"
        nowele = _opis_nowelizacji(niedawne + [p for p in lista if p["data"] > dzien] if wokol_dnia else lista,
                                   art, rozdzial)
        wykaz_od = max(poczatek, dzien - _ODROCZENIE) if wokol_dnia else poczatek
        return (f"{znak} **{nazwa}**, {ref} — {naglowek_dnia}{uwaga_jedn}\n"
                f"(źródło: api.sejm.gov.pl, {_zrodlo(wpis)})\n"
                f"Ustalenie: {ustalenie}"
                + ("\nUwaga: data jest w przyszłości — brzmienie wg zmian już ogłoszonych." if przyszly else "")
                + f"\n\n{tresc}{dodatek}"
                + (f"\n\nNowelizacje ustawy wchodzące w życie od {wykaz_od:%d.%m.%Y} do "
                   f"{max(okno_do, dzien):%d.%m.%Y} (wg wykazu API ELI):\n{nowele}" if nowele else "")
                + (f"\n\nOgłoszone zmiany wchodzące w życie po {max(okno_do, dzien):%d.%m.%Y}:\n"
                   f"{_opis_nowelizacji(zapowiedzi, art, rozdzial)}" if zapowiedzi else "")
                + (f"\n\n⚠ {_adres(zapowiedziane_uchylenie['id'])} uchyla {ref} z dniem "
                   f"{zapowiedziane_uchylenie['data']:%d.%m.%Y}"
                   + ("." if termin_zapowiedzi else " (data nowelizacji w wykazie ELI; uchylenie może mieć inny termin).")
                   if zapowiedziane_uchylenie else "")
                + f"\n\n[dla modelu] na_dzien={dzien.isoformat()}; ustalenie={kod}; "
                + (f"uchylenie_od={zapowiedziane_uchylenie['data'].isoformat()}; " if termin_zapowiedzi else "")
                # bez brzmienia nie ma czego cytować: gotowy cytat przy art. 9999 k.c. wyglądał jak potwierdzenie
                + (f"nie_cytuj=tak (ten tekst nie daje brzmienia {ref} na ten dzień)" if stan != "ok" else
                   f"cytuj_jako=„{ref} {nazwa} w brzmieniu sprzed uchylenia, {_zrodlo(wpis)}” "
                   f"(w dniu {dzien:%d.%m.%Y} artykuł nie obowiązuje)"
                   if kod == "ustalone_uchylony" else
                   f"cytuj_jako=„{ref} {nazwa} w brzmieniu na dzień {dzien:%d.%m.%Y}, {_zrodlo(wpis)}”"
                   if pewne else
                   # nieustalone: brzmienie konkretnego tekstu jednolitego, nie przypisane dniowi
                   f"cytuj_jako=„{ref} {nazwa}, {_zrodlo(wpis)}” (brzmienie tego tekstu; nie "
                   f"ustalono, czy obowiązywało w dniu {dzien:%d.%m.%Y})"))

    if baza and not do_dnia:
        return wynik(f"potwierdzone — od daty tego tekstu ({baza['data']:%d.%m.%Y}) do "
                     f"{dzien:%d.%m.%Y} nie weszła w życie żadna nowelizacja ustawy.",
                     "potwierdzone_brak_nowelizacji", baza, stan_b, tekst_b)
    # To samo brzmienie w obu tekstach potwierdza dzień tylko wtedy, gdy nie było możliwe
    # A → B → A: zmiana przed dniem cofnięta po nim. Wystarczy, że po jednej stronie dnia
    # żadna nowelizacja z okresu nie mogła dotknąć artykułu (Astra, STARE-PILNE z 1.12).
    if (nast and stan_b == stan_n == "ok" and _taki_sam(tekst_b, tekst_n)
            and (not any(_dotyka(p) for p in do_dnia) or not any(_dotyka(p) for p in po_dniu))):
        return wynik(f"potwierdzone — artykuł brzmi tak samo w tym tekście i w kolejnym "
                     f"({_zrodlo(nast)}), a po jednej stronie tego dnia w żadnej nowelizacji z okresu "
                     "nie rozpoznano zmiany tego artykułu (treść przeczytana; rozpoznanie wzmianek "
                     "o artykule jest heurystyczne).",
                     "potwierdzone_identyczne_w_kolejnym_tj", baza, stan_b, tekst_b,
                     _pisownia_w_kolejnym(tekst_b, tekst_n, nast))
    if (nast and stan_b == stan_n and stan_b in ("brak", "nie_obowiazuje")
            and (not any(_dotyka(p) for p in do_dnia) or not any(_dotyka(p) for p in po_dniu))):
        return wynik(f"potwierdzone — artykułu nie ma ani w tym tekście, ani w kolejnym "
                     f"({_zrodlo(nast)}).", "potwierdzone_brak_artykulu", baza, stan_b, tekst_b)
    # Kolejny t.j. drukujący kilka brzmień (np. tylko przyszłe, z nowelizacji ogłoszonej przed nim)
    # nie potwierdza niczego — k.c. art. 385⁵ na 30.06.2023 wychodził „potwierdzone” bez tekstu.
    if baza and nast and not po_dniu and stan_n != "niejednoznaczne":
        if not termin_znany:
            return wynik(f"ustalone z treści nowelizacji (nie potwierdzone) — wg wykazu ELI wszystkie nowelizacje z "
                         f"okresu między tekstami jednolitymi weszły w życie najpóźniej {dzien:%d.%m.%Y}, więc podaję "
                         f"brzmienie z kolejnego tekstu. Nie ustalono jednak, czy przepis zmieniający {ref} nie miał "
                         "późniejszego terminu — sprawdź przepis końcowy nowelizacji.",
                         "ustalone_z_tresci_nowelizacji", nast, stan_n, tekst_n)
        return wynik(f"potwierdzone — wszystkie nowelizacje z okresu między tekstami jednolitymi "
                     f"weszły w życie najpóźniej {dzien:%d.%m.%Y}, a kolejny tekst je uwzględnia.",
                     "potwierdzone_kolejny_tj", nast, stan_n, tekst_n)

    # Rozstrzyga ostatnie uchylenie przed dniem i tylko wtedy, gdy po nim (albo tego samego dnia) żadna
    # nowelizacja nie mogła artykułu dodać ponownie: „uchylenie → ponowne dodanie” to nie „nie obowiązuje”.
    # Dotyczy to też tej samej nowelizacji, gdy zawiera nowe brzmienie artykułu (kolejności nie znamy).
    uchylenie = next((p for p in reversed(do_dnia) if p["uchyla"]), None)
    if uchylenie and (uchylenie["nowe_brzmienie"]
                      or any(_dotyka(p) for p in do_dnia
                             if p is not uchylenie and p["data"] >= uchylenie["data"])):
        uchylenie = None
    if baza and uchylenie and not uchylenie["jeden_termin"]:
        # Data z przypisu kolejnego tekstu jest pewniejsza niż przepis końcowy. Samo „(uchylony)” w tekście sprzed tego
        # dnia nie wystarcza: k.s.h. (Dz.U. 2019 poz. 1798) drukowano z uchyleniami, które dopiero miały wejść w życie.
        najpozniej = uchylenie["uchyla_najpozniej"]
        if (z_przypisow and None not in z_przypisow
                and (max(z_przypisow) > dzien or _UCHYLONY_RE.fullmatch(_sama_tresc(tekst_n)))):
            najpozniej = max(z_przypisow)
        if najpozniej is None or najpozniej > dzien:
            return wynik(f"nieustalone — {_adres(uchylenie['id'])} uchyla {ref}"
                         + (f" (uchyla rozdział {rozdzial})" if rozdzial else "")
                         + f". Wykaz ELI podaje dla tej nowelizacji datę {uchylenie['data']:%d.%m.%Y}, ale nie potwierdzono, że "
                         "obejmuje ona także to uchylenie"
                         + (f": mogło wejść w życie dopiero {najpozniej:%d.%m.%Y}" if najpozniej else "")
                         + ". Poniżej brzmienie z tekstu przed tym dniem; sprawdź przepis końcowy nowelizacji.",
                         "nieustalone", baza, stan_b, tekst_b)
        uchylenie = {**uchylenie, "uchyla_najpozniej": najpozniej}
    if baza and uchylenie:
        return wynik(f"ustalone z treści nowelizacji — {_adres(uchylenie['id'])}, która weszła w życie "
                     f"{uchylenie['data']:%d.%m.%Y}, uchyla {ref}"
                     + (f" (uchyla rozdział {rozdzial})" if rozdzial else "")
                     + ("" if uchylenie["jeden_termin"] else f" najpóźniej z dniem {uchylenie['uchyla_najpozniej']:%d.%m.%Y}")
                     + f", więc w dniu {dzien:%d.%m.%Y} artykuł nie obowiązuje. Poniżej brzmienie sprzed "
                     "uchylenia.", "ustalone_uchylony", baza, stan_b, tekst_b)

    wymieniajace = [p for p in lista + wyprzedzone if p["wymienia"]]
    ostatnia = wymieniajace[-1] if wymieniajace else None
    # Całe nowe brzmienie przed dniem i to samo w kolejnym tekście: nowelizacje nieprzeczytane
    # (wymienia=None) też mogły zmienić artykuł między nimi — potwierdzamy tylko, gdy od
    # wejścia nowego brzmienia do dnia ALBO od dnia do kolejnego tekstu żadna nie mogła go
    # dotknąć (Astra 6.12: inaczej A → B → A z nowelami nieprzeczytanymi przechodziło).
    pozniej = [p for p in lista + wyprzedzone
               if ostatnia and p is not ostatnia and p["data"] >= ostatnia["data"]]
    if (nast and stan_n == "ok" and ostatnia and all(p["data"] <= dzien for p in wymieniajace)
            and (ostatnia["jeden_termin"] or (bool(zmiany) and None not in z_przypisow))
            and ostatnia["nowe_brzmienie"] and _taki_sam(ostatnia["nowe_brzmienie"], tekst_n)
            and (not any(_dotyka(p) for p in pozniej if p["data"] <= dzien)
                 or not any(_dotyka(p) for p in pozniej if p["data"] > dzien))):
        return wynik(f"potwierdzone — {_adres(ostatnia['id'])} (w życie {ostatnia['data']:%d.%m.%Y}, przed tym "
                     f"dniem) nadała {ref} całe nowe brzmienie, a kolejny tekst ({_zrodlo(nast)}) ma to samo "
                     "brzmienie, a po jednej stronie tego dnia w żadnej późniejszej nowelizacji nie "
                     "rozpoznano zmiany tego artykułu (rozpoznanie jest heurystyczne).",
                     "potwierdzone_brzmieniem_z_nowelizacji", nast, stan_n, tekst_n)
    # „Ustalone z treści nowelizacji” też nie może pomijać nowelizacji nieprzeczytanych: brzmienie
    # z kolejnego tekstu tylko gdy po dniu nic nie mogło artykułu zmienić (cofnąć), brzmienie
    # sprzed dnia tylko gdy przed dniem nic nie mogło go zmienić (Astra 6.12, runda 2).
    if (nast and stan_n != "niejednoznaczne" and wymieniajace and all(p["data"] <= dzien for p in wymieniajace)
            and not any(_dotyka(p) for p in po_dniu) and not niepelne):
        return wynik("ustalone z treści nowelizacji (nie potwierdzone) — nowelizacje wymieniające "
                     f"{ref} weszły w życie przed tym dniem, więc podaję brzmienie z kolejnego tekstu. "
                     "Zmiana mogła też dotknąć artykułu pośrednio — sprawdź wykaz poniżej.",
                     "ustalone_z_tresci_nowelizacji", nast, stan_n, tekst_n)
    if baza and wymieniajace and all(p["data"] > dzien for p in wymieniajace) and not any(_dotyka(p) for p in do_dnia):
        return wynik("ustalone z treści nowelizacji (nie potwierdzone) — nowelizacje wymieniające "
                     f"{ref} weszły w życie dopiero po tym dniu, więc podaję brzmienie sprzed nich. "
                     "Zmiana mogła też dotknąć artykułu pośrednio — sprawdź wykaz poniżej.",
                     "ustalone_z_tresci_nowelizacji", baza, stan_b, tekst_b)

    # Żadna przeczytana nowelizacja po dniu nie dotyka artykułu, a niedawne albo go nie dotykają, albo weszły w życie
    # w całości przed dniem (bez odroczonych przepisów): o brzmieniu wnioskujemy z kolejnego tekstu (art. 385¹ k.c.
    # na 1.01.2010 — t.j. w ELI są dopiero z Dz.U. 2014).
    # inne brzmienie niż w poprzednim tekście przy komplecie przeczytanych nowelizacji, z których żadna nie dotyka
    # artykułu, znaczy, że zmiany nie rozpoznano: wtedy nie wiadomo, po której stronie dnia nastąpiła
    if (nast and stan_n == "ok" and (baza is None or niepelne or any(_dotyka(p) for p in do_dnia))
            and (po_dniu or baza is None) and not any(_dotyka(p) for p in po_dniu)
            and not any(_dotyka(p) and not p["jeden_termin"] for p in niedawne)
            and not any(_dotyka(p) and p["przeczytana"] and not p["jeden_termin"] for p in do_dnia)):
        return wynik(f"ustalone z treści nowelizacji (nie potwierdzone) — kolejny tekst to {_zrodlo(nast)}, a w żadnej "
                     f"z nowelizacji, które wg wykazu ELI weszły w życie po tym dniu ({len(po_dniu)}), nie rozpoznano zmiany {ref}; w nowelizacjach "
                     f"z ok. 3 lat przed nim ({len(niedawne)}) nie rozpoznano przepisu, który zmieniłby go później; starszych nie sprawdzano. Rozpoznanie jest heurystyczne, a "
                     "pisownia (np. „nie” łącznie albo rozdzielnie) może różnić się od ówczesnego druku.",
                     "ustalone_z_kolejnego_tj_i_nowelizacji", nast, stan_n, tekst_n, wokol_dnia=True)
    if baza is None:
        return wynik(f"nieustalone — {powod_braku}, a niedawne albo późniejsze nowelizacje mogły zmienić {ref} "
                     "(rozpoznano możliwą zmianę albo nie sprawdzono ich treści). Podaję tylko brzmienie z kolejnego "
                     "tekstu jednolitego; ustal, czy obowiązywało w tym dniu.",
                     "nieustalone", nast, stan_n, tekst_n, wokol_dnia=True)

    # Nie ma kolejnego t.j., ale każdą nowelizację z okresu przeczytaliśmy i żadna
    # nie dotyka artykułu (ani jego rozdziału, ani całej ustawy) — brzmienie bez zmian.
    if (not nast and lista
            and all(p["wymienia"] is False and not p["uchyla"] and not p["calosciowa"] for p in lista)):
        return wynik(f"ustalone z treści nowelizacji (nie potwierdzone kolejnym tekstem jednolitym) — "
                     f"żadna z nowelizacji z tego okresu ({len(lista)}) nie wymienia {ref}"
                     + (f" ani jego rozdziału {rozdzial}" if rozdzial else "")
                     + ", więc podaję brzmienie z tekstu przed tym dniem. Zmiana mogła dotknąć artykułu "
                     "pośrednio (definicje, przepisy przejściowe) — sprawdź wykaz poniżej.",
                     "ustalone_bez_zmian_z_tresci_nowelizacji", baza, stan_b, tekst_b)

    dodatek = _drugie_brzmienie("kolejnym", nast, stan_n, tekst_n) if nast else ""
    # To samo brzmienie przed i po nie ustala dnia, gdy po obu jego stronach są nowelizacje,
    # które mogły dotknąć artykułu: zmiana przed dniem mogła zostać cofnięta po nim (A → B → A).
    taki_sam = bool(nast and stan_b == stan_n == "ok" and _taki_sam(tekst_b, tekst_n))
    return wynik(f"nieustalone — między tym tekstem a {dzien:%d.%m.%Y} weszły w życie nowelizacje "
                 "ustawy" + (", a kolejny tekst jednolity ma to samo brzmienie, ale przed tym dniem i "
                             "po nim weszły w życie nowelizacje, które mogły dotknąć artykułu (rozpoznano "
                             "możliwą zmianę albo nie udało się sprawdzić ich treści) — zmiana mogła obowiązywać przejściowo"
                             if taki_sam else
                             ", a kolejny tekst jednolity ma inne brzmienie" if nast else
                             ", a nowszego tekstu jednolitego jeszcze nie ma")
                 + ". Podaję brzmienie z tekstu przed tym dniem"
                 + (" i z kolejnego" if nast else "") + "; ustal, która nowelizacja zmieniła artykuł.",
                 "nieustalone", baza, stan_b, tekst_b, dodatek)
