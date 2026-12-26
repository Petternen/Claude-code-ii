import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from radgiver import marked, server
from radgiver.db import UNIVERS, Database
from radgiver.kommando import Tolk, tall
from radgiver.portefolje import Feil, historikk, risiko, spill_av, storste_fall, utbytteforslag


def tr(id, dato, type, belop, ticker=None, antall=None, kurs=None, kurtasje=0):
    return dict(id=id, dato=dato, type=type, belop=belop, ticker=ticker, antall=antall, kurs=kurs, kurtasje=kurtasje)


class Belop(unittest.TestCase):
    def test_vanlige_skrivemaater(self):
        from radgiver.kommando import belop
        for t in ("100000", "100 000", "100.000", "100000kr", "100 000 kr", "kr 100000", "100.000,-", "100000,-", "100\u00a0000", "100000,00", "100.000,00 NOK"):
            self.assertEqual(belop(t.split()), 100000, t)
        self.assertEqual(belop(["1.234.567,5"]), 1234567.5)
        for t in ("5000 300", "", "kr", "5000 100", "abc", "12.5.0"):
            with self.assertRaises(Feil, msg=t):
                belop(t.split())


class Beregning(unittest.TestCase):
    def test_kontanter_snitt_og_realisert(self):
        b = spill_av([tr(1, "2026-01-01", "INNSKUDD", 10000), tr(2, "2026-01-02", "KJOP", 1095, "A", 10, 100, 95),
                      tr(3, "2026-01-03", "KJOP", 2095, "A", 10, 200, 95), tr(4, "2026-01-04", "SALG", 1405, "A", 5, 300, 95)])
        self.assertAlmostEqual(b.kontanter, 10000 - 1095 - 2095 + 1405)
        self.assertAlmostEqual(b.pos["A"]["kost"] / b.pos["A"]["antall"], 159.5)
        self.assertAlmostEqual(b.realisert, 1405 - 5 * 159.5)
        self.assertEqual(b.kurtasje, 285)

    def test_stopper_oversalg_og_negative_kontanter(self):
        inn = tr(1, "2026-01-01", "INNSKUDD", 1000)
        with self.assertRaises(Feil):
            spill_av([inn, tr(2, "2026-01-02", "KJOP", 1001, "A", 1, 1001)])
        with self.assertRaises(Feil):
            spill_av([inn, tr(2, "2026-01-02", "KJOP", 100, "A", 1, 100), tr(3, "2026-01-03", "SALG", 200, "A", 2, 100)])

    def test_splitt_gir_uendret_verdi(self):
        # 10 aksjer til 500 blir 50 til 100. Kildens gamle kurser er justert ned til 100.
        tx = [tr(1, "2026-01-01", "INNSKUDD", 5000), tr(2, "2026-01-01", "KJOP", 5000, "A", 10, 500)]
        k = {"A": {"2026-01-01": 100, "2026-01-02": 100, "2026-01-03": 100}, "I": {"2026-01-01": 50, "2026-01-02": 55, "2026-01-03": 60}}
        h = historikk(tx, k, {"A": [("2026-01-02", 5.0)]}, "I", "2026-01-03")
        self.assertEqual([x["verdi"] for x in h], [5000, 5000, 5000])
        self.assertAlmostEqual(h[-1]["indeks"], 120)

    def test_innskudd_og_uttak_er_ikke_avkastning(self):
        k = {"A": {"2026-01-01": 100, "2026-01-02": 110, "2026-01-05": 121}, "I": {"2026-01-01": 1, "2026-01-02": 1, "2026-01-05": 1}}
        tx = [tr(1, "2026-01-01", "INNSKUDD", 1000), tr(2, "2026-01-01", "KJOP", 1000, "A", 10, 100),
              tr(3, "2026-01-02", "INNSKUDD", 1100), tr(4, "2026-01-02", "KJOP", 1100, "A", 10, 110)]
        h = historikk(tx, k, {}, "I", "2026-01-05")
        # Dag 2: 2200 / (1000 + 1100). Dag 3: +10 %.
        self.assertAlmostEqual(h[-1]["portefolje"], 100 * 2200 / 2100 * 1.1, places=2)
        ut = historikk([tr(1, "2026-01-01", "INNSKUDD", 1000), tr(2, "2026-01-02", "UTTAK", 1000)], k, {}, "I", "2026-01-05")
        self.assertEqual(ut[-1]["portefolje"], 100)

    def test_risiko_lik_indeks_gir_beta_en(self):
        s = {f"2026-{m:02d}-{d:02d}": 100 + (m * d) % 7 for m in range(1, 5) for d in range(1, 29)}
        r = risiko({"A": 1.0}, {"A": s, "I": s}, "I")
        self.assertAlmostEqual(r["beta"], 1)
        self.assertAlmostEqual(risiko({"A": .5}, {"A": s, "I": s}, "I")["beta"], .5)
        self.assertAlmostEqual(storste_fall([1, 2, 1, 3]), -.5)

    def test_utbytte_krever_eie_for_exdato(self):
        u = [{"ticker": "A", "exdato": "2026-02-01", "belop": 2.0}]
        for dag, ventet in (("2026-01-31", 1), ("2026-02-01", 0)):
            self.assertEqual(len(utbytteforslag([tr(1, dag, "KJOP", 100, "A", 10, 10)], u, {}, set(), "2026-03-01")), ventet)
        tx = [tr(1, "2026-01-01", "KJOP", 100, "A", 10, 10), tr(2, "2026-02-12", "UTBYTTE", 20, "A")]
        self.assertEqual(utbytteforslag(tx, u, {}, set(), "2026-03-01"), [])
        # Kjøpt før 5:1-splitt: 10 aksjer teller som 50 mot justert utbytte.
        f = utbytteforslag(tx[:1], u, {"A": [("2026-01-15", 5.0)]}, set(), "2026-03-01")
        self.assertEqual(f[0]["belop"], 100)


