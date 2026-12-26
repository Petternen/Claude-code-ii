"""Lokal webapp. Lytter bare på denne maskinen."""
import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import marked, meldinger, ordre, papir, sky, varsler
from .db import INDEKS, Database
from .kommando import Tolk, tall
from .portefolje import (MAKS_AKSJE, MAKS_SEKTOR, Feil, Kursoppslag, endring, historikk, risiko, spill_av,
                         utbytteforslag)

WEB = Path(__file__).parent / "web"
FILER = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css"),
         "/manifest.json": ("manifest.json", "application/manifest+json"), "/ikon-180.png": ("ikon-180.png", "image/png"),
         "/ikon-512.png": ("ikon-512.png", "image/png"),
         "/sw.js": ("sw.js", "text/javascript")}
AAPNE = {"/style.css": FILER["/style.css"], "/manifest.json": FILER["/manifest.json"], "/ikon-180.png": FILER["/ikon-180.png"],
         "/ikon-512.png": FILER["/ikon-512.png"], "/login": ("login.html", "text/html"), "/login.js": ("login.js", "text/javascript")}


def i_dag():
    return dt.date.today().isoformat()


def forslag(db, transer, splitter):
    avvist = {(r["ticker"], r["exdato"]) for r in db.les("SELECT * FROM utbytte_avvist")}
    return utbytteforslag(transer, db.les("SELECT * FROM utbytte"), splitter, avvist, i_dag())


def tilstand(db):
    idag = i_dag()
    instr, transer, kurser, splitter = db.instrumenter(), db.transaksjoner(), db.kurser(), db.splitter()
    bok, opp = spill_av(transer, splitter), Kursoppslag(kurser)
    rader = []
    for t, p in bok.pos.items():
        kurs = opp.paa(t, idag) or p["siste"]
        verdi = p["antall"] * kurs
        rader.append({"ticker": t, "navn": instr[t]["navn"], "sektor": instr[t]["sektor"], "antall": p["antall"],
                      "snitt": p["kost"] / p["antall"], "kurs": kurs, "verdi": verdi, "gevinst": verdi - p["kost"],
                      "gevinst_pst": verdi / p["kost"] - 1, "dag": _dag(kurser.get(t))})
    aksjer = sum(r["verdi"] for r in rader)
    total = aksjer + bok.kontanter
    sektorer = {}
    for r in rader:
        r["andel"] = r["verdi"] / total if total else 0
        sektorer[r["sektor"]] = sektorer.get(r["sektor"], 0) + r["andel"]
    rader.sort(key=lambda r: -r["verdi"])
    varsler = [f"{r['ticker']} er {r['andel']:.0%} av porteføljen. Planens grense er {MAKS_AKSJE:.0%}".replace("%", " %") for r in rader if r["andel"] > MAKS_AKSJE + 1e-9]
    varsler += [f"{s} er {a:.0%} av porteføljen. Planens grense er {MAKS_SEKTOR:.0%}".replace("%", " %") for s, a in sektorer.items() if a > MAKS_SEKTOR + 1e-9]
    liste = []
    for t, v in instr.items():
        k = kurser.get(t, {})
        liste.append({**v, "kurs": opp.paa(t, idag), "kursdato": max(k) if k else None, "dag": _dag(k),
                      "m1": endring(k, 30, idag), "m3": endring(k, 91, idag), "m12": endring(k, 365, idag)})
    return {
        "total": total, "aksjer": aksjer, "kontanter": bok.kontanter, "innskudd": bok.netto_innskudd,
        "resultat": total - bok.netto_innskudd, "kurtasje": bok.kurtasje, "utbytte": bok.utbytte, "realisert": bok.realisert,
        "beholdning": rader, "sektorer": sorted(sektorer.items(), key=lambda x: -x[1]), "varsler": varsler,
        "historikk": historikk(transer, kurser, splitter, INDEKS, idag),
        "risiko": risiko({r["ticker"]: r["andel"] for r in rader}, kurser, INDEKS),
        "utbytteforslag": forslag(db, transer, splitter), "transaksjoner": transer[::-1], "kurser": liste,
        "kursdato": max(kurser[INDEKS]) if kurser.get(INDEKS) else None,
        "oppdatert": db.innstilling("sist_oppdatert"), "feil": json.loads(db.innstilling("feil", "[]")),
        "usett": db.les("SELECT COUNT(*) n FROM varsel WHERE sett=0")[0]["n"], "demo": db.sti.stem == "demo"}


