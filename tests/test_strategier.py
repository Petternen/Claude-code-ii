import datetime as dt
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radgiver import papir
from radgiver.db import INDEKS, UNIVERS, Database
from radgiver.strategier import KAPITAL, STRATEGIER, Lop, Marked, rens

INSTR = {t: {"ticker": t, "navn": n, "sektor": s, "ask": a} for t, n, s, a in UNIVERS[:40]}


def data(slutt="2027-03-31", kutt=None):
    """Tilfeldige, men reproduserbare kurser for 40 aksjer."""
    r = random.Random(4)
    d, dager = dt.date(2025, 1, 1), []
    while d.isoformat() <= slutt:
        if d.weekday() < 5:
            dager.append(d.isoformat())
        d += dt.timedelta(1)
    kurser, volum, utb, regn = {}, {}, [], []
    for t in [INDEKS, *INSTR]:
        p, k = 100.0, {}
        for d in dager:
            p *= 1 + r.gauss(0.0004, 0.015)
            k[d] = p
        kurser[t] = k
        volum[t] = {d: 1e6 for d in dager}
        if t != INDEKS:
            utb += [{"ticker": t, "exdato": x, "belop": r.uniform(1, 5)} for x in ("2026-05-05", "2027-02-10")]
            for f in ("NetIncome", "StockholdersEquity", "OrdinarySharesNumber", "TotalAssets", "TotalDebt", "OperatingCashFlow"):
                regn += [{"ticker": t, "type": "annual:" + f, "periode": p, "verdi": r.uniform(1, 9) * 1e8, "valuta": "NOK"} for p in ("2024-12-31", "2025-12-31")]
    if kutt:
        kurser = {t: {d: v for d, v in k.items() if d <= kutt} for t, k in kurser.items()}
        volum = {t: {d: v for d, v in k.items() if d <= kutt} for t, k in volum.items()}
        utb = [u for u in utb if u["exdato"] <= kutt]
        regn = [x for x in regn if x["periode"] <= kutt]
    return dict(kurser=kurser, volum=volum, utbytte=utb, splitter={}, regnskap=regn, valuta={}, instr=INSTR)


class Motor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = Marked(**data(), indeks=INDEKS)

    def test_ser_aldri_fremover(self):
        for d in ("2026-04-01", "2026-12-23"):
            kuttet = Marked(**data(kutt=d), indeks=INDEKS)
            for s in STRATEGIER:
                self.assertEqual(s.velg(self.m, d, set()), s.velg(kuttet, d, set()), s.id)

    def test_regnskap_er_ukjent_for_det_er_publisert(self):
        a, b = (self.m.tall("EQNR", "NetIncome", d) for d in ("2026-04-29", "2026-05-01"))
        self.assertNotEqual(a, b)

    def test_strategiene_er_forskjellige_og_folger_reglene(self):
        valg = {s.id: s.velg(self.m, "2026-12-23", set()) for s in STRATEGIER if s.id not in ("trend", "behold")}
        self.assertEqual(len({frozenset(v) for v in valg.values()}), len(valg))
        for v in valg.values():
            self.assertEqual(len(v), 8)
            sektorer = [INSTR[t]["sektor"] for t in v]
            self.assertLessEqual(max(map(sektorer.count, sektorer)), 3)
            self.assertTrue(all(INSTR[t]["ask"] == 1 for t in v))

    def test_manglende_data_utloser_ikke_salg(self):
        m = Marked(**{**data(), "regnskap": []}, indeks=INDEKS)
        verdi = next(s for s in STRATEGIER if s.id == "verdi")
        self.assertEqual(verdi.velg(m, "2026-12-23", {"EQNR", "DNB"}), ["DNB", "EQNR"])

    def test_handel_neste_dag_med_kostnader(self):
        lop = Lop(STRATEGIER[1], self.m)
        lop.start("2026-12-23")
        self.assertEqual(lop.bok.pos, {})
        lop.dag("2026-12-24")
        kjop = [t for t in lop.transer if t["type"] == "KJOP"]
        self.assertEqual(len(kjop), 8)
        self.assertTrue(all(t["dato"] == "2026-12-24" and t["kurtasje"] >= 95 for t in kjop))
        self.assertGreaterEqual(lop.bok.kontanter, 0)
        self.assertLess(lop.verdi("2026-12-24"), KAPITAL - 8 * 95)

    def test_rens_fjerner_bare_hopp_som_reverseres(self):
        self.assertEqual(rens({"a": 10, "b": 50, "c": 11}), {"a": 10, "b": 10, "c": 11})
        self.assertEqual(rens({"a": 10, "b": 17, "c": 16}), {"a": 10, "b": 17, "c": 16})


class Papir(unittest.TestCase):
    def lag(self, m, kutt):
        db = Database(Path(m) / "p.db")
        self.fyll(db, kutt)
        return db

    def fyll(self, db, kutt, uten=None):
        d = data(kutt=kutt)
        for t, k in d["kurser"].items():
            if t != uten:
                db.lagre_marked(t, {"kurs": list(k.items()), "volum": list(d["volum"][t].items()), "splitt": [],
                                    "utbytte": [(u["exdato"], u["belop"]) for u in d["utbytte"] if u["ticker"] == t]})
        db.lagre_regnskap(d["regnskap"], {})

    def rader(self, db):
        return db.les("SELECT strategi,dato,type,ticker,antall,round(kurs,6) k,round(belop,4) b FROM strategi_transaksjon ORDER BY strategi,dato,type,ticker")

    def test_daglig_og_samlet_kjoring_gir_samme_svar(self):
        with mock.patch.object(papir, "LAAST", Path("finnes-ikke")), tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            d1, d2 = self.lag(a, "2026-12-25"), self.lag(b, "2027-02-26")
            for kutt, idag in (("2026-12-25", "2026-12-26"), ("2027-01-05", "2027-01-06"), ("2027-01-05", "2027-01-06"), ("2027-02-26", "2027-02-27")):
                self.fyll(d1, kutt)
                papir.kjor(d1, idag)
            papir.kjor(d2, "2027-02-27")
            self.assertEqual(self.rader(d1), self.rader(d2))
            self.assertTrue(any(r["type"] == "UTBYTTE" for r in self.rader(d2)))
            o = papir.oversikt(d2)
            self.assertEqual(len(o["strategier"]), 10)
            json.dumps(o)

    def test_laaste_valg_brukes_og_venter_paa_manglende_kurs(self):
        with tempfile.TemporaryDirectory() as m:
            fil = Path(m) / "valg.json"
            fil.write_text(json.dumps({"valg": {"momentum": ["EQNR", "DNB"]}}))
            with mock.patch.object(papir, "LAAST", fil):
                db = self.lag(m, "2026-12-23")
                self.fyll(db, "2026-12-28", uten="EQNR")
                papir.kjor(db, "2026-12-29")
                sql = "SELECT ticker FROM strategi_transaksjon WHERE strategi='momentum' AND type='KJOP' ORDER BY ticker"
                self.assertEqual(db.les(sql), [])
                self.fyll(db, "2026-12-28")
                papir.kjor(db, "2026-12-29")
                self.assertEqual([r["ticker"] for r in db.les(sql)], ["DNB", "EQNR"])


if __name__ == "__main__":
    unittest.main()
