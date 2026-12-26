"""Ti strategier og motoren som handler for dem. Samme kode brukes historisk og fremover.

Beslutning tas etter børsslutt på dag d med det som var kjent da. Handelen skjer til sluttkurs neste børsdag.
"""
import bisect
import math
import random
from statistics import mean, median, stdev

from .portefolje import Bok, Kursoppslag, splittfaktor

KAPITAL, PLASSER, MAKS_PER_SEKTOR = 100_000.0, 8, 3
KURTASJE_MIN, KURTASJE_PST, SPREAD = 95.0, 0.0005, 0.0015
MIN_OMSETNING = 2e6      # kr per dag, median siste 60 børsdager
FORSINKELSE = {"annual": 120, "trailing": 60}  # dager før et regnskap regnes som kjent


def _pluss(d, n):
    import datetime as dt
    return (dt.date.fromisoformat(d) + dt.timedelta(n)).isoformat()


def rens(serie):
    """Fjerner kursfeil: et hopp på over 60 % som er borte igjen neste dag."""
    d, k = list(serie), list(serie.values())
    for i in range(1, len(k) - 1):
        if k[i] / k[i - 1] > 1.6 and 0.75 < k[i + 1] / k[i - 1] < 1.33:
            k[i] = k[i - 1]
    return dict(zip(d, k))


class Marked:
    """All informasjon en strategi får se. Alle oppslag tar en dato og ser aldri forbi den."""

    def __init__(self, kurser, volum, utbytte, splitter, regnskap, valuta, instr, indeks):
        kurser = {t: rens(v) for t, v in kurser.items()}
        self.opp, self.splitter, self.instr = Kursoppslag(kurser), splitter, instr
        self.indeks = indeks
        self.utbytte = {}
        for u in utbytte:
            self.utbytte.setdefault(u["ticker"], []).append((u["exdato"], u["belop"]))
        antall = {}
        for t in instr:
            for d in kurser.get(t, {}):
                antall[d] = antall.get(d, 0) + 1
        # Børsdag: minst halvparten så mange aksjer omsatt som på en vanlig dag i nærheten.
        d_ = sorted(antall)
        self.dager = [d for i, d in enumerate(d_) if antall[d] >= 0.5 * max(antall[x] for x in d_[max(0, i - 5):i + 6])]
        self.tr, self.oms = {}, {}
        for t in [*instr, indeks]:
            datoer, k = self.opp.k.get(t, ([], []))
            div, serie = dict(self.utbytte.get(t, [])), []
            for i, p in enumerate(k):
                serie.append(1.0 if not i else serie[-1] * (p + div.get(datoer[i], 0)) / k[i - 1])
            self.tr[t] = (datoer, serie)
            v = volum.get(t, {})
            self.oms[t] = [p * (v.get(d) or 0) for d, p in zip(datoer, k)]
        self.regnskap = {}
        for r in regnskap:
            slag, felt = r["type"].split(":")
            kjent = _pluss(r["periode"], FORSINKELSE[slag])
            self.regnskap.setdefault((r["ticker"], felt), []).append((kjent, r["periode"], r["verdi"], r["valuta"]))
        for v in self.regnskap.values():
            v.sort()
        self.valuta = Kursoppslag(valuta)
        self._memo = {}

    def pris(self, t, d):
        return self.opp.paa(t, d)

    def vindu(self, t, d, n):
        """De siste n+1 punktene i totalavkastningsserien, eller None."""
        datoer, s = self.tr.get(t, ([], []))
        i = bisect.bisect_right(datoer, d)
        return s[i - n - 1:i] if i > n else None

    def tall(self, t, felt, d):
        kjente = [r for r in self.regnskap.get((t, felt), []) if r[0] <= d]
        if not kjente:
            return None
        _, periode, verdi, valuta = max(kjente, key=lambda r: r[1])
        if periode < _pluss(d, -730):
            return None
        if valuta == "NOK":
            return verdi
        k = self.valuta.paa(valuta, d)
        return verdi * k if k else None

    def omsetning(self, t, d):
        datoer = self.tr[t][0]
        i = bisect.bisect_right(datoer, d)
        return median(self.oms[t][i - 60:i]) if i >= 60 else 0

    def univers(self, d):
        if d not in self._memo:
            frist = _pluss(d, -7)
            self._memo[d] = [t for t, v in self.instr.items() if v["ask"] == 1 and self.tr[t][0]
                             and frist <= self.tr[t][0][bisect.bisect_right(self.tr[t][0], d) - 1] <= d
                             and self.omsetning(t, d) >= MIN_OMSETNING]
        return self._memo[d]


# --- Signaler: høyest er best, None betyr at aksjen ikke kan vurderes ---
def momentum(m, t, d):
    v = m.vindu(t, d, 252)
    return v[-22] / v[0] - 1 if v else None


