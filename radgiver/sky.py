"""Det som trengs når appen ligger på nett: innlogging og pushvarsler."""
import hashlib
import hmac
import json
import secrets
import threading
import time
from urllib.parse import urlparse

from .portefolje import Feil

DAGER, FORSOK, VINDU, MIN_LENGDE = 90, 10, 900, 14
SKJEMA = """
CREATE TABLE IF NOT EXISTS okt(nokkel TEXT PRIMARY KEY, utloper REAL);
CREATE TABLE IF NOT EXISTS push(endepunkt TEXT PRIMARY KEY, innhold TEXT);
"""


def _hash(t):
    return hashlib.sha256(t.encode()).hexdigest()


class Innlogging:
    """Ett passord, tilfeldige økter. Bare hash av øktnøkkelen lagres."""

    def __init__(self, db, passord):
        if len(passord) < MIN_LENGDE:
            raise SystemExit(f"RADGIVER_PASSORD må ha minst {MIN_LENGDE} tegn")
        with db.kobling() as c:
            c.executescript(SKJEMA)
        self.db, self.salt, self.laas, self.feil = db, secrets.token_bytes(16), threading.Lock(), []
        self.fasit = self._scrypt(passord)
        # Bytter du passord, logges alle enheter ut.
        merke = db.innstilling("passordmerke")
        if not merke or not hmac.compare_digest(merke.split("$")[1], self._merke(passord, merke.split("$")[0])):
            salt = secrets.token_hex(16)
            db.sett("passordmerke", f"{salt}${self._merke(passord, salt)}")
            db.skriv("DELETE FROM okt")

    def _scrypt(self, p):
        return hashlib.scrypt(p.encode(), salt=self.salt, n=2 ** 14, r=8, p=1)

    @staticmethod
    def _merke(p, salt):
        return hashlib.scrypt(p.encode(), salt=salt.encode(), n=2 ** 14, r=8, p=1).hex()

    def logg_inn(self, passord):
        with self.laas:  # én om gangen, så gjetting verken går fort eller spiser minne
            naa = time.time()
            self.feil = [t for t in self.feil if t > naa - VINDU]
            if len(self.feil) >= FORSOK:
                raise Feil("For mange forsøk. Vent 15 minutter")
            if len(passord) > 200 or not hmac.compare_digest(self._scrypt(passord), self.fasit):
                self.feil.append(naa)
                raise Feil("Feil passord")
            self.feil = []
        nokkel = secrets.token_urlsafe(32)
        self.db.skriv("DELETE FROM okt WHERE utloper<?", naa)
        self.db.skriv("INSERT INTO okt VALUES(?,?)", _hash(nokkel), naa + DAGER * 86400)
        return nokkel

    def gyldig(self, nokkel):
        return bool(nokkel) and bool(self.db.les("SELECT 1 FROM okt WHERE nokkel=? AND utloper>?", _hash(nokkel), time.time()))

    def logg_ut(self, nokkel):
        self.db.skriv("DELETE FROM okt WHERE nokkel=?", _hash(nokkel or ""))


PUSHVERTER = ("fcm.googleapis.com", "updates.push.services.mozilla.com")
PUSHENDELSER = (".push.apple.com", ".notify.windows.com", ".push.services.mozilla.com")


class Push:
    """Varsler til telefon. Innholdet krypteres til enheten av pywebpush."""

    def __init__(self, db, vert):
        self.db, self.vert = db, vert
        with db.kobling() as c:
            c.executescript(SKJEMA)
        import base64

        from cryptography.hazmat.primitives import serialization as s
        from py_vapid import Vapid02
        pem = db.innstilling("vapid")
        if pem:
            self.vapid = Vapid02.from_pem(pem.encode())
        else:
            self.vapid = Vapid02()
            self.vapid.generate_keys()
            db.sett("vapid", self.vapid.private_pem().decode())
        raa = self.vapid.public_key.public_bytes(s.Encoding.X962, s.PublicFormat.UncompressedPoint)
        self.nokkel = base64.urlsafe_b64encode(raa).rstrip(b"=").decode()

    def meld_paa(self, a):
        u = urlparse(a["endpoint"])
        # Bare kjente varseltjenester, ellers kunne serveren lokkes til å kalle andre adresser.
        if u.scheme != "https" or u.port or not (u.hostname in PUSHVERTER or (u.hostname or "").endswith(PUSHENDELSER)):
            raise Feil("Ukjent varseltjeneste")
        rent = {"endpoint": a["endpoint"], "keys": {k: str(a["keys"][k]) for k in ("p256dh", "auth")}}
        self.db.skriv("INSERT OR REPLACE INTO push VALUES(?,?)", a["endpoint"], json.dumps(rent))

    def send(self, tittel, tekst):
        from pywebpush import WebPushException, webpush
        for r in self.db.les("SELECT * FROM push"):
            try:
                webpush(json.loads(r["innhold"]), json.dumps({"tittel": tittel, "tekst": tekst}), vapid_private_key=self.vapid,
                        vapid_claims={"sub": f"https://{self.vert}"}, ttl=86400, timeout=15)
            except WebPushException as e:
                if e.response is not None and e.response.status_code in (404, 410):
                    self.db.skriv("DELETE FROM push WHERE endepunkt=?", r["endepunkt"])
                else:
                    print("Push feilet:", e.response.status_code if e.response is not None else "ukjent")
            except OSError as e:
                print("Push feilet:", type(e).__name__)
