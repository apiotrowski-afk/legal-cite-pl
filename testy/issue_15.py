"""Issue #15 — bez sieci: CESU-8 i CRLF w warstwie pdftotext (Windows),
spis treści w aktach UE (XHTML). Dane syntetyczne odwzorowujące strukturę źródeł.

    python testy/issue_15.py
"""
import pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core, pdf_tj

# konsola Windows (cp1250) nie zapisze „→” ani znaków spoza BMP — bez przerwania testu
sys.stdout.reconfigure(errors="replace")

bledy = 0


def sprawdz(ok: bool, opis: str) -> None:
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


# 1. CESU-8: w przypadku z #15 pdftotext w Windows zapisał znaki spoza BMP jako osobne surogaty
with tempfile.TemporaryDirectory() as d:
    p = pathlib.Path(d) / "warstwa.txt"
    tekst = "suma 𝑛 elementów, wzór 𝑥 + 𝑦"
    cesu = "".join(
        c.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")
        if ord(c) < 0x10000 else
        "".join(chr(int.from_bytes(c.encode("utf-16-be")[i:i + 2], "big")) for i in (0, 2))
        for c in tekst).encode("utf-8", "surrogatepass")
    p.write_bytes(cesu)
    try:
        p.read_text(encoding="utf-8")
        sprawdz(False, "dane testowe CESU-8 łamią zwykły odczyt UTF-8")
    except UnicodeDecodeError:
        sprawdz(True, "dane testowe CESU-8 łamią zwykły odczyt UTF-8")
    sprawdz(pdf_tj._czytaj_utf8(p) == tekst, "odczyt CESU-8 scala pary surogatów")
    p.write_text(tekst, encoding="utf-8")
    sprawdz(pdf_tj._czytaj_utf8(p) == tekst, "zwykły UTF-8 bez zmian")
    p.write_bytes("[^1]: Treść przypisu.\r\n\r\n## Art. 2.\r\nwynagro-\r\ndzenie 𝑛".encode())
    sprawdz(pdf_tj._czytaj_utf8(p) == "[^1]: Treść przypisu.\n\n## Art. 2.\nwynagro-\ndzenie 𝑛",
            "CRLF → LF jak w read_text (UTF-8)")
    p.write_bytes(cesu + b"\r\nnast\xc4\x99pny\r")
    sprawdz(pdf_tj._czytaj_utf8(p) == tekst + "\nnastępny\n", "CRLF → LF także po scaleniu CESU-8")
    t = pdf_tj._tymczasowy(p)
    t2 = pdf_tj._tymczasowy(p)
    sprawdz(t.parent == p.parent and t != p and t != t2 and t.exists() and t2.exists(),
            "pliki tymczasowe obok celu, różne przy kolejnych wywołaniach")
    t.unlink(); t2.unlink()

    # awaria w trakcie zapisu: cache docelowy nienaruszony, bez pozostałych .tmp
    import subprocess, unittest.mock as mock
    pdf = pathlib.Path(d) / "akt.pdf"; pdf.write_bytes(b"%PDF-1.4")
    txt = pathlib.Path(d) / "akt.txt"
    def awaria(cmd, **kw):
        pathlib.Path(cmd[-1]).write_text("ucięty zapis", encoding="utf-8")
        raise subprocess.CalledProcessError(1, cmd)
    # bez GCS: test nie sięga do sieci także przy ustawionym LEGAL_CITE_GCS_BUCKET
    with mock.patch.object(pdf_tj, "GCS_BUCKET", None), \
         mock.patch.object(pdf_tj.shutil, "which", return_value="/usr/bin/pdftotext"), \
         mock.patch.object(pdf_tj.subprocess, "run", side_effect=awaria):
        try:
            pdf_tj._warstwa(pdf, txt)
            sprawdz(False, "awaria pdftotext zgłoszona")
        except subprocess.CalledProcessError:
            sprawdz(True, "awaria pdftotext zgłoszona")
    sprawdz(not txt.exists(), "po awarii pdftotext brak uciętego pliku warstwy")
    md = pathlib.Path(d) / "akt.md"
    import eli2md.pdf
    with mock.patch.object(pdf_tj, "GCS_BUCKET", None), \
         mock.patch.object(eli2md.pdf, "to_markdown", return_value="# Akt"), \
         mock.patch.object(eli2md.pdf, "convert", return_value=None), \
         mock.patch.object(pathlib.Path, "write_text", side_effect=OSError("dysk pełny")):
        try:
            pdf_tj._konwertuj(pdf, md)
            sprawdz(False, "awaria zapisu .md zgłoszona")
        except OSError:
            sprawdz(True, "awaria zapisu .md zgłoszona")
    sprawdz(not md.exists(), "po awarii zapisu brak uciętego pliku .md")
    sprawdz(not list(pathlib.Path(d).glob("*.tmp")), "pliki .tmp posprzątane po awariach")

