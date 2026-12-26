"""Tolker kommandolinjen og innlimte tabeller til transaksjoner."""
import datetime as dt
import math
import re

from .portefolje import Feil, Kursoppslag, spill_av

VERB = {"k": "KJOP", "kjøp": "KJOP", "kjop": "KJOP", "kjøpt": "KJOP", "s": "SALG", "selg": "SALG", "salg": "SALG", "solgt": "SALG",
        "i": "INNSKUDD", "innskudd": "INNSKUDD", "inskudd": "INNSKUDD", "uttak": "UTTAK", "utb": "UTBYTTE", "utbytte": "UTBYTTE"}
KOLONNER = {"dato": ("handelsdato", "dato", "handledato", "bokføringsdato"),
            "type": ("transaksjonstype", "type", "kjøp/salg", "transaksjon"),
            "ticker": ("ticker", "symbol", "verdipapir", "papir", "aksje", "navn"),
            "antall": ("antall", "volum"), "kurs": ("kurs", "pris", "snittkurs", "gav"),
            "kurtasje": ("kurtasje", "gebyr", "totale avgifter"), "belop": ("beløp", "belop", "sum")}


def tall(s):
    s = re.sub(r"[\s\u00a0\u202f]", "", s).replace("−", "-")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", s):
        if "," not in s:
            raise Feil(f"«{s}» er tvetydig. Skriv {s.replace('.', '')} eller {s.replace('.', ',')}")
        s = s.replace(".", "")
    s = s.replace(",", ".")
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        raise Feil(f"«{s}» er ikke et tall")
    return float(s)


def dato(s, idag):
    if s.lower() in ("igår", "igar"):
        return (dt.date.fromisoformat(idag) - dt.timedelta(1)).isoformat()
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})", s)
    try:
        if m:
            aar = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            d = dt.date(aar, int(m[2]), int(m[1])).isoformat()
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            d = dt.date.fromisoformat(s).isoformat()
        else:
            return None
    except ValueError:
        raise Feil(f"«{s}» er ikke en gyldig dato")
    if d > idag:
        raise Feil(f"{s} er frem i tid")
    return d


def belop(ord_):
    """Kronebeløp slik folk skriver dem: 100 000 kr, 100.000, kr 5000,- og lignende."""
    t = re.sub(r"(?i)\b(kr|nok|kroner)\b\.?|(?<=\d)(kr|nok|kroner)\b\.?|[.,][-–—]+", " ", " ".join(ord_))
    deler = t.split()
    if not deler:
        raise Feil("Skriv et beløp")
    if len(deler) > 1 and not (re.fullmatch(r"\d{1,3}", deler[0]) and all(re.fullmatch(r"\d{3}(,\d+)?", d) for d in deler[1:])):
        raise Feil("Skriv bare ett beløp")
    t = "".join(deler)
    return tall(t.replace(".", "") if re.fullmatch(r"\d{1,3}(\.\d{3})+", t) else t)


