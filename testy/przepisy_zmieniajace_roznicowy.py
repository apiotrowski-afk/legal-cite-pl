"""Test różnicowy etapu 1 (przepisy zmieniające, 2026-12-20) — z siecią (api.sejm.gov.pl). DIAGNOSTYCZNY.

Różnica odczytów dwóch kolejnych tekstów jednolitych tej samej ustawy (oba w HTML) wskazuje artykuł wymagający
sprawdzenia. Test szuka odpowiadającego jej przepisu w nowelizacjach z okna między tymi tekstami: znaleziony przepis
to TP, sama zmiana całościowa — osobna kategoria, brak śladu — FN do ręcznej analizy; przepis przy artykule bez
różnicy to FP (bywa uzasadniony: zmiana z terminem po stanie t.j., zmiana wycofana). Różnica może pochodzić też
z redakcji t.j., sprostowania, kilku wydrukowanych brzmień albo błędu ekstrakcji — FN nie jest liczbą potwierdzonych
błędów parsera. Wynik: liczniki i lista przeoczeń.

    python testy/przepisy_zmieniajace_roznicowy.py [KOD …]     # domyślnie zestaw z ZESTAW
"""
import asyncio
import pathlib
import re
import sys

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from legal_cite import core, na_dzien as nd  # noqa: E402

ZESTAW = ["KC", "KP", "KSH", "PrAut", "u.ś.u.d.e.", "u.p.k.", "UODO", "u.k.k.", "u.z.n.k.", "u.r.p."]
MAKS_NOWEL = 12      # para t.j. z większą liczbą nowelizacji pomijana (wyrocznia zbyt szeroka)
PAR_NA_AKT = 2       # ile najnowszych par t.j. w HTML na ustawę


def _norm(t: str) -> str:
    """Porównanie bez szumu wyroczni: białe znaki i odesłania „(Dz. U. z … poz. …)” — nowy t.j. odświeża je
    w artykułach, których nikt nie nowelizował (k.c. art. 166, 2022→2023)."""
    t = re.sub(r"\(\s*Dz\.\s*U\.[^()]*\)", "", t or "")
    return re.sub(r"\s+", "", t)


async def _artykuly(c: httpx.AsyncClient, info: dict, ident: str) -> dict[str, str]:
    if ident not in nd._html_tj:
        r = await c.get(f"{nd.BASE}/{ident}/text.html")
        r.raise_for_status()
        nd._html_tj[ident] = r.text
    key = f"{core._klucz_pl(info)}@{ident}@test"
    wynik = {n: _norm(t) for n, t, *_ in core._jednostki_html(key, nd._html_tj[ident])}
    if not wynik:                      # HTTP 200 bez rozpoznanych artykułów to błąd odczytu, nie „brak zmian”
        nd._html_tj.pop(ident, None)   # i nie zostaje w pamięci podręcznej (HTML ani wynik parsera)
        core._jedn_cache.pop(key, None)
        raise ValueError(f"pusty odczyt {ident}")
    return wynik


async def para(c, info, meta, stary, nowy, wynik):
    zm = [e for e in (meta.get("references") or {}).get("Akty zmieniające", [])
          if stary["data"].isoformat() < (e.get("date") or "") <= nowy["data"].isoformat()]
    if not zm or len(zm) > MAKS_NOWEL:
        return f"  pominięta para {stary['id']}→{nowy['id']}: nowelizacji {len(zm)}"
    data_ustawy = re.search(r'z dnia (\d{1,2} \w+ \d{4} r\.)', meta.get("title") or "").group(1)
    segmenty = []
    for e in zm:
        t = await nd._tekst_nowelizacji(c, e["id"])
        seg = nd._segment(t, data_ustawy, nd._temat_ustawy(meta.get("title") or "")) if t else None
        segmenty.append((e["id"], seg))
    a, b = await _artykuly(c, info, stary["id"]), await _artykuly(c, info, nowy["id"])
    lok = {"TP": 0, "CALOSC": 0, "FN": 0, "FP": 0, "TN": 0, "NIEPEWNE": 0, "przeoczenia": []}  # do wyniku dopiero po całej parze (ponowienia)
    for art in sorted(set(a) | set(b), key=lambda x: (len(x), x)):
        zmieniony = a.get(art) != b.get(art)
        art_q = re.sub(r"_(\w+)$", r"[\1]", art)  # klucz „385_5” → postać z cytatu „385[5]”
        niepewne = []

        def _p(sg):
            try:
                return nd.przepisy_zmieniajace(sg, art_q)
            except nd.NiepewnyOdczyt:   # odczyt niepewny: osobny status, nie „brak przepisu”
                niepewne.append(1)
                return []
        przepis = [i for i, sg in segmenty if sg and _p(sg)]
        calosc = [i for i, sg in segmenty if sg and not _p(sg)
                  and nd._calosciowo(sg)]
        if not przepis and (niepewne or any(sg is None for _, sg in segmenty)):
            klucz = "NIEPEWNE"           # niepełne sprawdzenie (niepewny odczyt albo nieodczytana nowelizacja): ani FN, ani TN
        elif zmieniony:
            klucz = "TP" if przepis else ("CALOSC" if calosc else "FN")
        else:
            klucz = "FP" if przepis else "TN"
        lok[klucz] += 1
        if klucz == "FN":
            # diagnoza: czy którakolwiek nowela z okna w ogóle zawiera „art. N” (w całym segmencie, także w treści)
            wzmianka = [i for i, sg in segmenty if sg and nd._wymienia(sg, art_q)]
            lok["przeoczenia"].append(f"{info['name']} art. {art} ({stary['id']}→{nowy['id']}; "
                                      f"{'nowy' if art not in a else 'uchylony' if art not in b else 'zmieniony'}; "
                                      f"wzmianka w segmencie: {','.join(wzmianka) or 'brak'})")
    for k in ("TP", "CALOSC", "FN", "FP", "TN", "NIEPEWNE"):
        wynik[k] += lok[k]
    wynik["przeoczenia"] += lok["przeoczenia"]
    nieodczytane = sum(1 for _, s in segmenty if s is None)
    wynik["nieodczytane"] += nieodczytane
    wynik["pary_ok"] += 1
    return (f"  para {stary['id']}→{nowy['id']}: nowelizacji {len(zm)} (nieodczytanych {nieodczytane}), "
            f"artykułów {len(set(a) | set(b))}")


