"""Ordreliste for den ekte porteføljen. Målet låses på samme dag som strategien i papirhandelen.

Ordrene er forskjellen mellom målet og det du faktisk eier, så en ordre forsvinner når handelen er bokført.
"""
import datetime as dt
import json
import math

from . import papir
from .portefolje import MAKS_SEKTOR, Feil, Kursoppslag
from .strategier import KAPITAL, PLASSER, STRATEGIER, momentum, rolig

SLINGRING, STOPPGRENSE = 0.005, -0.40
SKJEMA = """CREATE TABLE IF NOT EXISTS ordreplan(id INTEGER PRIMARY KEY AUTOINCREMENT, strategi TEXT, dato TEXT, innhold TEXT,
  status TEXT NOT NULL DEFAULT '{}', opprettet TEXT DEFAULT CURRENT_TIMESTAMP);"""


def klargjor(db):
    with db.kobling() as c:
        c.executescript(SKJEMA)


def strategi(db):
    valgt = db.innstilling("ordrestrategi", "momentum")
    return next(s for s in STRATEGIER if s.id == valgt)


def finn_strategi(navn):
    s = next((s for s in STRATEGIER if navn.lower() in (s.id, s.navn.lower()) and s.id != "tilfeldig"), None)
    if not s:
        raise Feil("Velg en av: " + ", ".join(s.id for s in STRATEGIER if s.id != "tilfeldig"))
    return s


def siste_plan(db):
    r = db.les("SELECT * FROM ordreplan ORDER BY id DESC LIMIT 1")
    return {**r[0], "innhold": json.loads(r[0]["innhold"]), "status": json.loads(r[0]["status"])} if r else None


def lag_plan(db, eid, idag, m=None):
    """Lager ny plan når det ikke finnes en, når strategien er byttet eller når vurderingsmåneden begynner."""
    s, forrige = strategi(db), siste_plan(db)
    m = m or papir.marked_fra_db(db)
    dager = [d for d in m.dager if papir.STARTDAG <= d < idag]
    if not dager:
        return False
    d = dager[-1]
    if forrige and forrige["strategi"] == s.id:
        vurdering = [x for a, x in zip(dager, dager[1:]) if a[:7] != x[:7] and int(x[5:7]) in s.maaneder and x > forrige["dato"]]
        if not vurdering:
            return False
        d = vurdering[-1]
    maal = s.velg(m, d, set(eid))
    p = s.poeng(m, d, 1)
    if len(p) < PLASSER:
        return False  # mangler data, prøv igjen ved neste henting
    rekke = sorted(p, key=lambda t: (-p[t], t))
    om = {}
    for t in set(maal) | set(eid):
        mom, vol = momentum(m, t, d), rolig(m, t, d)
        v = m.vindu(t, d, 21)
        om[t] = {"nr": rekke.index(t) + 1 if t in p else None, "momentum": mom, "svingning": -vol * math.sqrt(252) if vol else None,
                 "maaned": v[-1] / v[0] - 1 if v else None, "omsetning": m.omsetning(t, d) if m.tr.get(t, ([],))[0] else None}
    db.skriv("INSERT INTO ordreplan(strategi,dato,innhold) VALUES(?,?,?)", s.id, d,
             json.dumps({"maal": maal, "antall_vurdert": len(rekke), "om": om}))
    return True


def kurssteg(kurser):
    """Minste kurssteg, lest av aksjens egne kurser i samme prisområde."""
    if not kurser:
        return 0.01
    siste = kurser[-1]
    grenser = [a * 10 ** e for e in range(-3, 5) for a in (1, 2, 5)]
    lav = max((g for g in grenser if g <= siste), default=0)
    hoy = min((g for g in grenser if g > siste), default=math.inf)
    g = 0
    for k in kurser[-60:]:
        if lav <= k < hoy:
            g = math.gcd(g, round(k * 1000))
    # Avrundede steg som 1, 2 og 5. Få kurser kan gi for grovt steg, derfor et tak på 0,5 %.
    kandidater = [x for x in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000) if g % x == 0 and x <= siste * 1000 * 0.005]
    return max(kandidater, default=1) / 1000