def _dag(k):
    v = list((k or {}).values())[-2:]
    return v[1] / v[0] - 1 if len(v) == 2 else None


def spesial(db, tekst):
    """Kommandoer som ikke er transaksjoner. Gir melding eller None."""
    o = tekst.split()
    if not o or "\n" in tekst.strip():
        return None
    if o[0].lower() == "kurtasje":
        if len(o) not in (2, 3):
            raise Feil("Skriv minstepris og eventuelt prosent, for eksempel: kurtasje 79 0,05")
        verdier = [tall(x) for x in o[1:]]
        if any(v < 0 for v in verdier) or (len(verdier) == 2 and verdier[1] > 5):
            raise Feil("Ugyldig kurtasje")
        return {"utfor": list(zip(("kurtasje_min", "kurtasje_pst"), verdier)),
                "melding": "Ny minstekurtasje " + o[1] + " kr" + (f" og {o[2]} %" if len(o) == 3 else "")}
    if o[0].lower() == "strategi" and len(o) >= 2:
        s = ordre.finn_strategi(" ".join(o[1:]))
        return {"utfor": [("ordrestrategi", s.id)], "melding": f"Ordrelisten skal følge {s.navn}: {s.ide.lower()}"}
    if o[0].lower() == "mobil" and len(o) == 2:
        # Bare Tailscale-navn: de er private og kan ikke nås fra det åpne nettet uten at du skrur det på.
        if o[1] != "av" and not re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.ts\.net", o[1].lower()):
            raise Feil("Skriv Tailscale-adressen til PC-en, for eksempel: mobil min-pc.tail1234.ts.net")
        return {"utfor": [("mobilvert", "" if o[1] == "av" else o[1].lower())], "melding": "Slå av tilgang fra mobil" if o[1] == "av" else f"Tillat tilgang fra https://{o[1].lower()}"}
    if o[0].lower() == "ai" and len(o) == 2:
        if not 0 <= tall(o[1]) <= 100:
            raise Feil("Taket må være mellom 0 og 100 dollar per måned")
        return {"utfor": [("ai_tak", tall(o[1]))], "melding": f"AI-analysen kan bruke inntil {o[1]} dollar per måned"}
    if o[0].lower() == "avstem":
        if len(o) not in (2, 3):
            raise Feil("Skriv kontanter og eventuelt aksjeverdi hos banken, uten mellomrom i tallene")
        s = tilstand(db)
        ut = []
        for navn, her, bank in zip(("Kontanter", "Aksjer"), (s["kontanter"], s["aksjer"]), map(tall, o[1:])):
            a = bank - her
            ut.append(f"{navn} stemmer" if abs(a) < 1 else f"{navn}: banken har {abs(a):.2f} kr {'mer' if a > 0 else 'mindre'}".replace(".", ","))
        return {"melding": ". ".join(ut)}
    return None