async def _z_ponowieniem(fabryka, proby: int = 4):
    """API ELI przy serii zapytań bywa puste (limit) — ponowienie z rosnącym odstępem."""
    for i in range(proby):
        try:
            return await fabryka()
        except (httpx.HTTPError, ValueError):
            if i == proby - 1:
                raise
            await asyncio.sleep(5 * (i + 1))


async def main(kody):
    wynik = {"TP": 0, "CALOSC": 0, "FN": 0, "FP": 0, "TN": 0, "NIEPEWNE": 0, "przeoczenia": [], "pary_ok": 0, "bledy": 0, "nieodczytane": 0}
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
        for kod in kody:
            info = core.PL_ACTS[kod]
            try:
                meta, teksty = await _z_ponowieniem(lambda: nd._teksty(c, info))
            except Exception as e:  # noqa: BLE001 — jedna ustawa nie przerywa testu
                print(f"{info['name']}: błąd metadanych {type(e).__name__}", flush=True)
                wynik["bledy"] += 1
                continue
            html = [t for t in teksty if t["html"] and not t["pierwotny"]]
            pary = list(zip(html, html[1:]))[-PAR_NA_AKT:]
            print(f"{info['name']}: t.j. w HTML {len(html)}, par {len(pary)}", flush=True)
            for s, n in pary:
                try:
                    print(await _z_ponowieniem(lambda: para(c, info, meta, s, n, wynik)), flush=True)
                except Exception as e:  # noqa: BLE001
                    print(f"  para {s['id']}→{n['id']}: błąd {type(e).__name__}", flush=True)
                    wynik["bledy"] += 1
                await asyncio.sleep(3)
                print(f"    narastająco: TP {wynik['TP']} FN {wynik['FN']} FP {wynik['FP']} TN {wynik['TN']}", flush=True)
    tp, cal, fn, fp, tn = (wynik[k] for k in ("TP", "CALOSC", "FN", "FP", "TN"))
    print(f"\nWYNIK DIAGNOSTYCZNY (wyrocznia = różnica dwóch t.j.; zmiana redakcyjna albo wycofana, kilka brzmień "
          f"artykułu i artykuł zmieniony wyłącznie przepisem przejściowym zaburzają porównanie)")
    print(f"pary porównane: {wynik['pary_ok']}, błędów technicznych: {wynik['bledy']}, nowelizacji nieodczytanych: {wynik['nieodczytane']}")
    print(f"zmienione artykuły: {tp + cal + fn}; przytoczono przepis (TP) {tp}, tylko zmiana całościowa {cal}, "
          f"przeoczone (FN) {fn} → przytoczono {tp / max(1, tp + cal + fn):.1%}, bez przeoczenia {(tp + cal) / max(1, tp + cal + fn):.1%}")
    print(f"niepewny odczyt (poza statystyką): artykułów {wynik['NIEPEWNE']}")
    print(f"niezmienione: {fp + tn}; z przytoczonym przepisem (FP) {fp} → {fp / max(1, fp + tn):.1%}")
    print("przeoczenia:", *wynik["przeoczenia"][:60], sep="\n  ")
    if wynik["pary_ok"] == 0:
        print("BŁĄD: nie porównano żadnej pary")
        sys.exit(2)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ZESTAW))