# 2. Spis treści w akcie UE (2021/1060): XHTML CELLAR, ten sam nagłówek najpierw
# w spisie (akapity „title-toc”/„toc-item”), potem w treści (eli-subdivision art_N)
def poz(*kom):
    return "<tr>" + "".join(f'<td valign="top"><p class="toc-item">{k}</p></td>' for k in kom) + "</tr>"


def art(n, tytul, tresc):
    return (f'<div class="eli-subdivision" id="art_{n}"><p class="title-article-norm" id="x{n}">'
            f'Artykuł {n}</p><div class="eli-title" id="art_{n}.tit_1"><p class="stitle-article-norm">'
            f'{tytul}</p></div><div class="norm">{tresc}</div></div>')


XHTML = ('<html><body><p class="title-doc-first">Rozporządzenie ustanawia przepisy wspólne</p>'
         '<div class="eli-subdivision" id="enc_1"><table><tr><td colspan="2">'
         '<p class="title-toc" id="t1">SPIS TREŚCI</p></td></tr>'
         + poz("TYTUŁ I", "CELE") + poz("Artykuł 1", "Przedmiot")
         + poz("Artykuł 65", "Trwałość operacji") + poz("Artykuł 66", "(Uchylony)")
         + poz("Artykuł 67", "Odstępstwa od art. 9.") + poz("ZAŁĄCZNIK I", "WZÓR – ART. 1")
         + '</table></div><p class="ti-section-1">TYTUŁ I</p>'
         + art(1, "Przedmiot", "1. Rozporządzenie ustanawia zasady.")
         + art(65, "Trwałość operacji", "<span>1. </span>Państwo członkowskie zwraca wkład; "
               "<span>2. </span>Wkład podlega odzyskaniu.")
         + art(66, "(Uchylony)", "")
         + art(67, "Odstępstwa od art. 9.", "Stosuje się od dnia 1 stycznia 2021 r.")
         + '<p class="title-annex-1">ZAŁĄCZNIK I</p><p>Wzór</p></body></html>')
TEKST = core._strip_html(core._bez_spisu_eu(XHTML))
sprawdz("SPIS TREŚCI" not in TEKST and "Wzór" in TEKST, "spis usunięty, reszta tekstu zostaje")
sprawdz(TEKST.count("Artykuł 65") == 1, "nagłówek art. 65 raz — tylko w treści")
sprawdz((core.extract_eu_article(TEKST, "65", None) or "").startswith(
    "Artykuł 65 Trwałość operacji 1. Państwo"), "art. 65: treść, nie pozycja spisu")
sprawdz("odzyskaniu" in (core.extract_eu_article(TEKST, "65", "2") or ""), "art. 65 ust. 2 znaleziony")
sprawdz((core.extract_eu_article(TEKST, "1", None) or "").endswith("ustanawia zasady."), "art. 1: treść")
sprawdz((core.extract_eu_article(TEKST, "67", None) or "").endswith("1 stycznia 2021 r."),
        "tytuł z kropką i skrótem w spisie — treść art. 67")
BEZ_SPISU = art(4, "Zakres", "Część dochodów podlega zwrotowi.") + '<p>PROTOKÓŁ</p>' + art(4, "Zakres", "Inna.")
sprawdz(core._bez_spisu_eu(BEZ_SPISU) == BEZ_SPISU, "akt bez spisu — HTML bez zmian")
INNE_KLASY = ('<p class="toc">Artykuł 1 Spis innego formatu</p><p class="norm">toc-item</p>'
              '<p class="norm" data-class="toc-item">1. Treść przepisu.</p>'
              '<p class="not-toc-item">2. Treść przepisu.</p><p data-x=\'class="toc-item"\'>3. Treść.</p>')
sprawdz(core._bez_spisu_eu(INNE_KLASY) == INNE_KLASY,
        "inne klasy, „data-class”, „not-toc-item” i słowo „toc-item” w treści bez zmian")
for zachowany in ('<p class="toc-item&#160;norm">1. Treść przepisu.</p>',
                  '<p class="toc-item\u00a0norm">1. Treść przepisu.</p>',
                  '<p data-x=\'opis class="toc-item"\' class="norm">1. Treść przepisu.</p>',
                  '<p class="norm" title="a > b">1. Treść przepisu.</p>'):
    sprawdz(core._bez_spisu_eu(zachowany) == zachowany, f"akapit treści zachowany: {zachowany[:30]!r}…")
