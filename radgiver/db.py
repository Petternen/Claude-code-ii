"""Lagring i én lokal SQLite-fil."""
import datetime as dt
import sqlite3
from contextlib import contextmanager
from pathlib import Path

# (ticker, navn, sektor, ask). ask=0: selskapet er registrert utenfor EØS.
UNIVERS = [
    ("EQNR", "Equinor", "Energi", 1), ("DNB", "DNB Bank", "Finans", 1),
    ("KOG", "Kongsberg Gruppen", "Industri", 1), ("AKRBP", "Aker BP", "Energi", 1),
    ("NHY", "Norsk Hydro", "Materialer", 1), ("MOWI", "Mowi", "Konsum", 1),
    ("STB", "Storebrand", "Finans", 1), ("TEL", "Telenor", "Telekom", 1),
    ("SUBC", "Subsea 7", "Energi", 1), ("YAR", "Yara International", "Materialer", 1),
    ("ORK", "Orkla", "Konsum", 1), ("SB1NO", "SpareBank 1 Sør-Norge", "Finans", 1),
    ("GJF", "Gjensidige Forsikring", "Finans", 1), ("VAR", "Vår Energi", "Energi", 1),
    ("FRO", "Frontline", "Industri", 1), ("SALM", "SalMar", "Konsum", 1),
    ("VEND", "Vend Marketplaces", "Teknologi", 1), ("NOD", "Nordic Semiconductor", "Teknologi", 1),
    ("AKER", "Aker", "Finans", 1), ("KMAR", "Kongsberg Maritime", "Industri", 1),
    ("TGS", "TGS", "Energi", 1), ("HAFNI", "Hafnia", "Industri", 0),
    ("BWLPG", "BW LPG", "Energi", 0), ("PROT", "Protector Forsikring", "Finans", 1),
    # Resten av utvalget. Aksjer som har falt kraftig er med med vilje, ellers blir testen for pen.
    ("TOM", "Tomra Systems", "Industri", 1), ("BAKKA", "Bakkafrost", "Konsum", 0),
    ("LSG", "Lerøy Seafood", "Konsum", 1), ("AUSS", "Austevoll Seafood", "Konsum", 1),
    ("GSF", "Grieg Seafood", "Konsum", 1), ("WWI", "Wilh. Wilhelmsen Holding", "Industri", 1),
    ("WAWI", "Wallenius Wilhelmsen", "Industri", 1), ("HAUTO", "Höegh Autoliners", "Industri", 1),
    ("MPCC", "MPC Container Ships", "Industri", 1), ("KIT", "Kitron", "Teknologi", 1),
    ("ATEA", "Atea", "Teknologi", 1), ("BWO", "BW Offshore", "Energi", 1),
    ("DNO", "DNO", "Energi", 1), ("ELK", "Elkem", "Materialer", 1),
    ("ELO", "Elopak", "Materialer", 1), ("ENTRA", "Entra", "Eiendom", 1),
    ("NAS", "Norwegian Air Shuttle", "Industri", 1), ("NEL", "Nel", "Industri", 1),
    ("SCATC", "Scatec", "Kraft", 1), ("SPOL", "SpareBank 1 Østlandet", "Finans", 1),
    ("MING", "SpareBank 1 SMN", "Finans", 1), ("NONG", "SpareBank 1 Nord-Norge", "Finans", 1),
    ("AFG", "AF Gruppen", "Industri", 1), ("VEI", "Veidekke", "Industri", 1),
    ("BONHR", "Bonheur", "Industri", 1), ("ODL", "Odfjell Drilling", "Energi", 0),
    ("PLSV", "Paratus Energy Services", "Energi", 0), ("BORR", "Borr Drilling", "Energi", 0),
    ("HEX", "Hexagon Composites", "Industri", 1), ("AKSO", "Aker Solutions", "Energi", 1),
    ("KID", "Kid", "Konsum", 1), ("EPR", "Europris", "Konsum", 1),
    ("SATS", "Sats", "Konsum", 1), ("MEDI", "Medistim", "Helse", 1),
    ("PHO", "Photocure", "Helse", 1), ("SNI", "Stolt-Nielsen", "Industri", 0),
    ("ODF", "Odfjell", "Industri", 1), ("BEWI", "BEWI", "Materialer", 1),
    ("NORBT", "Norbit", "Teknologi", 1), ("BOUV", "Bouvet", "Teknologi", 1),
    ("LINK", "LINK Mobility", "Teknologi", 1), ("AUTO", "AutoStore", "Industri", 0),
    ("DOFG", "DOF Group", "Energi", 1), ("SOFF", "Solstad Offshore", "Energi", 1),
    ("OKEA", "OKEA", "Energi", 1), ("PEN", "Panoro Energy", "Energi", 1),
    ("PNOR", "PetroNor E&P", "Energi", 1), ("ABG", "ABG Sundal Collier", "Finans", 1),
    ("B2I", "B2 Impact", "Finans", 1), ("IDEX", "IDEX Biometrics", "Teknologi", 1), ("NYKD", "Nykode Therapeutics", "Helse", 1),
    ("NORCO", "Norconsult", "Industri", 1), ("MULTI", "Multiconsult", "Industri", 1),
    ("KCC", "Klaveness Combination Carriers", "Industri", 1), ("PARB", "Pareto Bank", "Finans", 1),
    ("PUBLI", "Public Property Invest", "Eiendom", 1), ("CMBTO", "CMB.Tech", "Industri", 1),
    ("ACR", "Axactor", "Finans", 1), ("ENDUR", "Endúr", "Industri", 1),
    ("NRC", "NRC Group", "Industri", 1), ("VOW", "Vow", "Industri", 1),
    ("SBO", "Selvaag Bolig", "Eiendom", 1),
]
INDEKS = "OSEBX"