class App:
    def __init__(self, db):
        self.db, self.laas, self.henter = db, threading.Lock(), threading.Lock()
        varsler.klargjor(db)
        ordre.klargjor(db)
        meldinger.klargjor(db)
        self.stopp = lambda: None
        self.innlogging = self.push = self.vert = None  # settes bare i servermodus

    def oppdater(self):
        with self.henter:
            feil = marked.oppdater(self.db)
            try:
                marked.oppdater_regnskap(self.db)
            except (OSError, KeyError, ValueError) as e:
                feil.append(f"Regnskapstall: {e}")
            nye = meldinger.kjor(self.db, self.eid(), i_dag())
            feil += nye
            self.db.sett("feil", json.dumps(feil))
            with self.laas:
                papir.kjor(self.db)
                s = tilstand(self.db)
                self.ny_plan(s)
                varsler.kjor(self.db, s, send=None if s["demo"] else self.push.send if self.push else varsler.skrivebord)
            return feil

    def eid(self):
        return set(spill_av(self.db.transaksjoner(), self.db.splitter()).pos)

    def ny_plan(self, s):
        return ordre.lag_plan(self.db, {r["ticker"] for r in s["beholdning"]}, i_dag())

    def post(self, sti, d):
        db = self.db
        if self.vert and (sti in ("/api/autostart", "/api/stopp") or str(d.get("tekst", "")).strip().lower().startswith("mobil")):
            raise Feil("Gjelder bare når appen kjører på PC")
        if sti == "/api/push":
            if not self.push:
                raise Feil("Pushvarsler krever at appen kjører på server")
            self.push.meld_paa(d)
            self.push.send("Varsler er slått på", "Du får beskjed her når noe skjer")
            return {"ok": True}
        if sti == "/api/oppdater":
            return {"feil": self.oppdater()}
        if sti == "/api/analyser":
            return meldinger.analyser(db, d["id"])
        if sti == "/api/aksje":
            treff = next((x for x in marked.sok(d["ticker"]) if x["ticker"] == d["ticker"]), None)
            if not treff:
                raise Feil("Fant ikke aksjen på Oslo Børs")
            data = marked.hent_kurser(treff["ticker"])
            db.skriv("INSERT OR IGNORE INTO instrument VALUES(?,?,?,NULL)", treff["ticker"], treff["navn"], treff["sektor"])
            db.lagre_marked(treff["ticker"], data)
            return {"ok": True}
        if sti == "/api/autostart":
            if db.sti.stem == "demo":
                raise Feil("Gjelder ikke eksempeldata")
            svar = varsler.autostart(bool(d["paa"]), db.sti.parent.resolve())
            if svar is None:
                raise Feil("Automatisk start støttes bare på Windows")
            return {"autostart": svar}
        if sti == "/api/stopp":
            threading.Timer(0.3, self.stopp).start()
            return {"ok": True}
        with self.laas:
            if sti == "/api/sett":
                db.skriv("UPDATE varsel SET sett=1")
                return {"ok": True}
            if sti == "/api/ordre":
                if d.get("nullstill"):
                    ordre.nullstill_avviste(db)
                elif d.get("bekreft"):
                    db.sett("bekreftet_fall", ordre.fall_naa(tilstand(db)["historikk"])[1])
                else:
                    ordre.sett_status(db, tilstand(db), d["ticker"], d["status"])
                return {"ok": True}
            if sti == "/api/tolk":
                s = spesial(db, d["tekst"])
                if s:
                    return {"melding": s["melding"], "lagres": "utfor" in s}
                rader, info = Tolk(db).tolk(d["tekst"])
                return {"rader": rader, **info}
            if sti == "/api/innstilling":
                for navn, verdi in (spesial(db, d["tekst"]) or {}).get("utfor", []):
                    db.sett(navn, verdi)
                    if navn == "ordrestrategi":
                        self.ny_plan(tilstand(db))
                return {"ok": True}
            if sti == "/api/lagre":
                return {"antall": Tolk(db).lagre(d["rader"])}
            if sti in ("/api/slett", "/api/angre"):
                alle = db.transaksjoner()
                if not alle:
                    raise Feil("Ingenting å angre")
                nr = int(d["id"]) if sti == "/api/slett" else max(t["id"] for t in alle)
                try:
                    spill_av([t for t in alle if t["id"] != nr], db.splitter())
                except Feil as e:
                    raise Feil(f"Kan ikke fjernes, senere transaksjoner bygger på den. {e}")
                db.skriv("UPDATE transaksjon SET slettet=1 WHERE id=?", nr)
                return {"ok": True}
            if sti == "/api/utbytte" and "alle" in d:
                # Bare det brukeren så i listen bokføres, og alt eller ingenting lagres.
                venter = {(f["ticker"], f["exdato"]): f for f in forslag(db, db.transaksjoner(), db.splitter())}
                sett = {(x["ticker"], x["exdato"]): x["belop"] for x in d["alle"]}
                if not sett or any(n not in venter or venter[n]["belop"] != b for n, b in sett.items()):
                    raise Feil("Utbyttene er endret siden listen ble vist. Åpne den på nytt")
                return {"antall": Tolk(db).lagre([{"type": "UTBYTTE", **venter[n]} for n in sett])}
            if sti == "/api/utbytte":
                f = next((x for x in forslag(db, db.transaksjoner(), db.splitter())
                          if x["ticker"] == d["ticker"] and x["exdato"] == d["exdato"]), None)
                if not f:
                    raise Feil("Forslaget finnes ikke lenger")
                if d["godkjenn"]:
                    Tolk(db).lagre([{"type": "UTBYTTE", **f}])
                else:
                    db.skriv("INSERT OR IGNORE INTO utbytte_avvist VALUES(?,?)", f["ticker"], f["exdato"])
                return {"ok": True}
        raise KeyError(sti)

    def eksport(self):
        ut = io.StringIO()
        w = csv.writer(ut, delimiter=";")
        w.writerow(["Dato", "Type", "Ticker", "Antall", "Kurs", "Kurtasje", "Beløp"])
        for t in self.db.transaksjoner():
            w.writerow([str(t[k]).replace(".", ",") if isinstance(t[k], float) else (t[k] or "")
                        for k in ("dato", "type", "ticker", "antall", "kurs", "kurtasje", "belop")])
        return "\ufeff" + ut.getvalue()