SAMOZAMK = '<p class="toc-item"/><p class="norm">1. Treść przepisu.</p>'
sprawdz(core._bez_spisu_eu(SAMOZAMK) == ' <p class="norm">1. Treść przepisu.</p>',
        "samozamykające <p class=\"toc-item\"/> nie zabiera następnego akapitu")
for spis in ('<p class="toc-item" title="a > b Artykuł 65 Opis techniczny"/>',
             '<p class="toc-item">Artykuł 65 Spis',
             '<table><tr><td><p class="toc-item">Artykuł 65 Spis</td></tr></table>',
             '<p class="toc-item"><span>x</span> Artykuł 65 <b>Spis</b><br>dalej</p>',
             '<div><p class="toc-item"><span>Artykuł</span> 65 Spis<span>a</span></div>',
             '<p class="toc-item">x<br></br>Artykuł 65 Trwałość operacji</p>',
             '<p class="toc-item"><span>x<br></br>y</span>Artykuł 65 Trwałość operacji</p>'):
    t15 = core._strip_html(core._bez_spisu_eu(spis + art(65, "Trwałość operacji", "1. Treść pełna.")))
    sprawdz(core.extract_eu_article(t15, "65", None) == "Artykuł 65 Trwałość operacji 1. Treść pełna.",
            f"spis usunięty (samozamknięcie z „>”, domyślne zamknięcie): {spis[:28]!r}…")
# niedomknięty lub zbłąkany znacznik w pozycji spisu: zamknięcie przodka (</td>, </div>)
# kończy akapit, sąsiednia treść zostaje
for spis, tresc in (
        ('<table><tr><td><p class="toc-item"><span>Spis</td><td>Treść przepisu</td></tr></table>',
         "Treść przepisu"),
        ('<div><p class="toc-item"><b><i>Spis</div><p class="norm">Treść przepisu</p>', "Treść przepisu"),
        ('<div><p class="toc-item">Spis</span></b>dalej</p>Treść przepisu</div>', "Treść przepisu"),
        ('<span><p class="toc-item"><span>Spis</span> dalej</p> Treść przepisu</span>', "Treść przepisu"),
        ('<table><tr><td><p class="toc-item">Spis dalej<td>Treść przepisu</table>', "Treść przepisu"),
        ('<ul><li><p class="toc-item">Spis dalej<li>Treść przepisu</ul>', "Treść przepisu")):
    t15 = core._strip_html(core._bez_spisu_eu(spis))
    sprawdz("Spis" not in t15 and "dalej" not in t15 and t15.strip() == tresc,
            f"spis usunięty, sąsiednia treść zostaje: {spis[:40]!r}…")
for wariant in ('<p title="a > b" class="toc-item">Artykuł 65 Trwałość operacji</p>',
                "<p class='toc-item'>Artykuł 65 Trwałość operacji</p>",
                '<p class = "toc-item">Artykuł 65 Trwałość operacji</p>',
                '<p id="a" CLASS="x  toc-item\ty">Artykuł 65 Trwałość operacji</p>'):
    t15 = core._strip_html(core._bez_spisu_eu(wariant + art(65, "Trwałość operacji", "1. Treść pełna.")))
    sprawdz(core.extract_eu_article(t15, "65", None) == "Artykuł 65 Trwałość operacji 1. Treść pełna.",
            f"spis usunięty także przy zapisie {wariant[:24]!r}…")

# 3. Spis treści w tekście pierwotnym (format „oj-”, CELEX 3…): nagłówek „SPIS TREŚCI”
# (oj-ti-tbl) i tabele tuż po nim, w tym samym bloku enc_1 co artykuły
def poz_oj(nr, tytul):
    return (f'<table width="100%"><col width="5%"/><tbody><tr><td valign="top">'
            f'<p class="oj-tbl-num">{nr}</p></td><td valign="top">{tytul}</td><td class="oj-normal"/>'
            f'</tr></tbody></table>')


def art_oj(n, tytul, tresc):
    return (f'<div class="eli-subdivision" id="art_{n}"><p class="oj-ti-art">Artykuł {n}</p>'
            f'<div class="eli-title"><p class="oj-sti-art">{tytul}</p></div><p class="oj-normal">{tresc}</p></div>')


SPIS_OJ = ('<p class="oj-ti-tbl" id="d1">SPIS TREŚCI</p> '
           + poz_oj("TYTUŁ I", "CELE") + poz_oj("Artykuł 1", "Przedmiot")
           + poz_oj("Artykuł 65", "Trwałość operacji") + poz_oj("ZAŁĄCZNIK I", "Wzór"))
