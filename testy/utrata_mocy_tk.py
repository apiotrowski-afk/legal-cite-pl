"""Przypis t.j. o utracie mocy (wyrok TK) pokazany pod artykułem — zgłoszenie #16. Część z siecią.

    python testy/utrata_mocy_tk.py
"""
import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core

bledy = 0


def sprawdz(ok, opis):
    global bledy
    bledy += not ok
    print("ok " if ok else "ZLE", opis)


TK = "na podstawie wyroku Trybunału Konstytucyjnego z dnia 31 stycznia 2001 r. sygn. akt P. 4/99 (Dz. U. poz. 91)."
MAPA = {"1": f"Utracił moc z dniem 14 lutego 2001 r. {TK}", "2": "W brzmieniu ustalonym przez art. 1 pkt 1 ustawy z dnia 5 maja 2009 r.",
        "3": "Utracił moc z dniem 14 lutego 2001 r. na podstawie wyroku Trybunału Konstytucyjnego, o którym mowa w odnośniku 1.",
        "4": f"Uznany za niezgodny z Konstytucją z dniem 19 lipca 2018 r. w zakresie, w jakim nie czyni aktu przesłanką, {TK}",
        "5": f"Zdanie drugie utraciło moc z dniem 23 grudnia 1997 r. {TK}", "6": f"Z dniem 15 lipca 2006 r. {TK}",
        "7": "Ustawa utraciła moc z dniem 23 kwietnia 2022 r. na podstawie art. 823 pkt 9 ustawy o obronie Ojczyzny; por. wyrok Trybunału Konstytucyjnego.",
        "8": "Utracił moc z dniem 1 maja 2010 r. " + "x" * 2000 + " Trybunał"}
for nr, ok in (("1", True), ("2", False), ("4", True), ("5", True), ("6", True), ("7", False), ("99", False)):
    sprawdz(bool(core._uwaga_tk([nr], MAPA)) == ok, f"przypis {MAPA.get(nr, '(brak)')[:45]!r}: {'uwaga' if ok else 'bez uwagi'}")
sprawdz("P. 4/99" in core._uwaga_tk(["3"], MAPA), "odesłanie do innego odnośnika: z sygnaturą wyroku")
sprawdz(core._uwaga_tk(["1", "1", "4"], MAPA).count("⚠") == 2, "powtórzony odnośnik raz, różne osobno")
sprawdz(len(core._uwaga_tk(["8"], MAPA)) < 1200, "długi przypis skrócony")


async def siec():
    for cyt, oczek in (("art. 1 KPC", "17 lipca 2000 r."), ("art. 1059 KC", "P. 4/99"), ("art. 17 KPK", "K 9/17"), ("art. 49 § 1 KPC", "9 czerwca 2020 r.")):
        r = await core.verify_article(cyt)
        sprawdz("⚠ UTRATA MOCY" in r and oczek in r and "utrata_mocy_tk=" in r, f"{cyt}: przypis o utracie mocy ({oczek})")
    # urzędowy HTML jako najnowszy tekst (ustawa ze starym t.j. w HTML), bez przypisu TK
    for cyt in ("art. 118 KC", "art. 2 Dz.U. 2024 poz. 1061", "§ 1 Dz.U. 2012 poz. 646"):
        r = await core.verify_article(cyt)
        sprawdz(r[:1] in "📜📄" and "UTRATA MOCY" not in r and "utrata_mocy" not in r, f"{cyt}: bez uwagi")


asyncio.run(siec())
print("BŁĘDÓW:", bledy)
sys.exit(1 if bledy else 0)