def fall(m, t, d):
    v = m.vindu(t, d, 126)
    return -(v[-1] / v[0] - 1) if v else None


def rolig(m, t, d):
    v = m.vindu(t, d, 252)
    return -stdev(b / a - 1 for a, b in zip(v, v[1:])) if v else None


def direkteavkastning(m, t, d):
    fra = _pluss(d, -365)
    y = sum(b for ex, b in m.utbytte.get(t, []) if fra < ex <= d) / m.pris(t, d)
    return y if 0 < y < 0.2 else None  # over 20 % er nesten alltid engangsutbytte


def omsatt(m, t, d):
    return m.omsetning(t, d)


def _borsverdi(m, t, d):
    a = m.regnskap.get((t, "OrdinarySharesNumber"))
    kjente = [r for r in a or [] if r[0] <= d]
    return max(kjente, key=lambda r: r[1])[2] * m.pris(t, d) if kjente else None


def inntjening(m, t, d):
    b, r = _borsverdi(m, t, d), m.tall(t, "NetIncome", d)
    return r / b if b and r is not None else None


def bokfort(m, t, d):
    b, e = _borsverdi(m, t, d), m.tall(t, "StockholdersEquity", d)
    return e / b if b and e is not None else None


def lonnsomhet(m, t, d):
    r, e = m.tall(t, "NetIncome", d), m.tall(t, "StockholdersEquity", d)
    return r / e if r is not None and e and e > 0 else None


def _uten_finans(felt, fortegn):
    def f(m, t, d):
        a = m.tall(t, "TotalAssets", d)
        v = m.tall(t, felt, d)
        return fortegn * v / a if a and v is not None and m.instr[t]["sektor"] != "Finans" else None
    return f


lite_gjeld, kontantstrom = _uten_finans("TotalDebt", -1), _uten_finans("OperatingCashFlow", 1)


def rang(m, d, tickere, signal):
    """0 til 1, der 1 er best."""
    v = sorted((s, t) for t in tickere if (s := signal(m, t, d)) is not None)
    return {t: i / max(1, len(v) - 1) for i, (_, t) in enumerate(v)}


def poeng(*signaler, krev=1):
    """Snitt av rangeringer. De første `krev` signalene må finnes, resten teller nøytralt når de mangler."""
    def f(m, d, seed):
        u = m.univers(d)
        r = [rang(m, d, u, s) for s in signaler]
        return {t: mean(x.get(t, 0.5) for x in r) for t in u if all(t in x for x in r[:krev])}
    return f


def tilfeldig(m, d, seed):
    r = random.Random(f"{seed}-{d}")
    return {t: r.random() for t in sorted(m.univers(d))}


def kombinert(m, d, seed):
    deler = [poeng(momentum), poeng(inntjening, bokfort, krev=2), poeng(lonnsomhet, lite_gjeld, kontantstrom), poeng(rolig)]
    p = [f(m, d, seed) for f in deler]
    return {t: mean(x[t] for x in p) for t in p[0] if all(t in x for x in p)}


HVER_MND, HVERT_KV, HALVAAR, AARLIG = set(range(1, 13)), {2, 5, 8, 11}, {5, 11}, {5}


class Strategi:
    def __init__(self, id, navn, ide, poeng, maaneder, trend=False, regnskap=False):
        self.id, self.navn, self.ide, self.poeng = id, navn, ide, poeng
        self.maaneder, self.trend, self.regnskap = maaneder, trend, regnskap

    def velg(self, m, d, eid, seed=1):
        """Ønskede aksjer. Aksjer du eier beholdes til de faller ut av topp 16, for å spare kurtasje."""
        if self.trend:
            v = [k for _, k in zip(range(200), reversed(self._indeks(m, d)))]
            if len(v) == 200 and v[0] < mean(v):
                return []
        p = self.poeng(m, d, seed)
        if len(p) < PLASSER:
            return sorted(eid)  # manglende data skal ikke utløse salg
        rekke = sorted(p, key=lambda t: (-p[t], t))
        valgt = [t for t in rekke[:2 * PLASSER] if t in eid][:PLASSER]
        sektor = {}
        for t in valgt:
            sektor[m.instr[t]["sektor"]] = sektor.get(m.instr[t]["sektor"], 0) + 1
        for t in rekke:
            s = m.instr[t]["sektor"]
            if len(valgt) < PLASSER and t not in valgt and sektor.get(s, 0) < MAKS_PER_SEKTOR:
                valgt.append(t)
                sektor[s] = sektor.get(s, 0) + 1
        return valgt

    @staticmethod
    def _indeks(m, d):
        datoer, k = m.opp.k[m.indeks]
        return k[:bisect.bisect_right(datoer, d)]


