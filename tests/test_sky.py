import json
import time
import unittest
from unittest import mock

from radgiver import server, sky
from radgiver.kommando import Tolk
from radgiver.portefolje import Feil
from tests import test_app

PASSORD, VERT = "et langt passord 123", "min.example.com"


class Sky(test_app.Server):
    test_hele_flyten = test_bokfor_alle_utbytter = test_avviser_andre_nettsider = None

    def setUp(self):
        super().setUp()
        self.app = server.App(self.db)
        self.app.vert, self.app.innlogging = VERT, sky.Innlogging(self.db, PASSORD)
        self.s.RequestHandlerClass = server.lag_handler(self.app, self.port)

    def be(self, sti, data=None, okt=None, **h):
        return self.kall(sti, data, **{"Host": VERT, **({"Cookie": f"__Host-okt={okt}"} if okt else {}), **h})

    def test_alt_er_stengt_uten_innlogging(self):
        for sti in ("/api/tilstand", "/api/eksport.csv", "/api/ordre", "/api/rapport", "/app.js", "/finnes-ikke"):
            self.assertEqual(self.be(sti)[0], 401, sti)
        for sti in ("/api/lagre", "/api/angre", "/api/push", "/api/loggut", "/login"):
            self.assertEqual(self.be(sti, {})[0], 401, sti)
        self.assertEqual(self.be("/")[0], 303)
        self.assertEqual(self.be("/login")[0], 200)
        self.assertEqual(self.be("/api/tilstand", okt="gjett")[0], 401)
        self.assertEqual(self.kall("/helse", Host="kontroll")[0], 200)
        self.assertEqual(self.kall("/login", Host="annen.example")[0], 403)

    def test_innlogging_og_utlogging(self):
        self.assertEqual(self.be("/api/logginn", {"passord": "feil"})[0], 400)
        self.assertEqual(self.be("/api/logginn", {"passord": PASSORD}, Origin="https://ond.example")[0], 403)
        n = self.app.innlogging.logg_inn(PASSORD)
        self.assertEqual(self.be("/api/tilstand", okt=n)[0], 200)
        self.assertNotIn(n, json.dumps(self.db.les("SELECT * FROM okt")))
        self.assertEqual(self.be("/api/stopp", {}, okt=n)[0], 400)
        self.assertEqual(self.be("/api/tolk", {"tekst": "mobil a.b.ts.net"}, okt=n)[0], 400)
        self.assertEqual(self.be("/api/loggut", {}, okt=n)[0], 200)
        self.assertEqual(self.be("/api/tilstand", okt=n)[0], 401)

    def test_gjetting_utlop_og_nytt_passord(self):
        i = self.app.innlogging
        n = i.logg_inn(PASSORD)
        for _ in range(sky.FORSOK):
            with self.assertRaisesRegex(Feil, "Feil passord"):
                i.logg_inn("x")
        with self.assertRaisesRegex(Feil, "For mange"):
            i.logg_inn(PASSORD)
        self.assertTrue(i.gyldig(n))
        with mock.patch.object(sky.time, "time", return_value=time.time() + 91 * 86400):
            self.assertFalse(i.gyldig(n))
        self.assertTrue(sky.Innlogging(self.db, PASSORD).gyldig(n))
        self.assertFalse(sky.Innlogging(self.db, "et helt annet passord").gyldig(n))
        with self.assertRaises(SystemExit):
            sky.Innlogging(self.db, "kort")

    def test_eksport_kan_limes_inn_pa_ny_server(self):
        self.kjor("innskudd 50000 01.12.2026\nk EQNR 10 300,5 02.12.2026\nutb EQNR 12,5 03.12.2026\ns EQNR 4 310 04.12.2026\nuttak 100 05.12.2026")
        ut, for_ = self.app.eksport().lstrip("\ufeff"), self.db.transaksjoner()
        self.db.skriv("DELETE FROM transaksjon")
        self.kjor(ut)
        rens = lambda x: [{k: v for k, v in t.items() if k not in ("id", "opprettet")} for t in x]
        self.assertEqual(rens(self.db.transaksjoner()), rens(for_))

    def test_push(self):
        try:
            p = sky.Push(self.db, VERT)
        except ImportError:
            self.skipTest("pywebpush er ikke installert")
        self.assertEqual(p.nokkel, sky.Push(self.db, VERT).nokkel)
        n = {"p256dh": "x", "auth": "y"}
        for e in ("http://fcm.googleapis.com/a", "https://ond.example/a", "https://169.254.169.254/", "https://fcm.googleapis.com.ond.example/", "https://fcm.googleapis.com:99/"):
            with self.assertRaises(Feil, msg=e):
                p.meld_paa({"endpoint": e, "keys": n})
        from cryptography.hazmat.primitives import serialization as s
        from cryptography.hazmat.primitives.asymmetric import ec
        import base64
        b = lambda x: base64.urlsafe_b64encode(x).rstrip(b"=").decode()
        off = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(s.Encoding.X962, s.PublicFormat.UncompressedPoint)
        p.meld_paa({"endpoint": "https://web.push.apple.com/abc", "keys": {"p256dh": b(off), "auth": b(b"1" * 16)}})
        svar = mock.Mock(status_code=201, ok=True)
        with mock.patch("requests.post", return_value=svar) as post:
            p.send("T", "hemmelig tekst")
        self.assertNotIn(b"hemmelig", post.call_args.kwargs["data"])
        self.assertIn("vapid", str(post.call_args.kwargs["headers"]).lower())
        with mock.patch("requests.post", return_value=mock.Mock(status_code=410, ok=False, reason="Gone", text="")):
            p.send("T", "x")
        self.assertEqual(self.db.les("SELECT * FROM push"), [])


if __name__ == "__main__":
    unittest.main()
