"""Historisk test. Kjør: python -m radgiver.historisk   (henter data første gang, ca. ett minutt)"""
import datetime as dt
import json
import math
import pickle
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean, stdev

from . import marked
from .db import INDEKS, UNIVERS
from .papir import LAAST, RESULTAT, STARTDAG
from .portefolje import storste_fall
from .strategier import KAPITAL, STRATEGIER, Lop, Marked

LANG, KORT = "2014-06-02", "2023-05-02"
TREKNINGER = 200


def hent(sti):
    if sti.exists():
        return pickle.loads(sti.read_bytes())
    instr = {t: {"ticker": t, "navn": n, "sektor": s, "ask": a} for t, n, s, a in UNIVERS}
    fra = int(dt.datetime(2012, 1, 1).timestamp())
    with ThreadPoolExecutor(8) as p:
        kurs = dict(zip([INDEKS, *instr], p.map(lambda t: marked.hent_kurser(t, fra), [INDEKS, *instr])))
        regn = [r for x in p.map(marked.hent_regnskap, instr) for r in x]
    data = dict(kurser={t: dict(v["kurs"]) for t, v in kurs.items()}, volum={t: dict(v["volum"]) for t, v in kurs.items()},
                utbytte=[{"ticker": t, "exdato": d, "belop": b} for t, v in kurs.items() for d, b in v["utbytte"]],
                splitter={}, regnskap=regn, valuta=marked.hent_valuta(), instr=instr)
    sti.parent.mkdir(exist_ok=True)
    sti.write_bytes(pickle.dumps(data))
    return data


def spill(s, m, start, slutt, seed=1):
    dager = [d for d in m.dager if start <= d <= slutt]
    lop = Lop(s, m, seed=seed, hele=False)  # justerte kurser: gamle priser er ikke ekte kronebeløp per aksje
    lop.start(dager[0])
    kurve = [(dager[0], KAPITAL)]
    for d in dager[1:]:
        lop.dag(d)
        kurve.append((d, lop.verdi(d)))
    return lop, kurve


def aarlig(kurve):
    aar = (dt.date.fromisoformat(kurve[-1][0]) - dt.date.fromisoformat(kurve[0][0])).days / 365.25
    return (kurve[-1][1] / kurve[0][1]) ** (1 / aar) - 1


def maanedlig(kurve):
    siste = {}
    for d, v in kurve:
        siste[d[:7]] = v
    v = [kurve[0][1], *siste.values()]
    return [b / a - 1 for a, b in zip(v, v[1:])]


def tverdi(kurve, mot):
    d = [a - b for a, b in zip(maanedlig(kurve), maanedlig(mot))]
    return mean(d) / (stdev(d) / math.sqrt(len(d))) if len(d) > 2 and stdev(d) else 0.0


def likt_vektet(m, dager):
    """Hele utvalget, daglig likt vektet og uten kostnader. Har samme utvalgsfeil som strategiene."""
    v, ut = KAPITAL, [(dager[0], KAPITAL)]
    ind = {t: dict(zip(*m.tr[t])) for t in m.instr}
    mnd, u = None, []
    for a, b in zip(dager, dager[1:]):
        if a[:7] != mnd:
            mnd, u = a[:7], m.univers(a)
        r = [ind[t][b] / ind[t][a] - 1 for t in u if a in ind[t] and b in ind[t]]
        v *= 1 + (mean(r) if r else 0)
        ut.append((b, v))
    return ut


def test(m, start, slutt, strategier):
    dager = [d for d in m.dager if start <= d <= slutt]
    osebx = [(d, m.pris(INDEKS, d)) for d in dager]
    likt = likt_vektet(m, dager)
    lodd = next(s for s in STRATEGIER if s.id == "tilfeldig")
    tilf = sorted(aarlig(spill(lodd, m, start, slutt, seed)[1]) for seed in range(TREKNINGER))
    rader = []
    midt = dager[len(dager) // 2]
    for s in strategier:
        if s.id == "tilfeldig":
            continue
        lop, k = spill(s, m, start, slutt)
        a = aarlig(k)
        halv = [aarlig([x for x in k if f(x[0])]) - aarlig([x for x in osebx if f(x[0])]) for f in (lambda d: d <= midt, lambda d: d >= midt)]
        aar = len(dager) / 251
        rader.append({"id": s.id, "navn": s.navn, "aarlig": a, "mer_osebx": a - aarlig(osebx), "forste": halv[0], "andre": halv[1],
                      "fall": storste_fall([v for _, v in k]), "slaar_tilfeldig": sum(x < a for x in tilf) / len(tilf),
                      "t_osebx": tverdi(k, osebx), "t_likt": tverdi(k, likt), "handler_aar": sum(t["type"] in ("KJOP", "SALG") for t in lop.transer) / aar})
    rader.sort(key=lambda r: -r["aarlig"])
    return {"fra": dager[0], "til": dager[-1], "osebx": aarlig(osebx), "osebx_fall": storste_fall([v for _, v in osebx]), "likt": aarlig(likt),
            "tilfeldig_median": tilf[len(tilf) // 2], "tilfeldig_90": tilf[int(len(tilf) * .9)], "rader": rader}


def main():
    data = hent(Path(__file__).parent.parent / "data" / "historikk.pickle")
    m = Marked(**data, indeks=INDEKS)
    slutt = max(d for d in m.dager if d <= STARTDAG)
    if "--laas" in sys.argv:
        if LAAST.exists():
            sys.exit("Startvalgene er allerede låst")
        LAAST.write_text(json.dumps({"besluttet": STARTDAG, "valg": {s.id: s.velg(m, STARTDAG, set()) for s in STRATEGIER}}, indent=1))
    ut = {"antall_aksjer": len(data["instr"]), "trekninger": TREKNINGER,
          "lang": test(m, LANG, slutt, [s for s in STRATEGIER if not s.regnskap]), "kort": test(m, KORT, slutt, STRATEGIER)}
    RESULTAT.write_text(json.dumps(ut, indent=1, ensure_ascii=False), encoding="utf-8")
    for n in ("lang", "kort"):
        r = ut[n]
        print(f"\n{r['fra']} til {r['til']}  OSEBX {r['osebx']:.1%} (fall {r['osebx_fall']:.0%})  likt vektet {r['likt']:.1%}  tilfeldig median {r['tilfeldig_median']:.1%}, topp 10 % fra {r['tilfeldig_90']:.1%}")
        for x in r["rader"]:
            print(f"{x['navn']:16}{x['aarlig']:7.1%} mot OSEBX {x['mer_osebx']:+6.1%} (halvdeler {x['forste']:+.1%} {x['andre']:+.1%}) fall {x['fall']:.0%} slår {x['slaar_tilfeldig']:.0%} av tilfeldige t={x['t_osebx']:.1f}/{x['t_likt']:.1f} handler/år {x['handler_aar']:.0f}")


if __name__ == "__main__":
    main()