SKJEMA = """
CREATE TABLE IF NOT EXISTS instrument(ticker TEXT PRIMARY KEY, navn TEXT, sektor TEXT, ask INTEGER);
CREATE TABLE IF NOT EXISTS kurs(ticker TEXT, dato TEXT, slutt REAL, PRIMARY KEY(ticker, dato));
CREATE TABLE IF NOT EXISTS volum(ticker TEXT, dato TEXT, antall REAL, PRIMARY KEY(ticker, dato));
CREATE TABLE IF NOT EXISTS regnskap(ticker TEXT, type TEXT, periode TEXT, verdi REAL, valuta TEXT, PRIMARY KEY(ticker, type, periode));
CREATE TABLE IF NOT EXISTS valuta(kode TEXT, dato TEXT, kurs REAL, PRIMARY KEY(kode, dato));
CREATE TABLE IF NOT EXISTS utbytte(ticker TEXT, exdato TEXT, belop REAL, PRIMARY KEY(ticker, exdato));
CREATE TABLE IF NOT EXISTS splitt(ticker TEXT, dato TEXT, faktor REAL, PRIMARY KEY(ticker, dato));
CREATE TABLE IF NOT EXISTS transaksjon(
  id INTEGER PRIMARY KEY AUTOINCREMENT, dato TEXT NOT NULL, type TEXT NOT NULL, ticker TEXT,
  antall REAL, kurs REAL, kurtasje REAL NOT NULL DEFAULT 0, belop REAL NOT NULL,
  slettet INTEGER NOT NULL DEFAULT 0, opprettet TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS utbytte_avvist(ticker TEXT, exdato TEXT, PRIMARY KEY(ticker, exdato));
CREATE TABLE IF NOT EXISTS innstilling(navn TEXT PRIMARY KEY, verdi TEXT);
"""


class Database:
    def __init__(self, sti):
        self.sti, self._cache = Path(sti), {}
        self.sti.parent.mkdir(parents=True, exist_ok=True)
        with self.kobling() as c:
            c.executescript(SKJEMA)
            c.executemany("INSERT OR IGNORE INTO instrument VALUES(?,?,?,?)", UNIVERS)
            c.executemany("INSERT OR IGNORE INTO innstilling VALUES(?,?)",
                          [("kurtasje_min", "95"), ("kurtasje_pst", "0.05")])

    @contextmanager
    def kobling(self):
        c = sqlite3.connect(self.sti, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def les(self, sql, *arg):
        with self.kobling() as c:
            return [dict(r) for r in c.execute(sql, arg)]

    def skriv(self, sql, *arg):
        with self.kobling() as c:
            return c.execute(sql, arg).lastrowid

    def innstilling(self, navn, standard=None):
        r = self.les("SELECT verdi FROM innstilling WHERE navn=?", navn)
        return r[0]["verdi"] if r else standard

    def sett(self, navn, verdi):
        self.skriv("INSERT OR REPLACE INTO innstilling VALUES(?,?)", navn, str(verdi))

    def instrumenter(self):
        return {r["ticker"]: r for r in self.les("SELECT * FROM instrument ORDER BY ticker")}

    def transaksjoner(self):
        return self.les("SELECT * FROM transaksjon WHERE slettet=0 ORDER BY dato, id")

    def _serier(self, tabell):
        """Ligger i minnet til kursene hentes på nytt."""
        if tabell not in self._cache:
            ut = {}
            with self.kobling() as c:
                c.row_factory = None
                for t, d, v in c.execute(f"SELECT * FROM {tabell} ORDER BY dato"):
                    ut.setdefault(t, {})[d] = v
            self._cache[tabell] = ut
        return self._cache[tabell]

    def kurser(self):
        return self._serier("kurs")

    def volum(self):
        return self._serier("volum")

    def valuta(self):
        return self._serier("valuta")

    def splitter(self):
        ut = {}
        for r in self.les("SELECT * FROM splitt ORDER BY dato"):
            ut.setdefault(r["ticker"], []).append((r["dato"], r["faktor"]))
        return ut

    def lagre_marked(self, ticker, data):
        """Bytter hele historikken, siden kursleverandøren justerer bakover ved splitt."""
        with self.kobling() as c:
            for tabell, rader in (("kurs", data["kurs"]), ("utbytte", data["utbytte"]), ("splitt", data["splitt"]),
                                  ("volum", data.get("volum", []))):
                c.execute(f"DELETE FROM {tabell} WHERE ticker=?", (ticker,))
                c.executemany(f"INSERT OR REPLACE INTO {tabell} VALUES(?,?,?)", [(ticker, d, v) for d, v in rader])
        self._cache = {}

    def lagre_regnskap(self, regnskap, valuta):
        """Bare det som kom med i svaret byttes. Gamle perioder beholdes."""
        with self.kobling() as c:
            c.executemany("INSERT OR REPLACE INTO regnskap VALUES(:ticker,:type,:periode,:verdi,:valuta)", regnskap)
            c.executemany("INSERT OR REPLACE INTO valuta VALUES(?,?,?)", [(k, d, v) for k, s in valuta.items() for d, v in s.items()])
        self._cache = {}

    def sikkerhetskopi(self, behold=30):
        mappe = self.sti.parent / "backup"
        mappe.mkdir(exist_ok=True)
        mal = mappe / f"{self.sti.stem}-{dt.date.today()}.db"
        if not mal.exists():
            a, b = sqlite3.connect(self.sti), sqlite3.connect(mal)
            try:
                a.backup(b)
            finally:
                a.close(); b.close()
        for gammel in sorted(mappe.glob(f"{self.sti.stem}-*.db"))[:-behold]:
            gammel.unlink()
