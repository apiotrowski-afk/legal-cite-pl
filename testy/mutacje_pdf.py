"""Testy mutacyjne kontroli warstwy PDF: czy kontrola odrzuca uszkodzony odczyt.

Dla każdej jednostki, której odczyt bez mutacji przechodzi kontrolę, psujemy odczyt na kilka
sposobów (ucięta końcówka, usunięte „nie”, usunięta lub zmieniona liczba, „1,5” → „15”)
i sprawdzamy, czy kontrola go odrzuci. Każda przepuszczona mutacja to brzmienie, które
narzędzie mogłoby oddać jako potwierdzone, choć jest inne niż w PDF.

    python testy/mutacje_pdf.py DU/2026/1447 [IDENT ...]

Wymaga eli2md i pdftotext; pierwsza konwersja kodeksu trwa do ~1,5 min.

Stan na 2026-12-15 (11 t.j. tylko w PDF: KP, KC, KPC, KK, PrAut, u.z.n.k., u.p.k., u.k.k.,
KRO, u.k.s.c., u.f.p.; 5519 jednostek): odczyty bez mutacji — kontrolę zaliczyło 5511; na tej
części przepuszczone 0 z 29 035 mutacji. Ten sam skrypt na main b6113a5: kontrolę zaliczyło
5514, przepuszczone 18 147 z 29 054 (każda ucięta końcówka, usunięta liczba jednocyfrowa
w 2930 z 2966 przypadków). Kontrola jest tu zarazem przedmiotem testu i filtrem próbki: skrypt
nie ustala niezależnie, czy zaliczony odczyt bez mutacji jest wierny PDF.
"""
import asyncio
import collections
import dataclasses
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import pdf_tj

SLOWO = re.compile(r"[^\W_]+", re.U)
LICZBA = re.compile(r"(?<![\d,\x01])\d+(?![\d,])")   # bez etykiet punktów (znacznik \x01)


def utnij_koniec(s: str, n: int) -> str | None:
    m = list(SLOWO.finditer(s))
    return s[:m[-n].start()].rstrip() if len(m) > n + 3 else None


def usun_slowo(s: str, wzor: str) -> str | None:
    m = [x for x in SLOWO.finditer(s) if re.fullmatch(wzor, x.group(0), re.I)]
    if not m:
        return None
    x = m[len(m) // 2]
    return s[:x.start()] + s[x.end():]


def zamien_liczbe(s: str, f) -> str | None:
    m = [x for x in LICZBA.finditer(s) if f(x.group(0))]
    if not m:
        return None
    x = m[len(m) // 2]
    return s[:x.start()] + f(x.group(0)) + s[x.end():]


def bez_cyfry(s: str) -> str | None:
    """Usuwa jednocyfrową liczbę z treści (nie numer jednostki z nagłówka ani etykietę)."""
    naglowek = re.match(r"\s*(?:Art\.|§)\s*\S+?\.", s)
    od = naglowek.end() if naglowek else 0
    m = [x for x in re.finditer(r"(?<![\d,\x01])\d(?![\d,])", s) if x.start() >= od]
    if not m:
        return None
    x = m[len(m) // 2]
    return s[:x.start()] + s[x.end():]


def bez_przecinka(s: str) -> str | None:
    m = re.search(r"(\d),(\d)", s)
    return s[:m.start()] + m.group(1) + m.group(2) + s[m.end():] if m else None


MUTACJE = {
    "koniec-1": lambda s: utnij_koniec(s, 1),
    "koniec-3": lambda s: utnij_koniec(s, 3),
    "bez-nie": lambda s: usun_slowo(s, "nie"),
    "bez-liczby": lambda s: usun_slowo(s, r"\d{2,}"),
    "bez-cyfry": bez_cyfry,
    "liczba+0": lambda s: zamien_liczbe(s, lambda v: v + "0" if len(v) <= 2 else None),
    "liczba-cyfra": lambda s: zamien_liczbe(s, lambda v: v[:-1] if len(v) >= 2 else None),
    "przecinek": bez_przecinka,
}


async def main(idenci: list[str]) -> int:
    przepuszczone_razem = 0
    zle = []                  # akty, w których test niczego nie sprawdził
    for ident in idenci:
        od = await pdf_tj.odczyt(ident)
        wierne = collections.Counter()
        wyniki = collections.defaultdict(collections.Counter)
        niezaliczone = []
        for j in od.jednostki:
            if not od.wiernosc(j).ok:
                wierne["niezaliczone"] += 1
                niezaliczone.append(j.num)
                continue
            wierne["zaliczone"] += 1
            for nazwa, f in MUTACJE.items():
                p = f(j.pelny)
                if p is None or p == j.pelny:
                    continue
                ok = od.wiernosc(dataclasses.replace(j, pelny=p, tekst=p)).ok
                wyniki[nazwa]["PRZEPUSZCZONA" if ok else "odrzucona"] += 1
        print(f"{ident}: odczyt bez mutacji — kontrola {dict(wierne)}; niezaliczone: {niezaliczone[:20]}")
        # zero przepuszczonych mutacji nic nie znaczy, gdy kontrola odrzuca wszystko albo
        # żadna mutacja nie została wykonana (przegląd Astry 15.12)
        wykonane = sum(sum(c.values()) for c in wyniki.values())
        if not od.jednostki or wierne["zaliczone"] < 0.9 * len(od.jednostki) or not wykonane:
            zle.append(f"{ident}: jednostek {len(od.jednostki)}, zaliczonych {wierne['zaliczone']}, "
                       f"mutacji {wykonane}")
        for nazwa, c in wyniki.items():
            przepuszczone_razem += c["PRZEPUSZCZONA"]
            print(f"   {nazwa:14s} przepuszczona {c['PRZEPUSZCZONA']:5d} / {sum(c.values()):5d}")
    print(f"\nprzepuszczone mutacje razem: {przepuszczone_razem}")
    for z in zle:
        print(f"BRAK POMIARU — {z} (kontrolę zaliczyło mniej niż 90% odczytów bez mutacji albo zero mutacji)")
    return 1 if przepuszczone_razem or zle else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(asyncio.run(main(sys.argv[1:])))