class MedDatabase(unittest.TestCase):
    def setUp(self):
        self.mappe = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.mappe.name) / "t.db")
        self.db.lagre_marked("EQNR", {"kurs": [("2026-12-22", 380.0), ("2026-12-23", 384.0)], "utbytte": [], "splitt": []})
        self.db.lagre_marked("KOG", {"kurs": [("2025-01-02", 100.0), ("2026-12-23", 400.0)], "utbytte": [], "splitt": [("2025-06-01", 5.0)]})

    def tearDown(self):
        self.mappe.cleanup()

    def kjor(self, tekst):
        t = Tolk(self.db, "2026-12-26")
        rader, info = t.tolk(tekst)
        t.lagre(rader)
        return rader, info


class Kommando(MedDatabase):
    def test_tall(self):
        self.assertEqual(tall("1 234,50"), 1234.5)
        self.assertEqual(tall("1.234,50"), 1234.5)
        self.assertEqual(tall("384.10"), 384.1)
        for s in ("100.000", "abc", "", "1e5", "nan"):
            with self.assertRaises(Feil):
                tall(s)

    def test_kjop_for_belop_holder_seg_innenfor(self):
        self.kjor("innskudd 100 000")
        r, info = self.kjor("k eqnr 12000kr")
        self.assertEqual((r[0]["antall"], r[0]["kurtasje"]), (31, 95))
        self.assertLessEqual(r[0]["belop"], 12000)
        self.assertAlmostEqual(info["kontanter_etter"], 100000 - 31 * 384 - 95)

    def test_kurtasje_over_minstepris(self):
        self.assertEqual(Tolk(self.db).kurtasje(400000), 200)

    def test_selg_alt_dato_og_egen_kurtasje(self):
        self.kjor("innskudd 50000 01.12.2026\nEQNR 50 285 02.12.2026 g79")
        r, _ = self.kjor("s equinor alt 390")
        self.assertEqual((r[0]["antall"], r[0]["belop"]), (50, 50 * 390 - 95))
        self.assertEqual(spill_av(self.db.transaksjoner()).pos, {})

    def test_kurs_for_splitt_er_ujustert(self):
        self.kjor("innskudd 50000 01.01.2025")
        r, _ = self.kjor("k KOG 10 02.01.2025")
        self.assertEqual(r[0]["kurs"], 500)
        r, _ = self.kjor("s KOG alt")
        self.assertEqual(r[0]["antall"], 50)

    def test_tabell_og_duplikater(self):
        self.kjor("innskudd 50000 01.12.2026")
        fil = "Handelsdato;Transaksjonstype;Verdipapir;Antall;Kurs;Kurtasje\n02.12.2026;Kjøpt;Equinor;10;300,50;95,00\n"
        r, _ = self.kjor(fil)
        self.assertEqual(r[0]["belop"], 3100)
        with self.assertRaisesRegex(Feil, "registrert fra før"):
            self.kjor(fil)

    def test_feilmeldinger_og_ingen_delvis_lagring(self):
        for t in ("k XYZ 10", "k EQNR", "k EQNR 0", "innskudd 100 31.02.2026", "innskudd 1 01.01.2030", "s EQNR alt", "innskudd -5",
                  "k EQNR 1 2 3", "innskudd 1000\nk EQNR 500"):
            with self.assertRaises(Feil, msg=t):
                self.kjor(t)
        self.assertEqual(self.db.transaksjoner(), [])

    def test_varsler(self):
        self.kjor("innskudd 100000")
        r, _ = Tolk(self.db, "2026-12-26").tolk("k EQNR 5 500")
        self.assertEqual(len(r[0]["varsler"]), 2)  # avvikende kurs og høy kurtasje