class Tolk:
    def __init__(self, db, idag=None):
        self.db, self.idag = db, idag or dt.date.today().isoformat()
        self.instr, self.kurser, self.splitter = db.instrumenter(), db.kurser(), db.splitter()
        self.opp, self.transer = Kursoppslag(self.kurser), db.transaksjoner()
        self.min, self.pst = float(db.innstilling("kurtasje_min")), float(db.innstilling("kurtasje_pst"))

    def kurtasje(self, sum_):
        return round(max(self.min, sum_ * self.pst / 100), 2)

    def ticker(self, s):
        t = s.strip().upper().removesuffix(".OL")
        if t in self.instr:
            return t
        treff = [k for k, v in self.instr.items() if s.strip() and s.strip().lower() in v["navn"].lower()]
        if len(treff) == 1:
            return treff[0]
        raise Feil(f"Fant ikke «{s}». Legg aksjen til under Kurser først" if not treff
                   else f"«{s}» passer flere: {', '.join(treff)}")

    def marked(self, t, d):
        """Faktisk kurs den dagen, altså uten senere splittjustering."""
        k = self.opp.paa(t, d)
        if k is None:
            return None
        for sd, f in self.splitter.get(t, []):
            if sd > d:
                k *= f
        return round(k, 4)

    def tolk(self, tekst):
        """Gir (rader, summering). Kaster Feil med linjenummer hvis noe ikke stemmer."""
        linjer = [l.strip("\r\n ") for l in tekst.splitlines() if l.strip()]
        if not linjer:
            raise Feil("Tomt")
        skille = next((s for s in ("\t", ";") if s in linjer[0]), None)
        rader, vellykket = [], list(self.transer)
        kilde = self._tabell(linjer, skille) if skille else ((l, self._linje) for l in linjer)
        for nr, (inn, funk) in enumerate(kilde, 1):
            try:
                rad = funk(inn, vellykket)
            except Feil as e:
                raise Feil(f"Linje {nr}: {e}" if len(linjer) > 1 else str(e))
            finnes = any(all(x[k] == rad[k] for k in ("dato", "type", "ticker", "antall", "belop")) for x in self.transer)
            if finnes and skille:
                continue  # samme fil limt inn på nytt
            if finnes:
                rad["varsler"].append("Samme transaksjon finnes fra før")
            rader.append(rad)
            vellykket.append(rad)
        if not rader:
            raise Feil("Alle radene er registrert fra før")
        etter = spill_av(vellykket, self.splitter)
        return rader, {"kontanter_etter": round(etter.kontanter, 2)}

    def _tabell(self, linjer, skille):
        hode = [h.strip().strip('"').lower() for h in linjer[0].split(skille)]
        kol = {}
        for felt, navn in KOLONNER.items():
            for n in navn:
                if n in hode:
                    kol[felt] = hode.index(n)
                    break
        if not {"antall", "ticker"} <= kol.keys():
            raise Feil("Tabellen må ha kolonner for aksje og antall i første rad")
        return [([c.strip().strip('"') for c in l.split(skille)], lambda c, v, k=kol: self._rad(c, k)) for l in linjer[1:]]

    def _rad(self, celler, kol):
        def f(n):
            i = kol.get(n)
            return celler[i] if i is not None and i < len(celler) and celler[i] else None
        typ = VERB.get((f("type") or "kjøp").lower())
        if not typ:
            raise Feil(f"Kjenner ikke typen «{f('type')}»")
        d = dato(f("dato"), self.idag) if f("dato") else self.idag
        if not d:
            raise Feil(f"Kjenner ikke datoen «{f('dato')}»")
        if typ not in ("KJOP", "SALG"):
            if not f("belop"):
                raise Feil("Mangler beløp")
            return self._enkel(typ, abs(tall(f("belop"))), d, self.ticker(f("ticker") or "") if typ == "UTBYTTE" else None)
        geb = abs(tall(f("kurtasje"))) if f("kurtasje") else None
        return self._handel(typ, self.ticker(f("ticker") or ""), abs(tall(f("antall") or "")), tall(f("kurs")) if f("kurs") else None, d, geb)

    def _linje(self, linje, transer):
        ord_ = linje.split()
        typ = VERB.get(ord_[0].lower().rstrip(":"))
        if typ:
            ord_ = ord_[1:]
        elif re.fullmatch(r"[\d\s.,]+(kr)?", linje.lower()):
            raise Feil(f"Skriv hva beløpet er, for eksempel: innskudd {linje}")
        else:
            self.ticker(ord_[0])  # «EQNR 50 285» betyr kjøp
            typ = "KJOP"
        d, geb, rest = self.idag, None, []
        for o in ord_:
            dd = dato(o, self.idag)
            if dd:
                d = dd
            elif re.fullmatch(r"g\d+([.,]\d+)?", o.lower()):
                geb = tall(o[1:])
            else:
                rest.append(o)
        if typ in ("INNSKUDD", "UTTAK"):
            return self._enkel(typ, belop(rest), d, None)
        if len(rest) < 2:
            raise Feil("Skriv aksje og " + ("beløp" if typ == "UTBYTTE" else "antall, for eksempel: EQNR 30"))
        t = self.ticker(rest[0])
        if typ == "UTBYTTE":
            if len(rest) > 2:
                raise Feil(f"Forstår ikke «{rest[2]}»")
            return self._enkel(typ, tall(rest[1]), d, t)
        if len(rest) > 3:
            raise Feil(f"Forstår ikke «{rest[3]}»")
        kurs = tall(rest[2]) if len(rest) == 3 else None
        if rest[1].lower() in ("alt", "alle") and typ == "SALG":
            p = spill_av([x for x in transer if x["dato"] <= d], self.splitter).pos.get(t)
            if not p:
                raise Feil(f"Du eier ikke {t}")
            f = 1.0
            for sd, fak in self.splitter.get(t, []):
                f *= fak if sd > d else 1
            antall = round(p["antall"] / f, 6)
        elif rest[1].lower().endswith("kr"):
            k = kurs or self.marked(t, d)
            if not k:
                raise Feil(f"Mangler kurs for {t}")
            b = tall(rest[1][:-2])
            antall = math.floor((b - (self.kurtasje(b) if geb is None else geb)) / k) if typ == "KJOP" else math.floor(b / k)
        else:
            antall = tall(rest[1])
        return self._handel(typ, t, antall, kurs, d, geb)

    def _enkel(self, typ, belop, d, t):
        if belop <= 0:
            raise Feil("Beløpet må være større enn null")
        return {"dato": d, "type": typ, "ticker": t, "antall": None, "kurs": None, "kurtasje": 0.0, "belop": round(belop, 2), "varsler": []}

    def _handel(self, typ, t, antall, kurs, d, geb):
        varsler, m = [], self.marked(t, d)
        if kurs is None:
            if m is None:
                raise Feil(f"Mangler kurs for {t}. Skriv kursen selv")
            kurs = m
            varsler.append("Bruker siste sluttkurs. Skriv faktisk kurs hvis den var en annen")
        elif m and abs(kurs / m - 1) > 0.1:
            varsler.append(f"Kursen avviker {abs(kurs / m - 1):.0%} fra sluttkursen {m:g}".replace(".", ",").replace("%", " %"))
        if antall <= 0 or kurs <= 0:
            raise Feil("Antall og kurs må være større enn null")
        sum_ = antall * kurs
        geb = self.kurtasje(sum_) if geb is None else geb
        if typ == "KJOP" and not self.instr[t]["ask"]:
            varsler.append("Selskapet er trolig registrert utenfor EØS og passer da ikke på aksjesparekonto"
                           if self.instr[t]["ask"] == 0 else "Sjekk at aksjen kan ligge på aksjesparekonto")
        if geb / sum_ > 0.01:
            varsler.append(f"Kurtasjen er {geb / sum_:.1%} av handelen".replace(".", ",").replace("%", " %"))
        belop = sum_ + geb if typ == "KJOP" else sum_ - geb
        if belop <= 0:
            raise Feil("Kurtasjen er større enn salgssummen")
        return {"dato": d, "type": typ, "ticker": t, "antall": antall, "kurs": kurs, "kurtasje": geb,
                "belop": round(belop, 2), "varsler": varsler}

    def lagre(self, rader):
        """Lagrer nettopp radene som ble forhåndsvist, etter ny kontroll av hele boken."""
        rene = []
        for r in rader:
            typ, d = r.get("type"), dato(str(r.get("dato")), self.idag)
            if typ not in set(VERB.values()) or not d:
                raise Feil("Ugyldig rad")
            if typ in ("INNSKUDD", "UTTAK"):
                rene.append(self._enkel(typ, float(r["belop"]), d, None))
            elif typ == "UTBYTTE":
                rene.append(self._enkel(typ, float(r["belop"]), d, self.ticker(r["ticker"])))
            else:
                rene.append(self._handel(typ, self.ticker(r["ticker"]), float(r["antall"]), float(r["kurs"]), d, float(r["kurtasje"])))
        if any(not math.isfinite(r["belop"]) or r["kurtasje"] < 0 for r in rene):
            raise Feil("Ugyldig beløp")
        spill_av(self.transer + rene, self.splitter)
        with self.db.kobling() as c:
            c.executemany("INSERT INTO transaksjon(dato,type,ticker,antall,kurs,kurtasje,belop) "
                          "VALUES(:dato,:type,:ticker,:antall,:kurs,:kurtasje,:belop)", rene)
        return len(rene)