def limit(kurs, steg, kjop):
    r = kurs * (1 + SLINGRING if kjop else 1 - SLINGRING) / steg
    return round((math.floor(r + 1e-9) if kjop else math.ceil(r - 1e-9)) * steg, 3)


def kontroll(db, s):
    """Kravene i PLAN.md for å bruke strategien med ekte penger."""
    o = papir.oversikt(db)
    h = o["historisk"] or {}
    rad = next((r for del_ in ("lang", "kort") for r in h.get(del_, {}).get("rader", []) if r["id"] == s.id), None)
    p = next((x for x in o["strategier"] if x["id"] == s.id), None)
    dager = (dt.date.fromisoformat(p["historikk"][-1]["dato"]) - dt.date.fromisoformat(papir.STARTDAG)).days if p else 0
    ut = []
    if rad:
        ut = [("Slår minst 90 % av tilfeldige porteføljer", rad["slaar_tilfeldig"] >= 0.9, f"{rad['slaar_tilfeldig']:.0%}"),
              ("Slår OSEBX i begge halvdeler av testen", min(rad["forste"], rad["andre"]) > 0, ""),
              ("Største fall innenfor 50 %", rad["fall"] >= -0.5, f"{-rad['fall']:.0%}")]
    ut.append(("Papirhandel i minst 6 måneder", dager >= 182, f"{dager} dager"))
    return [{"krav": k, "ok": ok, "verdi": v.replace("%", " %")} for k, ok, v in ut]


def fall_naa(historikk):
    if not historikk:
        return 0.0, None
    topp = max(historikk, key=lambda x: x["portefolje"])
    return historikk[-1]["portefolje"] / topp["portefolje"] - 1, topp["dato"]