OJ = ('<html><body><div class="eli-subdivision" id="enc_1">' + SPIS_OJ
      + ' <p class="oj-ti-grseq-1">TYTUŁ I</p>'
      + art_oj(1, "Przedmiot", "1. Rozporządzenie ustanawia zasady.")
      + art_oj(65, "Trwałość operacji", "1. Państwo członkowskie zwraca wkład.")
      + '</div><p class="oj-doc-ti">ZAŁĄCZNIK I</p><table><tr><td><p class="oj-tbl-num">1.</p></td>'
        '<td>Wiersz załącznika</td></tr></table></body></html>')
TEKST_OJ = core._strip_html(core._bez_spisu_eu(OJ))
sprawdz("SPIS TREŚCI" not in TEKST_OJ and TEKST_OJ.count("Artykuł 65") == 1,
        "tekst pierwotny: nagłówek i tabele spisu usunięte, art. 65 raz — w treści")
sprawdz((core.extract_eu_article(TEKST_OJ, "65", None) or "").startswith(
    "Artykuł 65 Trwałość operacji 1. Państwo"), "tekst pierwotny: art. 65 z treścią, nie pozycja spisu")
sprawdz("TYTUŁ I" in TEKST_OJ and "Wiersz załącznika" in TEKST_OJ and "1. Rozporządzenie" in TEKST_OJ,
        "tekst pierwotny: treść i tabela w załączniku zostają")
for opis, html in (
        ("nagłówek bez tabel", '<p class="oj-ti-tbl">SPIS TREŚCI</p><p>Artykuł 1 treść</p>'),
        ("tabela po innym nagłówku", '<p class="oj-ti-tbl">Tabela 1</p>' + poz_oj("Artykuł 1", "x")),
        ("tabela niedomknięta", '<p class="oj-ti-tbl">SPIS TREŚCI</p><table><tr><td>Artykuł 1 treść')):
    sprawdz(core._strip_html(core._bez_spisu_eu(html)) == core._strip_html(html),
            f"tekst pierwotny: {opis} — bez zmian")
GRANICE = ('<div><p class="oj-ti-tbl">Spis&#160;treści</p>' + poz_oj("Artykuł 1", "Spis")
           + ' Treść poza tabelą ' + poz_oj("Artykuł 2", "Druga tabela") + '</div>'
           + poz_oj("Artykuł 3", "Poza blokiem"))
t15 = core._strip_html(core._bez_spisu_eu(GRANICE))
sprawdz("Spis" not in t15 and "Treść poza tabelą" in t15 and "Druga tabela" in t15
        and "Poza blokiem" in t15,
        "tekst pierwotny: spis kończy tekst poza tabelą i koniec elementu nadrzędnego")
t15 = core._strip_html(core._bez_spisu_eu('<div><p class="oj-ti-tbl">SPIS TREŚCI</p>'
                                          + poz_oj("Artykuł 1", "Spis") + '<p>Artykuł 1 Treść.</p></div>'))
sprawdz(t15.strip() == "Artykuł 1 Treść.", "tekst pierwotny: spis kończy pierwszy element inny niż tabela")
# nagłówek bez „</p>” (HTML domyka akapit przed <div> albo <p>): spis kończy się na nim
for nast in ('<div><p>Artykuł 1 Treść przepisu.</p></div>', '<p>Artykuł 1 Treść przepisu.</p>'):
    html = ('<p class="oj-ti-tbl">SPIS TREŚCI' + nast
            + '<table><tr><td>Tabela normatywna</td></tr></table><p>Artykuł 2 Inny przepis.</p>')
    t15 = core._strip_html(core._bez_spisu_eu(html))
    sprawdz("Treść przepisu" in t15 and "Tabela normatywna" in t15 and "Inny przepis" in t15,
            f"tekst pierwotny: nagłówek bez </p>, potem {nast[:5]!r} — treść zostaje")
# encje odstępu przed pierwszą tabelą i między tabelami nie kończą spisu
for odstep in (" ", "\u00a0", "&nbsp;", "&#160;", "&#xA0;"):
    html = ('<div><p class="oj-ti-tbl">SPIS TREŚCI</p>' + odstep + poz_oj("Artykuł 65", "Trwałość")
            + odstep + poz_oj("Artykuł 66", "Inny") + '</div>' + art_oj(65, "Trwałość", "1. Treść pełna."))
    t15 = core._strip_html(core._bez_spisu_eu(html))
    sprawdz(t15.count("Artykuł 65") == 1 and "Artykuł 66" not in t15,
            f"tekst pierwotny: odstęp {odstep!r} przed i między tabelami — spis usunięty")

print(f"\n{'OK' if not bledy else f'BŁĘDY: {bledy}'}")
sys.exit(1 if bledy else 0)
