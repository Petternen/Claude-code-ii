"""Varsler og ukesrapport. Alt lages lokalt av data appen allerede har."""
import datetime as dt
import json
import os
import subprocess
import sys

from . import meldinger, ordre, papir
from .portefolje import Kursoppslag

DAGSFALL, FALLGRENSER = -0.10, (-0.40, -0.25)
SKJEMA = """
CREATE TABLE IF NOT EXISTS varsel(nokkel TEXT PRIMARY KEY, dato TEXT, viktig INTEGER, tekst TEXT,
  sett INTEGER NOT NULL DEFAULT 0, sendt INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS rapport(uke TEXT PRIMARY KEY, innhold TEXT, opprettet TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def klargjor(db):
    with db.kobling() as c:
        c.executescript(SKJEMA)


def dag(d):
    return ".".join(reversed(d.split("-")))


def pst(x):
    return f"{x * 100:+.1f} %".replace(".", ",").replace("-", "−")


def navneliste(t):
    return " og ".join([", ".join(t[:-1]), t[-1]]) if len(t) > 1 else "".join(t)


def finn(db, s, idag):
    """Alle varsler som gjelder nå: (nøkkel, dato, viktig, tekst). Nøkkelen hindrer gjentakelser."""
    ut, kurser = [], db.kurser()
    fra = db.innstilling("varsel_dag") or s["kursdato"] or idag
    for r in s["beholdning"]:
        k = kurser.get(r["ticker"], {})
        d = list(k)
        utb = {u["exdato"]: u["belop"] for u in db.les("SELECT * FROM utbytte WHERE ticker=?", r["ticker"])}
        for i in range(max(1, len(d) - 15), len(d)):
            if d[i] >= fra and (e := (k[d[i]] + utb.get(d[i], 0)) / k[d[i - 1]] - 1) <= DAGSFALL:
                ut.append((f"dagsfall-{r['ticker']}-{d[i]}", d[i], 1, f"{r['navn']} falt {pst(e)} {dag(d[i])}. Sjekk nyhetene før du gjør noe"))
    h = s["historikk"]
    if h:
        topp = max(h, key=lambda x: x["portefolje"])
        fall = h[-1]["portefolje"] / topp["portefolje"] - 1
        for g in FALLGRENSER:
            if fall <= g:
                raad = "Planen sier stopp i nye kjøp til du har bekreftet strategien" if g == -0.40 else "Planen sier full gjennomgang av porteføljen"
                ut.append((f"fall{int(-g * 100)}-{topp['dato']}", idag, 1, f"Porteføljen er ned {pst(fall)} fra toppen {dag(topp['dato'])}. {raad}"))
                break
    for v in s["varsler"]:
        ut.append((f"grense-{v.split(' er ')[0]}-{idag[:7]}", idag, 0, v))
    for u in s["utbytteforslag"]:
        ut.append((f"utbytte-{u['ticker']}-{u['exdato']}", idag, 0, f"Utbytte fra {u['ticker']} (ex-dato {dag(u['exdato'])}) venter på godkjenning"))
    ut += meldinger.varsler(db, {r["ticker"] for r in s["beholdning"]}, idag)
    o = ordre.oversikt(db, s)
    if o["ordre"]:
        n = {t: sum(x["type"] == t for x in o["ordre"]) for t in ("SALG", "KJOP")}
        ut.append((f"ordre-{o['strategi']}-{o['plan']}", idag, 0, f"Ny ordreliste{' (utkast)' if o['utkast'] else ''} fra {o['navn']}: {n['SALG']} salg og {n['KJOP']} kjøp"))
    navn = {x.id: x.navn for x in papir.STRATEGIER}
    handler = {}
    for t in db.les("SELECT strategi,dato,type,ticker FROM strategi_transaksjon WHERE type IN('KJOP','SALG') AND dato>=? ORDER BY id", fra):
        handler.setdefault(t["dato"], {}).setdefault(t["strategi"], {}).setdefault(t["type"], []).append(t["ticker"])
    for d, per in handler.items():
        if len(per) > 4:
            tekst = f"{len(per)} strategier handlet {dag(d)}"
        else:
            tekst = f"Papirhandel {dag(d)}: " + ". ".join(
                f"{navn[i]} " + " og ".join(f"{o} {', '.join(h_[typ])}" for typ, o in (("SALG", "solgte"), ("KJOP", "kjøpte")) if typ in h_) for i, h_ in per.items())
        ut.append((f"handel-{d}", d, 0, tekst))
    if s["kursdato"] and (dt.date.fromisoformat(idag) - dt.date.fromisoformat(s["kursdato"])).days > 6:
        ut.append((f"gammel-{s['kursdato']}", idag, 1, f"Kursene er ikke oppdatert siden {dag(s['kursdato'])}. Kurskilden kan være nede"))
    return ut


def uker(start, idag, antall=8):
    """Mandager i hele, avsluttede uker etter startdatoen."""
    i, a = dt.date.fromisoformat(idag), dt.date.fromisoformat(start)
    man = a + dt.timedelta(7 - a.weekday())
    ut = []
    while man + dt.timedelta(4) < i:
        ut.append(man)
        man += dt.timedelta(7)
    return ut[-antall:]


def utvikling(h, for_, til):
    """Endring fra siste verdi før uken til siste verdi i uken."""
    a, b = [x for x in h if x["dato"] < for_], [x for x in h if x["dato"] <= til]
    if not a or not b or not a[-1]["indeks"] or not b[-1]["indeks"]:
        return None
    a, b = a[-1], b[-1]
    return {"uke": b["portefolje"] / a["portefolje"] - 1, "osebx": b["indeks"] / a["indeks"] - 1,
            "start": b["portefolje"] / 100 - 1, "start_osebx": b["indeks"] / 100 - 1, "verdi": b["verdi"]}


def lag_rapporter(db, s, idag):
    nye = []
    o = papir.oversikt(db)["strategier"]
    forste = [t["dato"] for t in s["transaksjoner"]] + ([papir.STARTDAG] if o else [])
    if not forste:
        return nye
    laget = {r["uke"] for r in db.les("SELECT uke FROM rapport")}
    kurser, instr = db.kurser(), db.instrumenter()
    opp = Kursoppslag(kurser)
    for man in uker(min(forste), idag):
        aar, nr, _ = man.isocalendar()
        uke, fra, til = f"{aar}-{nr:02d}", man.isoformat(), (man + dt.timedelta(6)).isoformat()
        if uke in laget:
            continue
        dager = [d for d in kurser.get("OSEBX", {}) if fra <= d <= til]
        gammel = (dt.date.fromisoformat(idag) - man).days > 11
        # Vent til også strategiene har behandlet ukens siste børsdag.
        if not dager or (not gammel and any(x["historikk"][-1]["dato"] < dager[-1] for x in o)):
            continue
        egne = [t for t in s["transaksjoner"] if fra <= t["dato"] <= til]
        aksjer = [{"ticker": t, "navn": instr[t]["navn"], "uke": b / a - 1} for t in {r["ticker"] for r in s["beholdning"]}
                  if (a := opp.paa(t, (man - dt.timedelta(1)).isoformat())) and (b := opp.paa(t, til))]
        strategier = []
        for x in o:
            u = utvikling(x["historikk"], fra, til)
            if u:
                strategier.append({"navn": x["navn"], **u, "valg": [v for v in x["valg"] if fra <= v["dato"] <= til]})
        strategier.sort(key=lambda x: -x["uke"])
        innhold = {"uke": nr, "aar": aar, "fra": fra, "til": dager[-1], "egen": utvikling(s["historikk"], fra, til),
                   "aksjer": sorted(aksjer, key=lambda x: -x["uke"]), "strategier": strategier,
                   "handler": [{k: t[k] for k in ("dato", "type", "ticker", "antall", "belop")} for t in egne]}
        if not innhold["egen"] and not strategier:
            continue
        db.skriv("INSERT INTO rapport(uke,innhold) VALUES(?,?)", uke, json.dumps(innhold))
        nye.append(innhold)
    return nye


def sammendrag(r):
    e = r["egen"]
    if e:
        return f"Uke {r['uke']}: porteføljen {pst(e['uke'])}, OSEBX {pst(e['osebx'])}"
    b = r["strategier"][0]
    return f"Uke {r['uke']}: best var {b['navn']} med {pst(b['uke'])}, OSEBX {pst(b['osebx'])}"


def kjor(db, s, idag=None, send=None):
    """Finner nye varsler, lager rapporter og sender ett samlet skrivebordsvarsel."""
    idag = idag or dt.date.today().isoformat()
    klargjor(db)
    nye = finn(db, s, idag)
    rapporter = lag_rapporter(db, s, idag)
    if rapporter:
        r = rapporter[-1]
        nye.append((f"rapport-{r['aar']}-{r['uke']}", idag, 0, "Ukesrapporten er klar. " + sammendrag(r)))
    with db.kobling() as c:
        c.executemany("INSERT OR IGNORE INTO varsel(nokkel,dato,viktig,tekst) VALUES(?,?,?,?)", nye)
    if s["kursdato"]:
        db.sett("varsel_dag", s["kursdato"])
    usendt = db.les("SELECT * FROM varsel WHERE sendt=0 AND sett=0 ORDER BY viktig DESC, dato DESC")
    if usendt and send:
        flere = f" (+{len(usendt) - 1} til)" if len(usendt) > 1 else ""
        send("Porteføljen din", usendt[0]["tekst"][:220] + flere)
    db.skriv("UPDATE varsel SET sendt=1")


def hent(db):
    klargjor(db)
    return {"varsler": db.les("SELECT nokkel,dato,viktig,tekst,sett FROM varsel ORDER BY dato DESC, viktig DESC LIMIT 40"),
            "rapporter": [json.loads(r["innhold"]) for r in db.les("SELECT innhold FROM rapport ORDER BY uke DESC LIMIT 52")]}


# --- Skrivebordet ---
_BALLONG = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;$n=New-Object System.Windows.Forms.NotifyIcon;"
            "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
            "$n.ShowBalloonTip(10000,$env:VARSEL_TITTEL,$env:VARSEL_TEKST,'Info');Start-Sleep 12;$n.Dispose()")


def skrivebord(tittel, tekst):
    """Teksten sendes som miljøvariabel, aldri som del av kommandoen."""
    miljo = {**os.environ, "VARSEL_TITTEL": tittel, "VARSEL_TEKST": tekst}
    if sys.platform == "win32":
        kommando, ekstra = ["powershell", "-NoProfile", "-NonInteractive", "-Command", _BALLONG], {"creationflags": 0x08000000}
    elif sys.platform == "darwin":
        kommando, ekstra = ["osascript", "-e", 'display notification (system attribute "VARSEL_TEKST") with title (system attribute "VARSEL_TITTEL")'], {}
    else:
        kommando, ekstra = ["notify-send", "--", tittel, tekst], {}
    try:
        subprocess.Popen(kommando, env=miljo, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **ekstra)
    except OSError:
        pass  # varselet finnes uansett i appen


def _oppstartsfil():
    if sys.platform != "win32":
        return None
    from pathlib import Path
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Portefolje.vbs"


def oppstartsskript(python, mappe, data):
    """Starter appen skjult. Anførselstegn dobles i VBScript."""
    q = lambda x: '""' + str(x) + '""'
    return ('Set s = CreateObject("WScript.Shell")\r\n'
            f's.CurrentDirectory = "{mappe}"\r\n'
            f's.Run "{q(python)} -m radgiver --uten-nettleser --data {q(data)}", 0, False\r\n')


def autostart(paa=None, data=None):
    """None leser status. True/False skrur av eller på. Gir None når systemet ikke støttes."""
    fil = _oppstartsfil()
    if fil is None:
        return None
    if paa:
        from pathlib import Path
        w = Path(sys.executable).with_name("pythonw.exe")
        fil.write_text(oppstartsskript(w if w.exists() else sys.executable, Path(__file__).parent.parent, data), encoding="utf-16")
    elif paa is False:
        fil.unlink(missing_ok=True)
    return fil.exists()
