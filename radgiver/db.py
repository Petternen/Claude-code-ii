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
]
INDEKS = "OSEBX"

SKJEMA = """
CREATE TABLE IF NOT EXISTS instrument(ticker TEXT PRIMARY KEY, navn TEXT, sektor TEXT, ask INTEGER);
CREATE TABLE IF NOT EXISTS kurs(ticker TEXT, dato TEXT, slutt REAL, PRIMARY KEY(ticker, dato));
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
        self.sti = Path(sti)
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

    def kurser(self):
        ut = {}
        for r in self.les("SELECT * FROM kurs ORDER BY dato"):
            ut.setdefault(r["ticker"], {})[r["dato"]] = r["slutt"]
        return ut

    def splitter(self):
        ut = {}
        for r in self.les("SELECT * FROM splitt ORDER BY dato"):
            ut.setdefault(r["ticker"], []).append((r["dato"], r["faktor"]))
        return ut

    def lagre_marked(self, ticker, data):
        """Bytter hele historikken, siden kursleverandøren justerer bakover ved splitt."""
        with self.kobling() as c:
            for tabell, rader in (("kurs", data["kurs"]), ("utbytte", data["utbytte"]), ("splitt", data["splitt"])):
                c.execute(f"DELETE FROM {tabell} WHERE ticker=?", (ticker,))
                c.executemany(f"INSERT OR REPLACE INTO {tabell} VALUES(?,?,?)", [(ticker, d, v) for d, v in rader])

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
