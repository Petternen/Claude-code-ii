"""Papirhandel fremover: ti porteføljer på 100 000 kr, låst fra 23.12.2026."""
import datetime as dt
import json
from pathlib import Path

from .db import INDEKS
from .portefolje import historikk, storste_fall, utbytteforslag
from .strategier import KAPITAL, STRATEGIER, Lop, Marked

STARTDAG = "2026-12-23"
LAAST = Path(__file__).parent / "startvalg.json"  # valgene ble tatt før første handelsdag og ligger i git
RESULTAT = Path(__file__).parent / "historisk.json"

SKJEMA = """
CREATE TABLE IF NOT EXISTS strategi_transaksjon(
  id INTEGER PRIMARY KEY AUTOINCREMENT, strategi TEXT NOT NULL, dato TEXT NOT NULL, type TEXT NOT NULL, ticker TEXT,
  antall REAL, kurs REAL, kurtasje REAL, belop REAL, opprettet TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS strategi_beslutning(
  strategi TEXT, dato TEXT, maal TEXT, opprettet TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(strategi, dato));
CREATE TABLE IF NOT EXISTS strategi_tilstand(strategi TEXT PRIMARY KEY, siste TEXT, venter TEXT);
"""


def marked_fra_db(db):
    return Marked(db.kurser(), db.volum(), db.les("SELECT * FROM utbytte"), db.splitter(), db.les("SELECT * FROM regnskap"),
                  db.valuta(), db.instrumenter(), INDEKS)


def kjor(db, idag=None):
    """Tar igjen alle børsdager siden sist. Dagen i dag venter til den er helt ferdig."""
    idag = idag or dt.date.today().isoformat()
    with db.kobling() as c:
        c.executescript(SKJEMA)
    m = marked_fra_db(db)
    dager = [d for d in m.dager if STARTDAG < d < idag]
    laast = json.loads(LAAST.read_text())["valg"] if LAAST.exists() else {}
    tilstand = {r["strategi"]: r for r in db.les("SELECT * FROM strategi_tilstand")}
    if STARTDAG not in m.dager:
        return
    for s in STRATEGIER:
        t = tilstand.get(s.id)
        transer = db.les("SELECT * FROM strategi_transaksjon WHERE strategi=? ORDER BY dato, id", s.id)
        if t:
            lop = Lop(s, m, transer, json.loads(t["venter"]), t["siste"])
        else:
            lop = Lop(s, m)
            lop.start(STARTDAG, laast.get(s.id))
        # Utbytte som kilden la inn for sent
        sene = utbytteforslag(transer, db.les("SELECT * FROM utbytte WHERE exdato>?", STARTDAG), m.splitter, set(), lop.siste)
        for u in sene:
            lop._bokfor(dato=u["exdato"], type="UTBYTTE", ticker=u["ticker"], belop=u["belop"])
        for d in dager:
            if d <= lop.siste:
                continue
            aktuelle = set(lop.bok.pos) | set(lop.venter or [])
            mangler = [x for x in aktuelle if m.tr[x][0][-1] < d]
            if mangler and (dt.date.fromisoformat(idag) - dt.date.fromisoformat(d)).days <= 5:
                break  # vent på kurser i stedet for å handle på gamle
            lop.dag(d)
        with db.kobling() as c:
            c.executemany("INSERT INTO strategi_transaksjon(strategi,dato,type,ticker,antall,kurs,kurtasje,belop) "
                          "VALUES(:strategi,:dato,:type,:ticker,:antall,:kurs,:kurtasje,:belop)", [{"strategi": s.id, **x} for x in lop.transer])
            c.executemany("INSERT OR IGNORE INTO strategi_beslutning(strategi,dato,maal) VALUES(?,?,?)",
                          [(s.id, d, json.dumps(v)) for d, v in lop.beslutninger])
            c.execute("INSERT OR REPLACE INTO strategi_tilstand VALUES(?,?,?)", (s.id, lop.siste, json.dumps(lop.venter)))


def oversikt(db):
    with db.kobling() as c:
        c.executescript(SKJEMA)
    kurser, splitter, ut = db.kurser(), db.splitter(), []
    alle = {}
    for t in db.les("SELECT * FROM strategi_transaksjon ORDER BY dato, id"):
        alle.setdefault(t["strategi"], []).append(t)
    valg = {}
    for b in db.les("SELECT * FROM strategi_beslutning ORDER BY dato"):
        valg.setdefault(b["strategi"], []).append({"dato": b["dato"], "aksjer": json.loads(b["maal"])})
    tilstand = {r["strategi"]: r for r in db.les("SELECT * FROM strategi_tilstand")}
    for s in STRATEGIER:
        if s.id not in tilstand:
            continue
        h = historikk(alle[s.id], kurser, splitter, INDEKS, tilstand[s.id]["siste"])
        ut.append({"id": s.id, "navn": s.navn, "ide": s.ide, "verdi": h[-1]["verdi"], "avkastning": h[-1]["portefolje"] / 100 - 1,
                   "indeks": h[-1]["indeks"] / 100 - 1, "fall": storste_fall([x["portefolje"] for x in h]),
                   "kurtasje": sum(t["kurtasje"] or 0 for t in alle[s.id]), "handler": sum(t["type"] in ("KJOP", "SALG") for t in alle[s.id]),
                   "venter": json.loads(tilstand[s.id]["venter"]) is not None, "valg": valg.get(s.id, [])[-6:][::-1], "historikk": h})
    ut.sort(key=lambda x: -x["avkastning"])
    return {"start": STARTDAG, "kapital": KAPITAL, "strategier": ut,
            "historisk": json.loads(RESULTAT.read_text(encoding="utf-8")) if RESULTAT.exists() else None}