STRATEGIER = [
    Strategi("behold", "Kjøp og behold", "De mest omsatte aksjene, aldri bytte", poeng(omsatt), set()),
    Strategi("momentum", "Momentum", "Aksjer som har steget mest siste år, uten siste måned", poeng(momentum), HVER_MND),
    Strategi("motstrom", "Motstrøm", "Aksjer som har falt mest siste halvår", poeng(fall), HVERT_KV),
    Strategi("rolig", "Lav risiko", "Aksjer som svinger minst", poeng(rolig), HVERT_KV),
    Strategi("utbytte", "Utbytte", "Høyest utbytte i forhold til kurs", poeng(direkteavkastning), HALVAAR),
    Strategi("verdi", "Verdi", "Billigst mot inntjening og egenkapital", poeng(inntjening, bokfort, krev=2), HALVAAR, regnskap=True),
    Strategi("kvalitet", "Kvalitet", "Høy lønnsomhet, lav gjeld og god kontantstrøm", poeng(lonnsomhet, lite_gjeld, kontantstrom), HALVAAR, regnskap=True),
    Strategi("kombinert", "Kombinert", "Snitt av momentum, verdi, kvalitet og lav risiko", kombinert, HVERT_KV, regnskap=True),
    Strategi("trend", "Trend", "De mest omsatte, men bare kontanter når OSEBX er under 200-dagerssnittet", poeng(omsatt), HVER_MND, trend=True),
    Strategi("tilfeldig", "Tilfeldig", "Loddtrekning, som kontroll", tilfeldig, AARLIG),
]


class Lop:
    """Én strategi gjennom tid. Tilstanden er transaksjonene og eventuell beslutning som venter."""

    def __init__(self, strategi, m, transer=(), venter=None, siste=None, seed=1, hele=True):
        self.s, self.m, self.venter, self.siste, self.seed, self.hele = strategi, m, venter, siste, seed, hele
        self.transer, self.beslutninger = [], []
        self.bok = Bok(m.splitter)
        for t in transer:
            self.bok.bokfor(t)

    def _bokfor(self, **t):
        t = {"ticker": None, "antall": None, "kurs": None, "kurtasje": 0.0, **t}
        self.bok.bokfor(t)
        self.transer.append(t)

    def start(self, dag, maal=None):
        self._bokfor(dato=dag, type="INNSKUDD", belop=KAPITAL)
        self._beslutt(dag, maal)
        self.siste = dag

    def _beslutt(self, d, maal=None):
        eid = set(self.bok.pos)
        maal = self.s.velg(self.m, d, eid, self.seed) if maal is None else maal
        if set(maal) != eid:
            self.venter = maal
            self.beslutninger.append((d, maal))

    def dag(self, d):
        for t in list(self.bok.pos):
            for ex, b in self.m.utbytte.get(t, []):
                if ex == d:
                    self._bokfor(dato=d, type="UTBYTTE", ticker=t, belop=round(self.bok.pos[t]["antall"] * b, 2))
        if self.venter is not None:
            self._handle(d)
        ny = self.siste and self.siste[:7] != d[:7]
        if ny and int(d[5:7]) in self.s.maaneder:
            self._beslutt(d)
        self.siste = d

    def _handle(self, d):
        maal, self.venter = self.venter, None
        for t in [t for t in self.bok.pos if t not in maal]:
            f = splittfaktor(self.m.splitter, t, d)
            n, k = self.bok.pos[t]["antall"] / f, self.m.pris(t, d) * f * (1 - SPREAD)
            geb = max(KURTASJE_MIN, n * k * KURTASJE_PST)
            if n * k > geb:
                self._bokfor(dato=d, type="SALG", ticker=t, antall=n, kurs=k, kurtasje=geb, belop=n * k - geb)
        nye = [t for t in maal if t not in self.bok.pos]
        verdi = self.verdi(d)
        for i, t in enumerate(nye):
            ramme = min(self.bok.kontanter / (len(nye) - i), 1.1 * verdi / PLASSER)
            if ramme < KAPITAL * 0.05:
                continue
            k = self.m.pris(t, d) * splittfaktor(self.m.splitter, t, d) * (1 + SPREAD)
            geb = max(KURTASJE_MIN, ramme * KURTASJE_PST)
            n = (ramme - geb) / k
            n = math.floor(n) if self.hele else n
            if n > 0:
                self._bokfor(dato=d, type="KJOP", ticker=t, antall=n, kurs=k, kurtasje=geb, belop=n * k + geb)

    def verdi(self, d):
        return self.bok.kontanter + sum(p["antall"] * self.m.pris(t, d) for t, p in self.bok.pos.items())
