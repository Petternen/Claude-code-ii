"""Ren beregning: ingen nettverk og ingen database."""
import bisect
import datetime as dt
import math
from statistics import mean, stdev

MAKS_AKSJE, MAKS_SEKTOR = 0.15, 0.30
FORTEGN = {"INNSKUDD": 1, "UTTAK": -1, "KJOP": -1, "SALG": 1, "UTBYTTE": 1}


class Feil(ValueError):
    pass


def splittfaktor(splitter, ticker, dato):
    f = 1.0
    for d, faktor in splitter.get(ticker, []):
        if d > dato:
            f *= faktor
    return f


class Bok:
    """Spiller av transaksjoner. Antall holdes i dagens aksjer (justert for splitt)."""

    def __init__(self, splitter=None):
        self.splitter = splitter or {}
        self.kontanter = self.netto_innskudd = self.kurtasje = self.utbytte = self.realisert = 0.0
        self.pos = {}

    def bokfor(self, t):
        typ, b, tick = t["type"], t["belop"], t["ticker"]
        self.kontanter += FORTEGN[typ] * b
        self.kurtasje += t["kurtasje"] or 0
        if typ in ("INNSKUDD", "UTTAK"):
            self.netto_innskudd += FORTEGN[typ] * b
        elif typ == "UTBYTTE":
            self.utbytte += b
        else:
            f = splittfaktor(self.splitter, tick, t["dato"])
            n = t["antall"] * f
            p = self.pos.setdefault(tick, {"antall": 0.0, "kost": 0.0, "siste": 0.0})
            p["siste"] = t["kurs"] / f
            if typ == "KJOP":
                p["antall"] += n
                p["kost"] += b
            else:
                if n > p["antall"] + 1e-6:
                    raise Feil(f"{t['dato']}: du eier bare {p['antall'] / f:g} {tick}, ikke {t['antall']:g}")
                kost = p["kost"] * n / p["antall"]
                self.realisert += b - kost
                p["antall"] -= n
                p["kost"] -= kost
            if p["antall"] < 1e-6:
                del self.pos[tick]
        if self.kontanter < -0.005:
            raise Feil(f"{t['dato']}: kontantene blir negative ({self.kontanter:,.0f} kr)".replace(",", " "))


def spill_av(transer, splitter=None):
    b = Bok(splitter)
    for t in sorted(transer, key=lambda t: (t["dato"], t.get("id") or 1e18)):
        b.bokfor(t)
    return b


class Kursoppslag:
    def __init__(self, kurser):
        self.k = {t: (list(d), list(d.values())) for t, d in kurser.items()}

    def paa(self, ticker, dato):
        """Siste sluttkurs på eller før datoen."""
        d, v = self.k.get(ticker, ([], []))
        i = bisect.bisect_right(d, dato)
        return v[i - 1] if i else None


def historikk(transer, kurser, splitter, indeks, idag):
    """Daglig verdi og tidsvektet avkastning. Innskudd og uttak regnes ved dagens start."""
    if not transer:
        return []
    transer = sorted(transer, key=lambda t: (t["dato"], t["id"]))
    start, opp = transer[0]["dato"], Kursoppslag(kurser)
    dager = sorted({d for d in kurser.get(indeks, {}) if start <= d <= idag} | {t["dato"] for t in transer} | {idag})
    bok, i, forrige, ind, ut = Bok(splitter), 0, 0.0, 100.0, []
    basis = opp.paa(indeks, start)
    for d in dager:
        flyt = 0.0
        while i < len(transer) and transer[i]["dato"] <= d:
            t = transer[i]
            if t["type"] in ("INNSKUDD", "UTTAK"):
                flyt += FORTEGN[t["type"]] * t["belop"]
            bok.bokfor(t)
            i += 1
        verdi = bok.kontanter + sum(p["antall"] * (opp.paa(t, d) or p["siste"]) for t, p in bok.pos.items())
        # Et uttak regnes ved dagens slutt, ellers kan nevneren bli null når kontoen tømmes.
        grunnlag, sluttverdi = (forrige + flyt, verdi) if flyt >= 0 else (forrige, verdi - flyt)
        if grunnlag > 0:
            ind *= sluttverdi / grunnlag
        o = opp.paa(indeks, d)
        ut.append({"dato": d, "verdi": round(verdi, 2), "portefolje": round(ind, 3),
                   "indeks": round(100 * o / basis, 3) if o and basis else None})
        forrige = verdi
    return ut


def storste_fall(serie):
    topp, fall = -math.inf, 0.0
    for v in serie:
        topp = max(topp, v)
        fall = min(fall, v / topp - 1)
    return fall


def risiko(vekter, kurser, indeks, dager=252):
    """Hvordan dagens vekter ville svingt siste år. Kontanter teller som null risiko."""
    if not vekter or any(t not in kurser for t in vekter) or indeks not in kurser:
        return None
    felles = sorted(set(kurser[indeks]).intersection(*(kurser[t] for t in vekter)))[-(dager + 1):]
    if len(felles) < 61:
        return None

    def avk(t):
        k = [kurser[t][d] for d in felles]
        return [b / a - 1 for a, b in zip(k, k[1:])]

    serier = {t: avk(t) for t in vekter}
    p = [sum(vekter[t] * serier[t][i] for t in vekter) for i in range(len(felles) - 1)]
    m = avk(indeks)
    pm, mm = mean(p), mean(m)
    beta = sum((a - pm) * (b - mm) for a, b in zip(p, m)) / sum((b - mm) ** 2 for b in m)
    kurve = [1.0]
    for r in p:
        kurve.append(kurve[-1] * (1 + r))
    return {"volatilitet": stdev(p) * math.sqrt(252), "indeksvol": stdev(m) * math.sqrt(252),
            "beta": beta, "fall": storste_fall(kurve), "dager": len(p)}


def utbytteforslag(transer, utbytter, splitter, avvist, idag):
    """Utbytter på aksjer eid før ex-dato som ikke er bokført."""
    ut = []
    for u in utbytter:
        t, ex = u["ticker"], u["exdato"]
        if ex > idag or (t, ex) in avvist:
            continue
        antall = sum((1 if x["type"] == "KJOP" else -1) * x["antall"] * splittfaktor(splitter, t, x["dato"])
                     for x in transer if x["ticker"] == t and x["type"] in ("KJOP", "SALG") and x["dato"] < ex)
        if antall < 1e-6:
            continue
        grense = (dt.date.fromisoformat(ex) + dt.timedelta(45)).isoformat()
        if any(x["type"] == "UTBYTTE" and x["ticker"] == t and ex <= x["dato"] <= grense for x in transer):
            continue
        betalt = min(idag, (dt.date.fromisoformat(ex) + dt.timedelta(14)).isoformat())
        ut.append({"ticker": t, "exdato": ex, "per_aksje": u["belop"], "antall": antall,
                   "belop": round(antall * u["belop"], 2), "dato": betalt})
    return sorted(ut, key=lambda x: x["exdato"])


def endring(kurs, dager, idag):
    """Kursendring over et antall kalenderdager, uten utbytte."""
    if not kurs:
        return None
    da = (dt.date.fromisoformat(idag) - dt.timedelta(dager)).isoformat()
    if next(iter(kurs)) > da:
        return None
    return list(kurs.values())[-1] / Kursoppslag({"x": kurs}).paa("x", da) - 1
