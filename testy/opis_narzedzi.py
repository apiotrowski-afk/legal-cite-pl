"""Opisy narzędzi MCP — bez sieci: odporność na normalizację Unicode (NFKC).

Normalizacja NFKC zmienia „385¹” na „3851”. W opisie verify_article, który
model dostał przez konektor claude.ai (23.12.2026), przykład miał postać
„art. 3851 KC”, a takie zapytanie kończy się odpowiedzią „nie znaleziony”.
Opisy i podpowiedź używają zapisu 385[1], który normalizacja zachowuje."""
import pathlib
import re
import sys
import unicodedata

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(errors="replace")
from legal_cite import core

bledy = 0


def sprawdz(ok: bool, opis: str) -> None:
    global bledy
    print(("ok  " if ok else "BŁĄD ") + opis)
    bledy += not ok


# docstringi narzędzi czytamy z pliku: import serwera wymaga pakietu mcp
zrodlo = (pathlib.Path(__file__).resolve().parent.parent / "legal_cite" / "server.py").read_text(encoding="utf-8")
opisy = re.findall(r'@mcp\.tool\(\)\s*(?:async\s+)?def\s+\w+\([^)]*\)[^:]*:\s*"""(.*?)"""', zrodlo, re.S)
sprawdz(len(opisy) >= 2, f"znalezione opisy narzędzi: {len(opisy)}")
for o in opisy:
    zmienione = sorted({z for z in o if unicodedata.normalize("NFKC", z) != z})
    sprawdz(not zmienione, f"opis bez znaków zmienianych przez NFKC: {o.split(chr(10))[0][:50]!r}… {zmienione}")
sprawdz("385[1]" in zrodlo, "przykład indeksu w opisie zapisany jako 385[1]")
sprawdz("art. 385[1]" in core._wskazowka_indeksu("3851"), "„nie znaleziony” dla art. 3851 — podpowiedź zapisu 385[1]")
sprawdz(core._wskazowka_indeksu("36a") == "" and core._wskazowka_indeksu("5") == "",
        "podpowiedź tylko dla numeru z samych cyfr (co najmniej dwóch)")
sprawdz(unicodedata.normalize("NFKC", core._wskazowka_indeksu("3851")) == core._wskazowka_indeksu("3851"),
        "podpowiedź odporna na NFKC")

print(f"\n{'OK' if not bledy else f'BŁĘDY: {bledy}'}")
sys.exit(1 if bledy else 0)
