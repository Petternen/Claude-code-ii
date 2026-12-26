import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radgiver import papir, server, varsler
from radgiver.kommando import Tolk
from tests.test_strategier import Papir


class Varsler(Papir):
    test_daglig_og_samlet_kjoring_gir_samme_svar = test_laaste_valg_brukes_og_venter_paa_manglende_kurs = None

    def setUp(self):
        self.mappe = tempfile.TemporaryDirectory()
        self.addCleanup(self.mappe.cleanup)
        p = mock.patch.object(papir, "LAAST", Path("finnes-ikke"))
        p.start()
        self.addCleanup(p.stop)

    def runde(self, db, idag):
        sendt = []
        with mock.patch.object(server, "i_dag", return_value=idag):
            papir.kjor(db, idag)
            varsler.kjor(db, server.tilstand(db), idag, lambda *a: sendt.append(a))
        return sendt

    def test_rapport_etter_hel_uke_og_bare_en_gang(self):
        db = self.lag(self.mappe.name, "2026-12-25")
        varsler.klargjor(db)
        self.runde(db, "2026-12-26")
        self.assertEqual(varsler.hent(db)["rapporter"], [])
        self.fyll(db, "2027-01-01")
        self.assertEqual(varsler.uker("2026-12-23", "2027-01-01"), [])  # fredagen er ikke ferdig
        sendt = self.runde(db, "2027-01-02")
        self.assertEqual(len(sendt), 1)
        r = varsler.hent(db)["rapporter"]
        self.assertEqual([(x["uke"], x["fra"], len(x["strategier"])) for x in r], [(53, "2026-12-28", 10)])
        self.assertIsNone(r[0]["egen"])
        self.assertEqual(self.runde(db, "2027-01-02"), [])
        h = {x["navn"]: x["historikk"] for x in papir.oversikt(db)["strategier"]}
        for x in r[0]["strategier"]:
            self.assertAlmostEqual(x["uke"], h[x["navn"]][-1]["portefolje"] / next(d["portefolje"] for d in h[x["navn"]][::-1] if d["dato"] < "2026-12-28") - 1)
        json.dumps(varsler.hent(db))

    def test_kursfall_og_portefoljefall_varsles_en_gang(self):
        db = self.lag(self.mappe.name, "2027-01-08")
        varsler.klargjor(db)
        t = Tolk(db, "2027-01-09")
        t.lagre(t.tolk("innskudd 100000 04.01.2027\nk EQNR 95000kr 05.01.2027")[0])
        self.runde(db, "2027-01-09")
        k = dict(db.kurser()["EQNR"])
        siste = list(k.values())[-1]
        k |= {"2027-01-11": siste * 0.7}
        db.lagre_marked("EQNR", {"kurs": list(k.items()), "utbytte": [], "splitt": []})
        db.lagre_marked("OSEBX", {"kurs": [*db.kurser()["OSEBX"].items(), ("2027-01-11", 100)], "utbytte": [], "splitt": []})
        self.assertEqual(len(self.runde(db, "2027-01-11")), 1)
        tekster = [v["tekst"] for v in varsler.hent(db)["varsler"] if v["viktig"]]
        self.assertTrue(any("falt −30,0 %" in x for x in tekster), tekster)
        self.assertTrue(any("full gjennomgang" in x for x in tekster), tekster)
        self.assertEqual(self.runde(db, "2027-01-11"), [])

    def test_skrivebordsvarsel_legger_ikke_tekst_i_kommandoen(self):
        for system in ("win32", "darwin"):
            with mock.patch.object(varsler.sys, "platform", system), mock.patch.object(varsler.subprocess, "Popen") as p:
                varsler.skrivebord("T", "'; Remove-Item x")
                self.assertNotIn("Remove-Item", " ".join(p.call_args[0][0]))
                self.assertEqual(p.call_args[1]["env"]["VARSEL_TEKST"], "'; Remove-Item x")

    def test_autostart(self):
        s = varsler.oppstartsskript(r"C:\Program Files\Python\pythonw.exe", r"C:\Bø\app", r"C:\Bø\app\data")
        self.assertIn(r's.Run """C:\Program Files\Python\pythonw.exe"" -m radgiver --uten-nettleser --data ""C:\Bø\app\data""", 0, False', s)
        fil = Path(self.mappe.name) / "P.vbs"
        with mock.patch.object(varsler, "_oppstartsfil", return_value=fil):
            self.assertFalse(varsler.autostart())
            self.assertTrue(varsler.autostart(True, "d"))
            self.assertFalse(varsler.autostart(False))
        self.assertTrue(varsler.autostart() in (None, True, False))


if __name__ == "__main__":
    unittest.main()
