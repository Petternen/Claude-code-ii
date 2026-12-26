"""Kurser fra Yahoo Finance (uoffisielt grensesnitt). Bytt ut denne filen for å bytte kilde."""
import datetime as dt
import json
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
    slutt = r["indicators"]["quote"][0].get("close", [])
    hendelser = r.get("events", {})
    return {
        "kurs": [(dato(t), k) for t, k in zip(r.get("timestamp", []), slutt) if k is not None],
        "utbytte": [(dato(u["date"]), u["amount"]) for u in hendelser.get("dividends", {}).values()],
        "splitt": [(dato(s["date"]), s["numerator"] / s["denominator"]) for s in hendelser.get("splits", {}).values()],
    }


def hent_kurser(ticker):
    data = tolk(_hent(f"/v8/finance/chart/{urllib.parse.quote(ticker)}.OL",
                      range="5y", interval="1d", events="div,splits"))
    if not data["kurs"]:
        raise ValueError("Ingen kurser i svaret")
    return data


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
