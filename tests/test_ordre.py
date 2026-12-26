import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radgiver import ordre, papir, server
from radgiver.kommando import Tolk
from radgiver.portefolje import Feil
from tests import test_app, test_strategier


class Kurssteg(unittest.TestCase):
    def test_steg_og_limit(self):
        self.assertEqual(ordre.kurssteg([384.1, 385.0, 380.3]), 0.1)
        self.assertEqual(ordre.kurssteg([101.5, 102.0, 104.5]), 0.5)
        self.assertEqual(ordre.kurssteg([44.07, 44.1]), 0.01)
        self.assertEqual(ordre.limit(384.1, 0.1, True), 386.0)
        self.assertEqual(ordre.limit(384.1, 0.1, False), 382.2)


class Ordreliste(unittest.TestCase):
    def setUp(self):
        m = tempfile.TemporaryDirectory()
        self.addCleanup(m.cleanup)
        p = mock.patch.object(papir, "LAAST", Path("finnes-ikke"))
        p.start()
        self.addCleanup(p.stop)
        self.hjelp = test_strategier.Papir()
        self.db = self.hjelp.lag(m.name, "2026-12-23")
        self.app = server.App(self.db)
        self.idag = "2026-12-26"
        d = mock.patch.object(server, "i_dag", side_effect=lambda: self.idag)
        d.start()
        self.addCleanup(d.stop)
        papir.kjor(self.db, self.idag)

    def skriv(self, tekst):
        t = Tolk(self.db, self.idag)
        t.lagre(t.tolk(tekst)[0])

    def se(self):
        return ordre.oversikt(self.db, server.tilstand(self.db))

    def test_flyt_fra_forslag_til_bokfort(self):
        self.app.ny_plan(server.tilstand(self.db))
        self.assertEqual(self.se()["ordre"], [])  # ingen penger registrert
        self.skriv("innskudd 100000")
        o = self.se()
        self.assertTrue(o["utkast"])
        papirvalg = next(x for x in papir.oversikt(self.db)["strategier"] if x["id"] == "momentum")["valg"][0]["aksjer"]
        self.assertEqual([x["ticker"] for x in o["ordre"]], papirvalg)
        self.assertLessEqual(sum(x["belop"] for x in o["ordre"]), 100000)
        self.assertGreaterEqual(o["kontanter_etter"], 0)
        a, b = o["ordre"][:2]
        self.app.post("/api/ordre", {"ticker": a["ticker"], "status": "sendt"})
        self.app.post("/api/ordre", {"ticker": b["ticker"], "status": "avvist"})
        n = self.se()["ordre"]
        self.assertEqual((n[0]["status"], n[0]["antall"], n[0]["limit"]), ("sendt", a["antall"], a["limit"]))
        self.assertNotIn(b["ticker"], [x["ticker"] for x in n])
        self.skriv(f"k {a['ticker']} {a['antall']} {str(a['limit']).replace('.', ',')}")
        self.assertNotIn(a["ticker"], [x["ticker"] for x in self.se()["ordre"]])
        self.app.post("/api/ordre", {"nullstill": True})
        self.assertIn(b["ticker"], [x["ticker"] for x in self.se()["ordre"]])
        with self.assertRaises(Feil):
            self.app.post("/api/ordre", {"ticker": "FINNES", "status": "sendt"})

    def test_ny_plan_bare_i_vurderingsmaaneden(self):
        self.skriv("innskudd 100000")
        t = server.tilstand(self.db)
        self.assertTrue(self.app.ny_plan(t))
        self.assertFalse(self.app.ny_plan(t))
        self.hjelp.fyll(self.db, "2027-01-15")
        self.idag = "2027-01-16"
        self.assertTrue(self.app.ny_plan(server.tilstand(self.db)))
        self.assertEqual(self.se()["plan"], "2027-01-01")
        self.assertFalse(self.app.ny_plan(server.tilstand(self.db)))

    def test_salg_av_aksje_utenfor_strategien(self):
        self.app.ny_plan(server.tilstand(self.db))
        maal = ordre.siste_plan(self.db)["innhold"]["maal"]
        utenfor = next(t for t in test_strategier.INSTR if t not in maal)
        self.skriv(f"innskudd 100000\nk {utenfor} 50000kr")
        o = self.se()["ordre"]
        self.assertEqual((o[0]["type"], o[0]["ticker"]), ("SALG", utenfor))
        self.assertGreaterEqual(self.se()["kontanter_etter"], 0)

    def test_stopp_ved_stort_fall(self):
        self.skriv("innskudd 100000")
        t = server.tilstand(self.db)
        self.app.ny_plan(t)
        t["historikk"] = [{"dato": "2026-01-01", "portefolje": 100}, {"dato": "2026-12-23", "portefolje": 55}]
        o = ordre.oversikt(self.db, t)
        self.assertEqual((o["stopp"], o["ordre"]), ("2026-01-01", []))
        self.db.sett("bekreftet_fall", "2026-01-01")
        self.assertEqual(len(ordre.oversikt(self.db, t)["ordre"]), 8)

    def test_bytte_av_strategi(self):
        self.skriv("innskudd 100000")
        self.app.post("/api/innstilling", {"tekst": "strategi verdi"})
        self.assertEqual((self.se()["navn"], len(self.se()["ordre"])), ("Verdi", 8))
        with self.assertRaises(Feil):
            self.app.post("/api/tolk", {"tekst": "strategi tilfeldig"})


class Mobil(test_app.Server):
    test_hele_flyten = test_avviser_andre_nettsider = None

    def test_bare_valgt_tailscale_adresse_slipper_inn(self):
        vert = "min-pc.tail1.ts.net"
        self.assertEqual(self.kall("/api/tilstand", Host=vert)[0], 403)
        self.assertEqual(self.kall("/api/tolk", {"tekst": "mobil ond.example.com"})[0], 400)
        self.assertEqual(self.kall("/api/innstilling", {"tekst": "mobil " + vert})[0], 200)
        self.assertEqual(self.kall("/api/tilstand", Host=vert)[0], 200)
        self.assertEqual(self.kall("/api/angre", {}, Host=vert, Origin="https://ond.example")[0], 403)
        self.assertEqual(self.kall("/api/innstilling", {"tekst": "mobil av"}, Host=vert, Origin="https://" + vert)[0], 200)
        self.assertEqual(self.kall("/api/tilstand", Host=vert)[0], 403)


if __name__ == "__main__":
    unittest.main()