class Yahoo(unittest.TestCase):
    def test_tolker_svar_og_hopper_over_hull(self):
        svar = {"chart": {"result": [{"meta": {"currency": "NOK", "gmtoffset": 3600}, "timestamp": [1766476800, 1766563200],
                "indicators": {"quote": [{"close": [None, 10.0]}]}, "events": {"splits": {"x": {"date": 1766563200, "numerator": 5, "denominator": 1}}}}]}}
        self.assertEqual(marked.tolk(svar), {"kurs": [("2025-12-24", 10.0)], "volum": [], "utbytte": [], "splitt": [("2025-12-24", 5.0)]})
        svar["chart"]["result"][0]["meta"]["currency"] = "USD"
        with self.assertRaises(ValueError):
            marked.tolk(svar)

    def test_feil_beholder_gamle_kurser(self):
        with tempfile.TemporaryDirectory() as m:
            db = Database(Path(m) / "t.db")
            db.lagre_marked("DNB", {"kurs": [("2026-01-01", 1.0)], "utbytte": [], "splitt": []})
            with mock.patch.object(marked, "hent_kurser", side_effect=OSError("nede")):
                self.assertEqual(len(marked.oppdater(db)), len(UNIVERS) + 1)
            self.assertEqual(db.kurser()["DNB"], {"2026-01-01": 1.0})


class Server(MedDatabase):
    def setUp(self):
        super().setUp()
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), None)
        self.port = self.s.server_address[1]
        self.s.RequestHandlerClass = server.lag_handler(server.App(self.db), self.port)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()

    def tearDown(self):
        self.s.shutdown()
        self.s.server_close()
        super().tearDown()

    def kall(self, sti, data=None, **hode):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("POST" if data is not None else "GET", sti, json.dumps(data) if data is not None else None,
                  {"Content-Type": "application/json", **hode})
        r = c.getresponse()
        kropp = r.read().decode("utf-8-sig")
        c.close()
        return r.status, json.loads(kropp) if "json" in r.getheader("Content-Type") else kropp

    def test_hele_flyten(self):
        self.assertEqual(self.kall("/api/tilstand")[1]["total"], 0)
        for t in ("innskudd 100000", "k EQNR 40 384"):
            rader = self.kall("/api/tolk", {"tekst": t})[1]["rader"]
            self.assertEqual(self.kall("/api/lagre", {"rader": rader})[0], 200)
        s = self.kall("/api/tilstand")[1]
        self.assertAlmostEqual(s["total"], 99905)
        self.assertEqual(s["beholdning"][0]["antall"], 40)
        self.assertIn("EQNR er 15 %", s["varsler"][0])
        self.assertIn("Kontanter stemmer", self.kall("/api/tolk", {"tekst": f"avstem {100000 - 40 * 384 - 95}"})[1]["melding"])
        self.assertEqual(self.kall("/api/slett", {"id": 1})[0], 400)  # kjøpet trenger innskuddet
        self.assertIn("EQNR;40,0;384,0", self.kall("/api/eksport.csv")[1])
        self.assertEqual(self.kall("/api/angre", {})[0], 200)
        self.assertEqual(self.kall("/api/tilstand")[1]["total"], 100000)

    def test_bokfor_alle_utbytter(self):
        self.db.lagre_marked("EQNR", {"kurs": [], "utbytte": [("2026-05-13", 4.0), ("2026-08-13", 3.5)], "splitt": []})
        for t in ("innskudd 100000 2.1.2026", "k EQNR 40 384 5.1.2026"):
            rader = self.kall("/api/tolk", {"tekst": t})[1]["rader"]
            self.assertEqual(self.kall("/api/lagre", {"rader": rader})[0], 200)
        venter = self.kall("/api/tilstand")[1]["utbytteforslag"]
        self.assertEqual([u["belop"] for u in venter], [160, 140])
        feil = [venter[0], {**venter[1], "belop": 999}]
        for alle in (feil, []):  # ingenting lagres når noe ikke stemmer med det som ble vist
            self.assertEqual(self.kall("/api/utbytte", {"alle": alle})[0], 400)
        self.assertEqual(len(self.kall("/api/tilstand")[1]["utbytteforslag"]), 2)
        self.assertEqual(self.kall("/api/utbytte", {"alle": venter})[1], {"antall": 2})
        s = self.kall("/api/tilstand")[1]
        self.assertEqual((s["utbytteforslag"], s["utbytte"]), ([], 300))
        self.assertEqual(self.kall("/api/utbytte", {"alle": venter})[0], 400)  # kan ikke bokføres to ganger

    def test_avviser_andre_nettsider(self):
        self.assertEqual(self.kall("/api/angre", {}, Origin="http://ond.example")[0], 403)
        self.assertEqual(self.kall("/api/tilstand", Host="ond.example")[0], 403)
        self.assertEqual(self.kall("/../db.py")[0], 404)


if __name__ == "__main__":
    unittest.main()
