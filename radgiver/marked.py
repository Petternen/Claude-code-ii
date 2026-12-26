"""Kurser fra Yahoo Finance (uoffisielt grensesnitt). Bytt ut denne filen for å bytte kilde."""
import csv
import datetime as dt
import io
import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .db import INDEKS

BASE = "https://query1.finance.yahoo.com"


def _hent(sti, **param):
    url = f"{BASE}{sti}?{urllib.parse.urlencode(param)}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as svar:
        return json.load(svar)


def tolk(svar):
    r = svar["chart"]["result"][0]
    forskyvning = r["meta"].get("gmtoffset", 0)

    def dato(ts):
        return dt.datetime.fromtimestamp(ts + forskyvning, dt.timezone.utc).date().isoformat()

    if r["meta"].get("currency") not in ("NOK", None):
        raise ValueError(f"Kursen er i {r['meta']['currency']}, ikke NOK")
    volum = r["indicators"]["quote"][0].get("volume", [])
    slutt = r["indicators"]["quote"][0].get("close", [])
    hendelser = r.get("events", {})
    return {
        "kurs": [(dato(t), k) for t, k in zip(r.get("timestamp", []), slutt) if k is not None],
        "volum": [(dato(t), v) for t, v in zip(r.get("timestamp", []), volum) if v],
        "utbytte": [(dato(u["date"]), u["amount"]) for u in hendelser.get("dividends", {}).values()],
        "splitt": [(dato(s["date"]), s["numerator"] / s["denominator"]) for s in hendelser.get("splits", {}).values()],
    }


def hent_kurser(ticker, fra=None):
    periode = {"period1": fra, "period2": int(time.time())} if fra else {"range": "5y"}
    data = tolk(_hent(f"/v8/finance/chart/{urllib.parse.quote(ticker)}.OL", interval="1d", events="div,splits", **periode))
    if not data["kurs"]:
        raise ValueError("Ingen kurser i svaret")
    return data


FELT = ("NetIncome", "StockholdersEquity", "OrdinarySharesNumber", "TotalAssets", "TotalDebt", "OperatingCashFlow")


def hent_regnskap(ticker):
    typer = [f"annual{f}" for f in FELT] + ["trailingNetIncome"]
    svar = _hent(f"/ws/fundamentals-timeseries/v1/finance/timeseries/{urllib.parse.quote(ticker)}.OL",
                 type=",".join(typer), period1=1262304000, period2=int(time.time()))
    ut = []
    for r in svar["timeseries"]["result"]:
        navn = r["meta"]["type"][0]
        slag = "trailing" if navn.startswith("trailing") else "annual"
        ut += [{"ticker": ticker, "type": f"{slag}:{navn.removeprefix(slag)}", "periode": x["asOfDate"],
                "verdi": x["reportedValue"]["raw"], "valuta": x.get("currencyCode") or "NOK"} for x in r.get(navn, []) if x]
    return ut


def hent_valuta(fra="2014-01-01"):
    url = f"https://data.norges-bank.no/api/data/EXR/B.USD+EUR+SEK+DKK+GBP.NOK.SP?startPeriod={fra}&format=csv"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as svar:
        ut = {}
        for r in csv.DictReader(io.StringIO(svar.read().decode("utf-8-sig")), delimiter=";"):
            ut.setdefault(r["BASE_CUR"], {})[r["TIME_PERIOD"]] = float(r["OBS_VALUE"]) / 10 ** int(r["UNIT_MULT"])
        return ut


def oppdater_regnskap(db):
    """Regnskapstall og valuta, én gang i uken."""
    sist = db.innstilling("regnskap_hentet")
    if sist and (dt.date.today() - dt.date.fromisoformat(sist)).days < 7:
        return
    with ThreadPoolExecutor(6) as p:
        rader = [r for x in p.map(hent_regnskap, db.instrumenter()) for r in x]
    db.lagre_regnskap(rader, hent_valuta())
    db.sett("regnskap_hentet", dt.date.today())


def oppdater(db):
    """Henter alt parallelt. Gamle kurser beholdes når en henting feiler."""
    def en(t):
        try:
            db.lagre_marked(t, hent_kurser(t))
            return None
        except Exception as e:  # én feil skal ikke stoppe resten
            return f"{t}: {e}"

    with ThreadPoolExecutor(6) as p:
        feil = [f for f in p.map(en, [INDEKS, *db.instrumenter()]) if f]
    db.sett("sist_oppdatert", dt.datetime.now().isoformat(timespec="minutes"))
    db.sett("feil", json.dumps(feil))
    return feil


def sok(tekst):
    svar = _hent("/v1/finance/search", q=tekst, quotesCount=15, newsCount=0)
    return [{"ticker": q["symbol"][:-3], "navn": q.get("longname") or q.get("shortname"), "sektor": SEKTOR.get(q.get("sector"), "Annet")}
            for q in svar.get("quotes", []) if q.get("symbol", "").endswith(".OL") and q.get("quoteType") == "EQUITY"]


SEKTOR = {"Energy": "Energi", "Financial Services": "Finans", "Industrials": "Industri", "Basic Materials": "Materialer",
          "Consumer Defensive": "Konsum", "Consumer Cyclical": "Konsum", "Technology": "Teknologi",
          "Communication Services": "Telekom", "Healthcare": "Helse", "Real Estate": "Eiendom", "Utilities": "Kraft"}