def lag_handler(app, port):
    verter = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class H(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, *a):
            pass

        def svar(self, kode, kropp, type_="application/json", **hode):
            data = kropp if isinstance(kropp, bytes) else kropp.encode() if isinstance(kropp, str) else json.dumps(kropp, ensure_ascii=False).encode()
            self.send_response(kode)
            self.send_header("Content-Type", type_ + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            if app.vert:
                self.send_header("Strict-Transport-Security", "max-age=31536000")
            for k, v in hode.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            self.wfile.write(data)

        def lovlig(self):
            """Hindrer at andre nettsider i nettleseren leser eller endrer porteføljen."""
            opphav, vert = self.headers.get("Origin"), self.headers.get("Host")
            if app.vert:
                return vert == app.vert and opphav in (None, f"https://{app.vert}")
            mobil = app.db.innstilling("mobilvert")
            if mobil and vert == mobil:
                return opphav in (None, f"https://{mobil}")
            return vert in verter and (not opphav or opphav.removeprefix("http://") in verter)

        def okt(self):
            try:
                c = SimpleCookie(self.headers.get("Cookie", ""))
            except CookieError:
                return None
            return c["__Host-okt"].value if "__Host-okt" in c else None

        def kapsel(self, verdi, alder):
            return f"__Host-okt={verdi}; Path=/; Max-Age={alder}; Secure; HttpOnly; SameSite=Lax"

        def kjor(self, funk):
            if not self.lovlig():
                return self.svar(403, {"feil": "Avvist"})
            sti = urllib.parse.urlparse(self.path).path
            if app.innlogging and sti != "/api/logginn" and not (self.command == "GET" and sti in AAPNE) and not app.innlogging.gyldig(self.okt()):
                if sti == "/" and self.command == "GET":
                    return self.svar(303, "", "text/plain", Location="/login")
                return self.svar(401, {"feil": "Logg inn på nytt"})
            try:
                funk()
            except Feil as e:
                self.svar(400, {"feil": str(e)})
            except (KeyError, TypeError, ValueError) as e:
                self.svar(400, {"feil": f"Ugyldig forespørsel: {e}"})
            except OSError:
                self.svar(502, {"feil": "Får ikke kontakt med kilden. Prøv igjen om litt"})

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path == "/helse":  # driftskontroll fra leverandøren, uten innhold
                return self.svar(200, "ok", "text/plain")

            def g():
                if u.path in FILER or (app.innlogging and u.path in AAPNE):
                    navn, typ = FILER.get(u.path) or AAPNE[u.path]
                    self.svar(200, (WEB / navn).read_bytes(), typ)
                elif u.path == "/api/tilstand":
                    self.svar(200, tilstand(app.db))
                elif u.path == "/api/ordre":
                    self.svar(200, meldinger.til_ordre(app.db, ordre.oversikt(app.db, tilstand(app.db)), i_dag()))
                elif u.path == "/api/meldinger":
                    self.svar(200, meldinger.oversikt(app.db, app.eid()))
                elif u.path == "/api/melding":
                    self.svar(200, {"tekst": meldinger.med_tekst(app.db, urllib.parse.parse_qs(u.query)["id"][0])["tekst"]})
                elif u.path == "/api/strategier":
                    self.svar(200, papir.oversikt(app.db))
                elif u.path == "/api/rapport":
                    self.svar(200, {**varsler.hent(app.db), "autostart": None if app.vert else varsler.autostart(),
                                    "server": bool(app.vert), "pushnokkel": app.push.nokkel if app.push else None})
                elif u.path == "/api/sok":
                    self.svar(200, marked.sok(urllib.parse.parse_qs(u.query).get("q", [""])[0]))
                elif u.path == "/api/eksport.csv":
                    self.svar(200, app.eksport(), "text/csv", Content_Disposition="attachment; filename=transaksjoner.csv")
                else:
                    self.svar(404, {"feil": "Finnes ikke"})
            self.kjor(g)

        def do_POST(self):
            def p():
                if self.headers.get_content_type() != "application/json":
                    raise Feil("Krever JSON")
                n = int(self.headers.get("Content-Length", 0))
                if not 0 <= n <= (2000 if self.path == "/api/logginn" else 2_000_000):
                    self.close_connection = True
                    raise Feil("For mye data")
                if app.innlogging and self.path == "/api/logginn":
                    nokkel = app.innlogging.logg_inn(str(json.loads(self.rfile.read(n))["passord"]))
                    return self.svar(200, {"ok": True}, Set_Cookie=self.kapsel(nokkel, sky.DAGER * 86400))
                if app.innlogging and self.path == "/api/loggut":
                    app.innlogging.logg_ut(self.okt())
                    return self.svar(200, {"ok": True}, Set_Cookie=self.kapsel("", 0))
                self.svar(200, app.post(self.path, json.loads(self.rfile.read(n) or b"{}")))
            self.kjor(p)
    return H


class Tjener(ThreadingHTTPServer):
    # På Windows ville gjenbruk latt to kopier av appen lytte på samme port.
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True


def fyll_demo(db):
    if db.transaksjoner():
        return
    marked.oppdater(db)
    d = lambda n: (dt.date.today() - dt.timedelta(n)).isoformat()
    linjer = [f"innskudd 100000 {d(300)}"] + [f"k {t} {b}kr {d(n)}" for t, b, n in (
        ("EQNR", 14000, 299), ("DNB", 13000, 299), ("KOG", 12000, 290), ("NHY", 12000, 280), ("MOWI", 11000, 260),
        ("STB", 12000, 240), ("ORK", 11000, 200))]
    t = Tolk(db)
    t.lagre(t.tolk("\n".join(linjer))[0])


def main():
    a = argparse.ArgumentParser(description="Porteføljeoversikt for Oslo Børs")
    a.add_argument("--port", type=int, default=8765)
    a.add_argument("--demo", action="store_true", help="eksempelportefølje i egen fil")
    a.add_argument("--data", default=Path(__file__).parent.parent / "data")
    a.add_argument("--uten-nettleser", action="store_true")
    a.add_argument("--server", action="store_true", help="på nett, med innlogging. Krever RADGIVER_PASSORD")
    v = a.parse_args()
    adresse = "127.0.0.1"
    if v.server:
        if not os.path.ismount(v.data) and not os.environ.get("RADGIVER_UTEN_VOLUM"):
            raise SystemExit(f"Ingen varig lagring på {v.data}. Koble til et volum der, ellers forsvinner porteføljen ved neste oppdatering")
        adresse, v.port, v.uten_nettleser = "0.0.0.0", int(os.environ.get("PORT", v.port)), True
    db = Database(Path(v.data) / ("demo.db" if v.demo else "portefolje.db"))
    db.sikkerhetskopi()
    app = App(db)
    if v.server:
        app.vert = os.environ.get("RADGIVER_VERT") or os.environ.get("RAILWAY_PUBLIC_DOMAIN")
        if not app.vert:
            raise SystemExit("Mangler adressen. Sett RADGIVER_VERT, for eksempel min-app.example.com")
        app.innlogging = sky.Innlogging(db, os.environ.pop("RADGIVER_PASSORD", ""))
        app.push = sky.Push(db, app.vert)
    try:
        s = Tjener((adresse, v.port), lag_handler(app, v.port))
    except OSError:
        print(f"Port {v.port} er i bruk. Appen kjører trolig allerede.")
        if not v.uten_nettleser:
            webbrowser.open(f"http://127.0.0.1:{v.port}")
        return
    app.stopp = s.shutdown
    if v.demo:
        fyll_demo(db)

    def jevnlig():
        while True:
            try:
                app.oppdater()
            except Exception as e:
                print("Oppdatering feilet:", e)
            db.sikkerhetskopi()
            time.sleep(3600)
    threading.Thread(target=jevnlig, daemon=True).start()
    print(f"Kjører på https://{app.vert}" if v.server else f"Åpne http://127.0.0.1:{v.port}  (Ctrl+C avslutter)")
    if not v.uten_nettleser:
        webbrowser.open(f"http://127.0.0.1:{v.port}")
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