def oversikt(db, t):
    """t er tilstanden til den ekte porteføljen."""
    klargjor(db)
    s, plan = strategi(db), siste_plan(db)
    ut = {"strategi": s.id, "navn": s.navn, "krav": kontroll(db, s), "ordre": [], "plan": None, "stopp": None, "merknader": []}
    ut["utkast"] = not all(k["ok"] for k in ut["krav"])
    if not plan or plan["strategi"] != s.id or not t["transaksjoner"]:
        return ut
    ut["plan"] = plan["dato"]
    instr, kurser = db.instrumenter(), db.kurser()
    opp = Kursoppslag(kurser)
    maal, om, status = plan["innhold"]["maal"], plan["innhold"]["om"], plan["status"]
    n_vurdert = plan["innhold"]["antall_vurdert"]
    minst, pst = float(db.innstilling("kurtasje_min")), float(db.innstilling("kurtasje_pst")) / 100
    eid = {r["ticker"]: r for r in t["beholdning"]}
    fall, topp = fall_naa(t["historikk"])
    if fall <= STOPPGRENSE and db.innstilling("bekreftet_fall") != topp:
        ut["stopp"] = topp

    def ordre(tick, typ, antall, lim, grunn):
        st = status.get(tick, {})
        if st.get("status") == "sendt":
            antall, lim = st["antall"], st["limit"]
        i = om.get(tick, {})
        geb = max(minst, antall * lim * pst)
        risiko = []
        if i.get("svingning"):
            risiko.append(f"Svinger {i['svingning']:.0%} i året".replace("%", " %"))
        if typ == "KJOP" and i.get("maaned") is not None and abs(i["maaned"]) > 0.15:
            risiko.append(f"{'Opp' if i['maaned'] > 0 else 'Ned'} {abs(i['maaned']):.0%} siste måned".replace("%", " %"))
        if i.get("omsetning") and i["omsetning"] < 5e6:
            risiko.append(f"Lite omsatt, {i['omsetning'] / 1e6:.0f} mill. kr per dag")
        return {"ticker": tick, "navn": instr[tick]["navn"], "sektor": instr[tick]["sektor"], "type": typ, "antall": antall, "limit": lim,
                "kurs": opp.paa(tick, "9999"), "kurtasje": round(geb, 2), "belop": round(antall * lim + (geb if typ == "KJOP" else -geb), 2),
                "grunn": grunn, "risiko": risiko, "status": st.get("status", "forslag")}

    kontanter = t["kontanter"]
    for tick, r in eid.items():
        if tick in maal or status.get(tick, {}).get("status") == "avvist":
            continue
        nr = om.get(tick, {}).get("nr")
        grunn = f"Nummer {nr} av {n_vurdert} hos {s.navn}. Selges når den ikke lenger er blant de {2 * PLASSER} beste" if nr else f"Oppfyller ikke kravene til {s.navn}"
        if not maal:
            grunn = "OSEBX er under 200-dagerssnittet"
        k = r["kurs"]
        o = ordre(tick, "SALG", r["antall"], limit(k, kurssteg(list(kurser.get(tick, {}).values())), False), grunn)
        ut["ordre"].append(o)
        kontanter += o["belop"]
    nye = [x for x in maal if x not in eid and status.get(x, {}).get("status") != "avvist"]
    if ut["stopp"]:
        nye = [x for x in nye if status.get(x, {}).get("status") == "sendt"]
    for x in nye:
        if status.get(x, {}).get("status") == "sendt":
            kontanter -= status[x]["antall"] * status[x]["limit"] + minst
    usendt = [x for x in nye if status.get(x, {}).get("status") != "sendt"]
    for x in nye:
        i = om.get(x, {})
        grunn = f"Nummer {i['nr']} av {n_vurdert} hos {s.navn}"
        if s.id in ("momentum", "kombinert") and i.get("momentum") is not None:
            grunn += f". {'Opp' if i['momentum'] >= 0 else 'Ned'} {abs(i['momentum']):.0%} siste år, uten siste måned".replace("%", " %")
        if x not in usendt:
            ut["ordre"].append(ordre(x, "KJOP", 0, 0, grunn))
            continue
        ramme = min(kontanter / (len(usendt) - usendt.index(x)), 1.1 * t["total"] / PLASSER)
        k = opp.paa(x, "9999")
        lim = limit(k, kurssteg(list(kurser[x].values())), True)
        antall = math.floor((ramme - max(minst, ramme * pst)) / lim) if ramme >= min(KAPITAL, t["total"]) * 0.05 else 0
        if antall < 1:
            ut["merknader"].append(f"{instr[x]['navn']}: for lite kontanter til et kjøp som tåler kurtasjen")
            continue
        o = ordre(x, "KJOP", antall, lim, grunn)
        ut["ordre"].append(o)
        kontanter -= o["belop"]
    # Sektorer etter at alle ordrene er gjennomført
    sekt = {}
    solgt = {o["ticker"] for o in ut["ordre"] if o["type"] == "SALG"}
    for r in t["beholdning"]:
        if r["ticker"] not in solgt:
            sekt[r["sektor"]] = sekt.get(r["sektor"], 0) + r["verdi"]
    for o in ut["ordre"]:
        if o["type"] == "KJOP":
            sekt[o["sektor"]] = sekt.get(o["sektor"], 0) + o["antall"] * o["limit"]
    for navn, v in sekt.items():
        if t["total"] and v / t["total"] > MAKS_SEKTOR:
            ut["merknader"].append(f"{navn} blir {v / t['total']:.0%} av porteføljen. Planens grense er {MAKS_SEKTOR:.0%}".replace("%", " %"))
    ut["kurtasje"] = sum(o["kurtasje"] for o in ut["ordre"])
    ut["kontanter_etter"] = round(kontanter, 2)
    return ut


def sett_status(db, t, ticker, ny):
    klargjor(db)
    plan = siste_plan(db)
    o = next((x for x in oversikt(db, t)["ordre"] if x["ticker"] == ticker), None)
    if not o or ny not in ("sendt", "avvist", "forslag"):
        raise Feil("Ordren finnes ikke lenger")
    plan["status"][ticker] = {"status": ny, "antall": o["antall"], "limit": o["limit"]}
    db.skriv("UPDATE ordreplan SET status=? WHERE id=?", json.dumps(plan["status"]), plan["id"])


def nullstill_avviste(db):
    plan = siste_plan(db)
    if plan:
        st = {k: v for k, v in plan["status"].items() if v["status"] != "avvist"}
        db.skriv("UPDATE ordreplan SET status=? WHERE id=?", json.dumps(st), plan["id"])
