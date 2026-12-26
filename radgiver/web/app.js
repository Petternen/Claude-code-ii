"use strict";
const $ = id => document.getElementById(id);
const VIS = ["portefolje", "kurser", "historikk", "strategier", "rapport", "ordre", "meldinger"];
const TYPE = {INNSKUDD: "Innskudd", UTTAK: "Uttak", KJOP: "Kjøp", SALG: "Salg", UTBYTTE: "Utbytte"};
let S = null, P = null, R = null, O = null, M = null, alleM = false, lesId = null, tekster = {}, vis = "portefolje", valgt = 0, rader = null, melding = null, tolkNr = 0, tolkTid, sokTid, sokNr = 0, slettId = null;

const nf = (n, d = 0) => n.toLocaleString("nb-NO", {minimumFractionDigits: d, maximumFractionDigits: d});
const kr = n => nf(n) + "\u00a0kr";
const pst = (n, d = 1) => n == null ? "–" : (n > 0 ? "+" : "") + nf(n * 100, d) + "\u00a0%";
const andel = n => nf(n * 100, 1) + "\u00a0%";
const dag = s => s.split("-").reverse().join(".");
const farge = n => n == null || Math.abs(n) < 5e-5 ? "" : n > 0 ? "pos" : "neg";

function el(tag, attr = {}, ...barn) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attr)) k.startsWith("on") ? e.addEventListener(k.slice(2), v) : e.setAttribute(k, v);
  e.append(...barn.filter(b => b != null));
  return e;
}
/* Linjeikoner fra Lucide (ISC). Uten navn er ikonet bare pynt for skjermlesere. */
const IKON = {varsel: "m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3M12 9v4M12 17h.01", ja: "M20 6 9 17l-5-5", nei: "M18 6 6 18M6 6l12 12", opp: "m5 12 7-7 7 7M12 19V5", ned: "M12 5v14M19 12l-7 7-7-7", flat: "M5 12h14",
  uklar: "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3M12 17h.01"};
const NS = "http://www.w3.org/2000/svg";
function ikon(n, navn) {
  const s = document.createElementNS(NS, "svg"), p = document.createElementNS(NS, "path");
  s.setAttribute("class", "ikon"); s.setAttribute("viewBox", "0 0 24 24"); p.setAttribute("d", IKON[n]);
  navn ? (s.setAttribute("role", "img"), s.setAttribute("aria-label", navn)) : s.setAttribute("aria-hidden", "true");
  s.append(p); return s;
}
const tett = t => t.replace(/ ?%/g, "\u00a0%");
const advarsel = (t, tag = "p") => el(tag, {class: "varsel med"}, ikon("varsel"), el("span", {}, tett(t)));
async function api(sti, data) {
  let r;
  try {
    r = await fetch("/api/" + sti, data === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)});
  } catch { throw Error("Appen svarer ikke. Start den på nytt"); }
  if (r.status === 401) { location.replace("/login"); throw Error("Logg inn på nytt"); }
  const j = await r.json();
  if (!r.ok) throw Error(j.feil);
  return j;
}
const MOBIL = matchMedia("(max-width:760px)");
let apen = false;
/* På mobil vises kolonner uten «x». Resten kommer når raden trykkes. */
function detaljer(kol, r) {
  const knapp = (t, f) => el("button", {onclick: e => { e.stopPropagation(); f(); }}, t);
  const h = vis === "historikk" ? [knapp(slettId === r.id ? "Trykk igjen for å slette" : "Slett", () => { slett(r); tegn(); })] : vis === "portefolje" ? [knapp("Kjøp mer", () => kjop(r)), knapp("Selg alt", () => skriv(`s ${r.ticker} alt `))] : vis === "kurser" ? [knapp("Kjøp", () => kjop(r))] : [];
  return el("tr", {class: "detalj"}, el("td", {colspan: kol.length}, el("dl", {}, ...kol.filter(k => k.x).flatMap(k => [el("dt", {}, k.t), el("dd", {}, ...[k.v(r)].flat())])), ...h));
}
function tabell(kol, data, velg, dobbel) {
  return el("table", {}, el("thead", {}, el("tr", {}, ...kol.map(k => el("th", {class: (k.n ? "n" : "") + (k.x ? " x" : "")}, k.t)))),
    el("tbody", {}, ...data.flatMap((r, i) => [el("tr", {class: velg && i === valgt ? "valgt" : "", onclick: () => { if (velg) { apen = i !== valgt || !apen; valgt = i; slettId = null; tegn(); } }, ondblclick: () => dobbel && dobbel(r)},
      ...kol.map(k => { const v = k.v(r); return el("td", {class: (k.x ? "x " : "") + (k.n ? "n " : "") + (k.f ? farge(k.f(r)) : "")}, ...(Array.isArray(v) ? v : [v])); })), velg && apen && i === valgt && MOBIL.matches ? detaljer(kol, r) : null].filter(Boolean))));
}
const liste = () => vis === "portefolje" ? S.beholdning : vis === "kurser" ? S.kurser : vis === "meldinger" ? synlige() : vis === "ordre" ? O?.ordre ?? [] : vis === "rapport" ? R?.rapporter ?? [] : vis === "strategier" ? P?.strategier ?? [] : S.transaksjoner;

function tegn() {
  if (!S) return;
  valgt = Math.max(0, Math.min(valgt, liste().length - 1));
  VIS.forEach(v => { $(v).hidden = v !== vis; document.querySelector(`[data-vis=${v}]`).setAttribute("aria-current", v === vis); });
  $("demo").hidden = !S.demo;
  $("usett").hidden = !S.usett || vis === "rapport"; $("usett").textContent = S.usett;
  $("status").textContent = (S.kursdato ? `Kurser per ${dag(S.kursdato)}` : "Henter kurser …") + (S.feil.length ? `. ${S.feil.length} kunne ikke hentes` : "");
  $("status").title = S.feil.join("\n");
  if (vis === "portefolje") tegnPortefolje(); else if (vis === "kurser") tegnKurser(); else if (vis === "strategier") tegnStrategier(); else if (vis === "ordre") tegnOrdre(); else if (vis === "meldinger") tegnMeldinger(); else if (vis === "rapport") tegnRapport(); else tegnHistorikk();
  document.querySelector("tr.valgt")?.scrollIntoView({block: "nearest"});
}
function tegnPortefolje() {
  const h = S.historikk.at(-1), tom = !S.transaksjoner.length;
  const boks = (t, v, k = "", u) => el("div", {}, el("span", {}, t), el("b", {class: k}, v), u ? el("span", {}, u) : null);
  $("tall").hidden = $("grafboks").hidden = tom;
  $("tall").replaceChildren(
    boks("Total verdi", kr(S.total), "", `Resultat ${S.resultat > 0 ? "+" : ""}${kr(S.resultat)}`),
    boks("Avkastning", h ? pst(h.portefolje / 100 - 1) : "–", h ? farge(h.portefolje - 100) : "", h && h.indeks != null ? `OSEBX ${pst(h.indeks / 100 - 1)}` : null),
    boks("Kontanter", kr(S.kontanter), "", S.total ? andel(S.kontanter / S.total) : null),
    boks("Betalt kurtasje", kr(S.kurtasje), "", S.innskudd > 0 ? andel(S.kurtasje / S.innskudd) + " av innskudd" : null));
  $("varsler").replaceChildren(...S.varsler.map(v => advarsel(v, "li")));
  const u = S.utbytteforslag[0];
  $("forslag").replaceChildren(...(u ? [el("div", {class: "f"},
    el("span", {}, `Utbytte ${u.ticker}: ${nf(u.antall)} × ${nf(u.per_aksje, 2)} = ${nf(u.belop, 2)} kr, ex-dato ${dag(u.exdato)}` + (S.utbytteforslag.length > 1 ? ` (${S.utbytteforslag.length - 1} til)` : "")),
    S.utbytteforslag.length > 1 ? el("button", {onclick: visSamlet}, el("kbd", {}, "Shift G"), ` Bokfør alle ${S.utbytteforslag.length}`) : null,
    el("button", {onclick: () => utbytte(true)}, el("kbd", {}, "G"), " Bokfør"), el("button", {onclick: endreUtbytte}, el("kbd", {}, "E"), " Endre beløp"), el("button", {onclick: () => utbytte(false)}, el("kbd", {}, "A"), " Avvis"))] : []));
  if (!tom) tegnGraf(S.historikk, "graf", "forklaring", "Portefølje");
  $("beholdning").replaceChildren(...(S.beholdning.length ? [tabell([
    {t: "Aksje", v: r => [r.ticker, el("small", {}, r.navn)]}, {x: 1, t: "Antall", n: 1, v: r => nf(r.antall)},
    {x: 1, t: "Snitt inkl. kurtasje", n: 1, v: r => nf(r.snitt, 2)}, {x: 1, t: "Kurs", n: 1, v: r => nf(r.kurs, 2)}, {x: 1, t: "Siste dag", n: 1, v: r => pst(r.dag), f: r => r.dag},
    {t: "Verdi", n: 1, v: r => nf(r.verdi)}, {x: 1, t: "Gevinst", n: 1, v: r => nf(r.gevinst), f: r => r.gevinst}, {t: "Gevinst %", n: 1, v: r => pst(r.gevinst_pst), f: r => r.gevinst_pst},
    {x: 1, t: "Andel", n: 1, v: r => andel(r.andel)}], S.beholdning, true, kjop)] : tom ? [] : [el("p", {class: "sub"}, "Ingen aksjer ennå. Skriv for eksempel «k EQNR 12000kr» etter at du har handlet.")]));
  document.querySelector(".to").hidden = !S.beholdning.length;
  $("sektorer").replaceChildren(el("h2", {}, "Sektorer"), ...S.sektorer.map(([n, a]) => el("div", {class: "stolpe"}, el("span", {}, n), el("i", {style: `width:${a / S.sektorer[0][1] * 100}%`}), el("span", {class: "n"}, nf(a * 100) + " %"))));
  const r = S.risiko;
  $("risiko").replaceChildren(el("h2", {}, "Risiko med dagens fordeling"), ...(r ? [el("dl", {},
    ...[["Årlig svingning", `${andel(r.volatilitet)} (OSEBX ${andel(r.indeksvol)})`], ["Følsomhet mot OSEBX (beta)", nf(r.beta, 2)], ["Største fall i perioden", pst(r.fall)]].flatMap(([a, b]) => [el("dt", {style: "font-family:inherit"}, a), el("dd", {class: "n"}, b)])),
    el("p", {}, `Beregnet som om du hadde eid dagens fordeling de siste ${r.dager} børsdagene. Fremtidige fall kan bli større.`)] : [el("p", {}, "For kort kurshistorikk til å beregne risiko.")]));
}
function tegnGraf(H, id, forkl, navn) {
  const boks = $(id);
  $(forkl).replaceChildren(...[[navn, "--s1"], ["OSEBX", "--s2"]].map(([t, f]) => el("span", {}, el("i", {style: `background:var(${f})`}), t)));
  if (H.length < 2) { boks.replaceChildren(el("p", {}, "Grafen starter når det finnes to dager med verdier.")); return; }
  const B = boks.clientWidth - 26, Y = 260, v = 52, n = 24, siste = H.at(-1);
  const avstand = siste.indeks == null ? null : siste.portefolje - siste.indeks, likt = Math.abs(avstand) < .05, hh = avstand == null || MOBIL.matches ? 12 : 112;
  const avstandTekst = avstand == null ? "" : likt ? "Likt med OSEBX" : `${nf(Math.abs(avstand), 1)} prosentpoeng ${avstand < 0 ? "bak" : "foran"} OSEBX`;
  const s = (t, a, tx) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (tx) e.textContent = tx; return e; };
  const alle = H.flatMap(d => [d.portefolje, d.indeks]).filter(x => x != null).map(x => x - 100);
  let lo = Math.min(0, ...alle), hi = Math.max(0, ...alle);
  const steg = [.1, .2, .5, 1, 2, 5, 10, 20, 50, 100, 200, 500].find(x => (hi - lo) / x <= 5) || 1000;
  lo = Math.floor(lo / steg) * steg; hi = Math.max(lo + steg, Math.ceil(hi / steg) * steg);
  const t0 = Date.parse(H[0].dato), t1 = Date.parse(H.at(-1).dato);
  const x = d => v + (Date.parse(d.dato) - t0) / (t1 - t0) * (B - v - hh), y = p => 8 + (hi - p) / (hi - lo) * (Y - 8 - n);
  const svg = s("svg", {viewBox: `0 0 ${B} ${Y}`, role: "img", "aria-label": `${navn} ${pst(H.at(-1).portefolje / 100 - 1)}, OSEBX ${H.at(-1).indeks == null ? "ukjent" : pst(H.at(-1).indeks / 100 - 1)}. ${avstandTekst}`});
  for (let i = 0; lo + i * steg <= hi + 1e-9; i++) { const p = lo + i * steg; svg.append(s("line", {x1: v, x2: B - hh, y1: y(p), y2: y(p), stroke: "var(--strek)"}), s("text", {x: v - 8, y: y(p) + 4, "text-anchor": "end"}, nf(p, steg < 1 ? 1 : 0) + " %")); }
  [0, .5, 1].forEach((a, i) => { if (H.length < 3 && i === 1) return; svg.append(s("text", {x: v + a * (B - v - hh), y: Y - 4, "text-anchor": ["start", "middle", "end"][i]}, dag(new Date(t0 + a * (t1 - t0)).toISOString().slice(0, 10)))); });
  for (const [k, f] of [["indeks", "--s2"], ["portefolje", "--s1"]]) { const p = H.filter(d => d[k] != null); svg.append(s("path", {d: p.map((d, i) => (i ? "L" : "M") + x(d).toFixed(1) + " " + y(d[k] - 100).toFixed(1)).join(""), fill: "none", stroke: `var(${f})`, "stroke-width": k === "indeks" ? 1.5 : 2, "stroke-linejoin": "round"})); }
  if (hh > 12) {
    const a = y(siste.portefolje - 100), b = y(siste.indeks - 100), xx = B - hh + 8, m = Math.max(24, Math.min(Y - n - 20, (a + b) / 2));
    if (!likt) svg.append(s("path", {d: `M${xx - 4} ${a}h4V${b}h-4`, fill: "none", stroke: "var(--svak)"}));
    (likt ? ["Likt med", "OSEBX"] : [nf(Math.abs(avstand), 1), "prosentpoeng", avstand < 0 ? "bak OSEBX" : "foran OSEBX"]).forEach((t, i) => svg.append(s("text", {x: xx + 8, y: m - 12 + i * 16, class: i || likt ? "" : "avstand"}, t)));
  }
  const sikte = s("line", {y1: 8, y2: Y - n, stroke: "var(--svak)", visibility: "hidden"}), tips = el("div", {class: "tips", hidden: ""});
  svg.append(sikte);
  svg.addEventListener("pointermove", e => {
    const px = (e.clientX - svg.getBoundingClientRect().left) / svg.getBoundingClientRect().width * B;
    const d = H.reduce((a, b) => Math.abs(x(b) - px) < Math.abs(x(a) - px) ? b : a);
    sikte.setAttribute("x1", x(d)); sikte.setAttribute("x2", x(d)); sikte.setAttribute("visibility", "visible"); tips.hidden = false;
    tips.replaceChildren(el("div", {}, dag(d.dato)), ...[["portefolje", navn, "--s1"], ["indeks", "OSEBX", "--s2"]].map(([k, t, f]) => el("div", {}, el("i", {style: `background:var(${f})`}), el("b", {}, d[k] == null ? "–" : pst(d[k] / 100 - 1)), " ", el("span", {}, t))), el("div", {}, el("b", {}, kr(d.verdi)), " ", el("span", {}, "verdi")));
    tips.style.left = (x(d) > B / 2 ? x(d) - tips.offsetWidth : x(d) + 24) + "px";
  });
  svg.addEventListener("pointerleave", () => { sikte.setAttribute("visibility", "hidden"); tips.hidden = true; });
  boks.replaceChildren(svg, tips, ...(hh === 12 && avstandTekst ? [el("p", {}, avstandTekst)] : []));
}
function tegnKurser() {
  $("kursliste").replaceChildren(tabell([
    {t: "Aksje", v: r => [r.ticker, el("small", {}, r.navn)]}, {x: 1, t: "Sektor", v: r => r.sektor}, {x: 1, t: "Aksjesparekonto", v: r => r.ask === 1 ? "Ja" : r.ask === 0 ? "Trolig ikke" : "Ikke sjekket"},
    {t: "Kurs", n: 1, v: r => r.kurs == null ? "–" : nf(r.kurs, 2)}, ...[["Siste dag", "dag"], ["1 md.", "m1"], ["3 md.", "m3"], ["12 md.", "m12"]].map(([t, k]) => ({t, x: k === "m1" || k === "m3" ? 1 : 0, n: 1, v: r => pst(r[k]), f: r => r[k]}))], S.kurser, true, kjop),
    el("p", {class: "sub"}, "Kursendring uten utbytte. Trykk L for å legge til flere aksjer."));
}
function tegnHistorikk() {
  $("transer").replaceChildren(S.transaksjoner.length ? tabell([
    {t: "Dato", v: r => dag(r.dato)}, {t: "Type", v: r => TYPE[r.type]}, {t: "Aksje", v: r => r.ticker || ""}, {x: 1, t: "Antall", n: 1, v: r => r.antall == null ? "" : nf(r.antall)},
    {x: 1, t: "Kurs", n: 1, v: r => r.kurs == null ? "" : nf(r.kurs, 2)}, {x: 1, t: "Kurtasje", n: 1, v: r => r.kurtasje ? nf(r.kurtasje, 2) : ""},
    {t: "Beløp", n: 1, v: r => (["KJOP", "UTTAK"].includes(r.type) ? "−" : "") + nf(r.belop, 2)}], S.transaksjoner, true) : el("p", {class: "sub"}, "Ingen transaksjoner ennå."));
}
const navnPaa = t => S.kurser.find(k => k.ticker === t)?.navn ?? t;
function tegnStrategier() {
  if (!P) return $("stratliste").replaceChildren(el("p", {class: "sub"}, "Henter …"));
  const L = P.strategier, r = L[valgt];
  $("stratinfo").textContent = `Fiktive porteføljer på ${kr(P.kapital)} hver. Valgene er låst fra ${dag(P.start)}, og appen handler og måler selv. Kurtasje og spread er trukket fra.`;
  $("stratgrafboks").hidden = $("stratvalg").hidden = !r;
  $("stratliste").replaceChildren(L.length ? tabell([
    {t: "Strategi", v: r => [r.navn, el("small", {}, r.ide)]}, {x: 1, t: "Verdi", n: 1, v: r => nf(r.verdi)}, {t: "Avkastning", n: 1, v: r => pst(r.avkastning), f: r => r.avkastning},
    {t: "Mot OSEBX", n: 1, v: r => pst(r.avkastning - r.indeks), f: r => r.avkastning - r.indeks}, {x: 1, t: "Største fall", n: 1, v: r => pst(r.fall)}, {x: 1, t: "Handler", n: 1, v: r => nf(r.handler)}, {x: 1, t: "Kurtasje", n: 1, v: r => nf(r.kurtasje)}], L, true)
    : el("p", {class: "sub"}, "Porteføljene opprettes når kursene er hentet."));
  if (r) {
    $("stratnavn").textContent = r.navn;
    tegnGraf(r.historikk, "stratgraf", "stratforklaring", r.navn);
    $("stratvalg").replaceChildren(el("h2", {}, "Beslutninger"), ...r.valg.map((v, i) => el("p", {}, `${dag(v.dato)}${!i && r.venter ? " (handles neste børsdag)" : ""}: `, v.aksjer.map(navnPaa).join(", ") || "Bare kontanter")));
  }
  const h = P.historisk;
  if (!h) return;
  const del = (x, t) => [el("h2", {}, `${t}: ${dag(x.fra)} til ${dag(x.til)}`), tabell([
    {t: "Strategi", v: r => r.navn}, {t: "Per år", n: 1, v: r => pst(r.aarlig)}, {t: "Mot OSEBX", n: 1, v: r => pst(r.mer_osebx), f: r => r.mer_osebx},
    {x: 1, t: "Første halvdel", n: 1, v: r => pst(r.forste)}, {x: 1, t: "Andre halvdel", n: 1, v: r => pst(r.andre)}, {x: 1, t: "Største fall", n: 1, v: r => pst(r.fall, 0)},
    {t: "Slår tilfeldige", n: 1, v: r => nf(r.slaar_tilfeldig * 100) + "\u00a0%"}, {x: 1, t: "Handler per år", n: 1, v: r => nf(r.handler_aar)}], x.rader),
    el("p", {class: "sub"}, `OSEBX ${pst(x.osebx)} per år, største fall ${pst(x.osebx_fall, 0)}. Tilfeldige porteføljer: median ${pst(x.tilfeldig_median)} per år, de beste 10 % over ${pst(x.tilfeldig_90)}.`)];
  $("historisk").replaceChildren(el("h2", {}, "Historisk test"),
    el("p", {class: "merk"}, "Tallene er for pene. Utvalget er aksjer som finnes i dag, så selskaper som er kjøpt opp eller gått konkurs mangler. Se derfor på kolonnen «Slår tilfeldige», ikke bare på avkastningen. Når ni strategier testes samtidig, kan den beste lett nå over 90 % ved ren flaks."),
    ...del(h.lang, "Lang periode, bare kurs og utbytte"), ...del(h.kort, "Kort periode, også regnskapstall"));
}

function tegnOrdre() {
  const b = $("ordre");
  if (!O) return b.replaceChildren(el("p", {class: "sub"}, "Henter …"));
  const velger = el("select", {"aria-label": "Strategi", onchange: e => gjor(() => api("innstilling", {tekst: "strategi " + e.target.value}), "Ny ordreliste er laget")},
    ...[["behold", "Kjøp og behold"], ["momentum", "Momentum"], ["motstrom", "Motstrøm"], ["rolig", "Lav risiko"], ["utbytte", "Utbytte"], ["verdi", "Verdi"], ["kvalitet", "Kvalitet"], ["kombinert", "Kombinert"], ["trend", "Trend"]].map(([v, t]) => el("option", v === O.strategi ? {value: v, selected: ""} : {value: v}, t)));
  const ut = [el("div", {class: "ordretopp"}, el("label", {}, "Strategi ", velger), O.plan ? el("span", {class: "sub"}, `Valgt ${dag(O.plan)}`) : null)];
  if (O.utkast) ut.push(el("div", {class: "merk"}, el("b", {}, "Utkast. Strategien har ikke bestått alle kravene ennå"), el("ul", {class: "krav"}, ...O.krav.map(k => el("li", {class: "med"}, ikon(k.ok ? "ja" : "nei", k.ok ? "Bestått" : "Ikke bestått"), el("span", {}, tett(k.krav) + (k.verdi ? ` (${k.verdi.replace(" ", "\u00a0")})` : "")))))));
  if (O.stopp) ut.push(el("div", {class: "merk"}, el("p", {}, "Nye kjøp er stoppet fordi porteføljen er ned over 40 % fra toppen."), el("button", {class: "ramme", onclick: () => gjor(() => api("ordre", {bekreft: true}), "Strategien er bekreftet")}, "Jeg vil fortsette med strategien")));
  if (!S.transaksjoner.length) ut.push(el("p", {}, "Registrer innskuddet ditt først, så lages ordrene."));
  else if (!O.plan) ut.push(el("p", {}, "Ordrelisten lages når kursene er hentet."));
  else if (!O.ordre.length) ut.push(el("p", {}, "Ingen ordre. Porteføljen følger strategien."));
  ut.push(...O.ordre.map((o, i) => el("article", {class: "ordre" + (i === valgt ? " valgt" : ""), onclick: () => { valgt = i; tegn(); }},
    el("div", {class: "hode"}, el("b", {}, `${TYPE[o.type]} ${o.navn}`), el("span", {class: "sub"}, o.ticker), o.status === "sendt" ? el("span", {class: "sendt"}, "Lagt inn") : null),
    el("dl", {}, ...[["Antall", nf(o.antall)], ["Limitkurs", nf(o.limit, 2)], [o.type === "KJOP" ? "Å betale" : "Du får", kr(o.belop)], ["Kurtasje", kr(o.kurtasje)]].map(([a, v]) => el("div", {}, el("dt", {}, a), el("dd", {}, v)))),
    el("p", {}, o.grunn + "."), o.melding ? el("p", {}, `Melding ${dag(o.melding.tid.slice(0, 10))}: `, el("button", {class: "lenke", onclick: e => { e.stopPropagation(); alleM = false; lesId = o.melding.id; bytt("meldinger"); }}, o.melding.tittel), o.melding.analyse ? ` (AI: ${o.melding.analyse.retning}, ${o.melding.analyse.viktighet} viktighet)` : "") : null, o.risiko.length ? el("p", {class: "sub"}, "Risiko: " + o.risiko.join(". ") + ".") : null,
    el("div", {class: "knapper"}, el("button", {class: "ramme hoved", onclick: e => { e.stopPropagation(); valgt = i; godkjennOrdre(o); }}, i === valgt ? el("kbd", {}, "G") : null, o.status === "sendt" ? " Bokfør" : " Godkjenn"),
      el("button", {class: "ramme", onclick: e => { e.stopPropagation(); valgt = i; avvisOrdre(o); }}, i === valgt ? el("kbd", {}, "A") : null, o.status === "sendt" ? " Ikke gjennomført" : " Avvis")))));
  if (O.ordre.length) ut.push(el("p", {class: "sub"}, `Samlet kurtasje ${kr(O.kurtasje)}. Kontanter etterpå ${kr(O.kontanter_etter)}. Limitkursen er 0,5 % fra siste sluttkurs. Selg først, så er pengene klare til kjøpene.`));
  ut.push(...O.merknader.map(m => advarsel(m)));
  if (O.plan) ut.push(el("button", {class: "ramme", onclick: () => gjor(() => api("ordre", {nullstill: true}), "Avviste ordre er hentet tilbake")}, "Hent tilbake avviste"));
  b.replaceChildren(...ut);
  document.querySelector("article.valgt")?.scrollIntoView({block: "nearest"});
}

const synlige = () => (M?.meldinger ?? []).filter(m => alleM || m.min);
const RETNING = {positiv: ["opp", "pos"], negativ: ["ned", "neg"], "nøytral": ["flat", ""], uklar: ["uklar", ""]};
function tegnMeldinger() {
  const b = $("meldinger");
  if (!M) return b.replaceChildren(el("p", {class: "sub"}, "Henter …"));
  const L = synlige();
  if (lesId) valgt = Math.max(0, L.findIndex(m => m.id === lesId));
  const m = L[valgt], liste = el("div", {id: "meldliste"}, ...L.map((x, i) => el("button", {"aria-current": i === valgt, onclick: () => { lesId = x.id; valgt = i; tegn(); if (MOBIL.matches) $("melding").scrollIntoView(); }},
    el("small", {}, `${dag(x.tid.slice(0, 10))} ${x.tid.slice(11)}  ${x.ticker}`), el("span", {}, x.analyse ? el("i", {class: RETNING[x.analyse.retning][1], title: x.analyse.retning}, ikon(RETNING[x.analyse.retning][0], x.analyse.retning), " ") : null, x.tittel))));
  b.replaceChildren(el("div", {class: "ordretopp"}, el("button", {class: "ramme", onclick: TASTER.f[1]}, el("kbd", {}, "F"), alleM ? " Vis bare mine" : " Vis alle selskaper"),
    el("span", {class: "sub"}, M.ai || `AI brukt denne måneden: ${nf(M.brukt, 2)} av ${nf(M.tak, 2)} dollar`)),
    M.treff.antall ? el("p", {class: "sub"}, `AI-ens retning stemte i ${M.treff.treff} av ${M.treff.antall} tilfeller, målt mot OSEBX fem børsdager etterpå.${M.treff.antall < 30 ? " Det er for få til å konkludere." : ""}`) : "",
    L.length ? el("div", {class: "meld"}, liste, el("article", {id: "melding"}, ...lesMelding(m))) : el("p", {}, alleM ? "Ingen meldinger er hentet ennå." : "Ingen meldinger om aksjene du eier eller har på ordrelisten."));
  liste.querySelector("[aria-current=true]")?.scrollIntoView({block: "nearest"});
}
function lesMelding(m) {
  if (tekster[m.id] === undefined) {
    tekster[m.id] = null;
    api("melding?id=" + m.id).then(r => { tekster[m.id] = r.tekst; if (vis === "meldinger") tegn(); }).catch(e => { delete tekster[m.id]; vink(e.message, "feil"); });
  }
  const a = m.analyse, t = tekster[m.id];
  return [el("h2", {}, m.tittel), el("p", {class: "sub"}, `${m.navn}. ${m.kategori}. `, el("a", {href: m.lenke, target: "_blank", rel: "noopener"}, "Åpne på NewsWeb"), m.vedlegg ? ` (${m.vedlegg} vedlegg)` : ""),
    a ? el("div", {class: "ai"}, el("p", {}, el("b", {}, a.oppsummering)), el("p", {class: "med " + RETNING[a.retning][1]}, ikon(RETNING[a.retning][0]), `${a.retning[0].toUpperCase() + a.retning.slice(1)}, ${a.viktighet} viktighet, ${a.sikkerhet} % sikker`),
      ...a.punkter.map(p => el("div", {class: "punkt"}, p.paastand, el("q", {}, p.sitat))),
      a.fjernet ? advarsel(`${a.fjernet} punkt er fjernet fordi sitatet ikke sto i meldingen`) : null,
      el("p", {}, el("b", {}, "Sjekk selv: "), a.sjekk), el("p", {class: "sub"}, "Laget av AI fra meldingsteksten alene. Vedlegg er ikke lest."))
      : M.ai ? null : el("button", {class: "ramme", onclick: () => analyser(m)}, el("kbd", {}, "A"), " Analyser med AI"),
    el("div", {class: "tekst"}, t ?? "Henter teksten …")];
}
async function analyser(m = synlige()[valgt]) {
  if (!m || m.analyse || M.ai) return;
  vink("AI-en leser meldingen …");
  try { m.analyse = await api("analyser", {id: m.id}); vink("Analysen er klar"); M = await api("meldinger"); } catch (e) { vink(e.message, "feil"); }
  if (vis === "meldinger") tegn();
}
function tegnRapport() {
  if (!R) return $("ukesrapport").replaceChildren(el("p", {class: "sub"}, "Henter …"));
  const r = R.rapporter[valgt], n = S.utbytteforslag.length;
  const gaa = v => () => { const i = S.beholdning.findIndex(b => v.startsWith(b.ticker + " er ")); bytt("portefolje"); valgt = Math.max(0, i); tegn(); };
  const gjor = [...(n ? [["Shift G", n > 1 ? `Bokfør ${n} utbytter` : `Bokfør utbytte fra ${S.utbytteforslag[0].ticker}`, visSamlet]] : []), ...S.varsler.map(v => ["1", tett(v), gaa(v)])];
  $("gjor").replaceChildren(el("h2", {}, "Å gjøre nå"), gjor.length ? el("ul", {}, ...gjor.map(([k, t, f]) => el("li", {}, el("button", {class: "ramme", onclick: f}, el("kbd", {}, k), " " + t)))) : el("p", {class: "sub"}, "Ingenting."));
  $("varselliste").replaceChildren(...(R.varsler.length ? R.varsler.slice(0, 12).map(v => el("li", {class: v.viktig ? "neg" : ""}, v.viktig ? ikon("varsel", "Viktig") : null, (v.viktig ? " " : "") + tett(v.tekst), el("small", {}, dag(v.dato)))) : [el("li", {class: "sub"}, "Ingen varsler ennå")]));
  $("uker").replaceChildren(...(R.rapporter.length ? R.rapporter.slice(0, 12).map((x, i) => el("button", {"aria-current": i === valgt, onclick: () => { valgt = i; tegn(); }}, `Uke ${x.uke}, ${x.aar}`)) : [el("p", {class: "sub"}, "–")]));
  if (R.server) $("drift").replaceChildren(...(R.pushnokkel ? [el("button", {onclick: slaaPaaPush}, "Få varsler på denne enheten")] : []), el("button", {onclick: async () => { await api("loggut", {}).catch(() => {}); location.replace("/login"); }}, "Logg ut"));
  else $("drift").replaceChildren(R.autostart == null ? el("p", {class: "sub"}, "Automatisk start støttes bare på Windows.") : el("button", {onclick: TASTER.t[1]}, el("kbd", {}, "T"), R.autostart ? " Slå av automatisk start" : " Start sammen med Windows"),
    el("button", {onclick: async () => { try { await api("stopp", {}); vink("Appen er stoppet. Start den med start.bat"); } catch (e) { vink(e.message, "feil"); } }}, "Stopp appen"));
  if (!r) return $("ukesrapport").replaceChildren(el("p", {}, "Den første ukesrapporten kommer når første hele uke er ferdig, 2. januar 2027."));
  const e = r.egen, u = [el("h2", {}, `Uke ${r.uke}, ${dag(r.fra)} til ${dag(r.til)}`)];
  if (e) u.push(el("p", {class: "ledd"}, `Porteføljen ${pst(e.uke)}. OSEBX ${pst(e.osebx)}.`), el("p", {class: "sub"}, `Verdi ${kr(e.verdi)}. Siden start ${pst(e.start)}, OSEBX ${pst(e.start_osebx)}.`));
  else if (r.strategier.length) u.push(el("p", {class: "ledd"}, `Best denne uken: ${r.strategier[0].navn} ${pst(r.strategier[0].uke)}. OSEBX ${pst(r.strategier[0].osebx)}.`));
  if (r.aksjer.length) u.push(el("h2", {}, "Aksjene dine"), tabell([{t: "Aksje", v: x => [x.ticker, el("small", {}, x.navn)]}, {t: "Kurs denne uken", n: 1, v: x => pst(x.uke), f: x => x.uke}], r.aksjer));
  if (r.handler.length) u.push(el("h2", {}, "Dine transaksjoner"), ...r.handler.map(t => el("p", {}, `${dag(t.dato)}: ${TYPE[t.type]} ${t.antall ? nf(t.antall) + " " : ""}${t.ticker || ""} ${kr(t.belop)}`)));
  if (r.strategier.length) {
    u.push(el("h2", {}, "Strategiene"), tabell([{t: "Strategi", v: x => x.navn}, {t: "Uken", n: 1, v: x => pst(x.uke), f: x => x.uke}, {t: "Mot OSEBX", n: 1, v: x => pst(x.uke - x.osebx), f: x => x.uke - x.osebx}, {t: "Siden start", n: 1, v: x => pst(x.start), f: x => x.start}], r.strategier));
    u.push(...r.strategier.filter(x => x.valg.length).map(x => el("p", {}, `${x.navn}, nytt utvalg: `, x.valg[0].aksjer.map(navnPaa).join(", ") || "bare kontanter")));
    u.push(el("p", {class: "sub"}, "Én uke sier nesten ingenting om hvilken strategi som er best."));
  }
  $("ukesrapport").replaceChildren(...u);
}
function skriv(t) { const k = $("kommando"); k.value = t; k.focus(); k.setSelectionRange(t.length, t.length); tolk(); }
const kjop = r => skriv(`k ${r.ticker} `);
const TOUCH = matchMedia("(pointer:coarse)").matches, LAGRE = TOUCH ? "Trykk Lagre" : "Enter lagrer";
const HINT = TOUCH ? "Trykk Kjøp eller Selg, eller skriv" : "K kjøp, S selg, eller lim inn flere linjer. ? viser alt";
function vink(t, k = "hint") { $("lagreknapp").hidden = !(rader || melding?.lagres); $("forhand").replaceChildren(el("span", {class: k}, t)); }
function tolk() {
  clearTimeout(tolkTid); rader = melding = null;
  const nr = ++tolkNr, tekst = $("kommando").value;
  $("kommando").rows = Math.min(8, tekst.split("\n").length);
  if (!tekst.trim()) return vink(HINT);
  tolkTid = setTimeout(async () => {
    try {
      const r = await api("tolk", {tekst});
      if (nr !== tolkNr) return;
      if (r.melding) { melding = {tekst, ...r}; return vink(r.melding + (r.lagres ? ". " + LAGRE : ""), ""); }
      rader = r.rader;
      $("forhand").replaceChildren(...rader.slice(0, 12).flatMap(x => [el("div", {}, `${TYPE[x.type]} ` + (x.antall ? `${nf(x.antall)} ${x.ticker} à ${nf(x.kurs, 2)}, kurtasje ${nf(x.kurtasje, 2)}, ${x.type === "KJOP" ? "betaler" : "mottar"} ${nf(x.belop, 2)} kr` : `${x.ticker || ""} ${nf(x.belop, 2)} kr`) + `, ${dag(x.dato)}`),
        ...x.varsler.map(v => advarsel(v, "div"))]), rader.length > 12 ? el("div", {}, `… og ${rader.length - 12} til`) : "",
        el("div", {class: "hint"}, `Kontanter etterpå: ${nf(r.kontanter_etter, 2)} kr. ${LAGRE}`));
      $("lagreknapp").hidden = false;
    } catch (e) { if (nr === tolkNr) vink(e.message, "feil"); }
  }, 120);
}
async function gjor(f, ok) {
  try { const r = await f(); await last(); if (ok) vink(ok); return r; } catch (e) { vink(e.message, "feil"); }
}
async function lagre() {
  if (melding?.lagres) { const t = melding.tekst; melding = null; $("kommando").value = ""; return gjor(() => api("innstilling", {tekst: t}), "Lagret"); }
  if (!rader) return $("kommando").value.trim() ? tolk() : vink(HINT);
  const r = rader; rader = null;
  try { await api("lagre", {rader: r}); $("kommando").value = ""; $("kommando").rows = 1; $("kommando").blur(); await last(); vink(`Lagret ${r.length}. U angrer siste`); }
  catch (e) { vink(e.message, "feil"); }
}
const utbytte = godkjenn => { const u = S.utbytteforslag[0]; if (u) gjor(() => api("utbytte", {ticker: u.ticker, exdato: u.exdato, godkjenn}), godkjenn ? "Utbytte bokført. U angrer" : "Utbytte avvist"); };
/* Samlet godkjenning: brukeren ser hele listen og summen før noe bokføres. */
let samlet = [];
function visSamlet() {
  samlet = S.utbytteforslag;
  if (!samlet.length) return vink("Ingen utbytter venter");
  $("samletliste").replaceChildren(tabell([{t: "Aksje", v: u => u.ticker}, {x: 1, t: "Ex-dato", v: u => dag(u.exdato)}, {t: "Bokføres", v: u => dag(u.dato)}, {x: 1, t: "Antall", n: 1, v: u => nf(u.antall)},
    {x: 1, t: "Per aksje", n: 1, v: u => nf(u.per_aksje, 2)}, {t: "Beløp", n: 1, v: u => nf(u.belop, 2)}], samlet), el("p", {class: "sum"}, "Sum ", el("b", {}, nf(samlet.reduce((a, u) => a + u.belop, 0), 2) + "\u00a0kr")));
  $("samlet").returnValue = ""; $("samlet").showModal();
}
$("samlet").addEventListener("close", () => { if ($("samlet").returnValue === "ja") gjor(() => api("utbytte", {alle: samlet}), samlet.length > 1 ? `${samlet.length} utbytter er bokført. U angrer ett om gangen` : "Utbytte bokført. U angrer"); });
const endreUtbytte = () => { const u = S.utbytteforslag[0]; if (u) skriv(`utb ${u.ticker} ${String(u.belop).replace(".", ",")} ${u.dato}`); };
async function slaaPaaPush() {
  try {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) throw Error("Legg appen til på Hjem-skjermen og åpne den derfra først");
    if (await Notification.requestPermission() !== "granted") throw Error("Varsler er ikke tillatt. Slå dem på i telefonens innstillinger");
    await navigator.serviceWorker.register("/sw.js");
    const reg = await navigator.serviceWorker.ready;
    const b = atob(R.pushnokkel.replace(/-/g, "+").replace(/_/g, "/"));
    const a = await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: Uint8Array.from(b, c => c.charCodeAt(0))});
    await api("push", a.toJSON()); vink("Varsler er slått på");
  } catch (e) { vink(e.message, "feil"); }
}
function slett(r) {
  if (slettId !== r.id) { slettId = r.id; return vink(`Trykk igjen for å slette ${TYPE[r.type].toLowerCase()} ${r.ticker || ""} ${dag(r.dato)}`, "varsel"); }
  slettId = null; return gjor(() => api("slett", {id: r.id}), "Slettet");
}
const settOrdre = (o, status, tekst) => gjor(() => api("ordre", {ticker: o.ticker, status}), tekst);
async function godkjennOrdre(o = O?.ordre[valgt]) {
  if (!o) return;
  if (o.status === "sendt") return skriv(`${o.type === "KJOP" ? "k" : "s"} ${o.ticker} ${tilTall(o.antall)} ${tilTall(o.limit)}`);
  let kopiert = false;
  try { await navigator.clipboard.writeText(o.ticker); kopiert = true; } catch { /* mangler tilgang til utklippstavlen */ }
  await settOrdre(o, "sendt", `Legg ordren inn i SpareBank 1${kopiert ? ` (${o.ticker} er kopiert)` : ""}. Bokfør når den er gjennomført`);
}
const avvisOrdre = (o = O?.ordre[valgt]) => o && settOrdre(o, o.status === "sendt" ? "forslag" : "avvist", o.status === "sendt" ? "Ordren er tilbake som forslag" : "Avvist");
const tilTall = n => String(n).replace(".", ",");
async function last() { S = await api("tilstand"); if (vis === "strategier" || P) P = await api("strategier"); if (vis === "rapport" || R) R = await api("rapport"); if (vis === "ordre") O = await api("ordre"); if (vis === "meldinger") M = await api("meldinger"); tegn(); }
function bytt(v) { if (v !== "meldinger") lesId = null; vis = v; valgt = 0; apen = false; scrollTo(0, 0); tegn(); if (["strategier", "ordre", "meldinger"].includes(v)) last().catch(e => vink(e.message, "feil"));
  if (v === "rapport") last().then(() => S.usett && api("sett", {})).then(() => { S.usett = 0; }).catch(e => vink(e.message, "feil")); }

const TASTER = {
  "/": ["Skriv", () => $("kommando").focus()],
  k: ["Kjøp valgt aksje", () => liste()[valgt]?.ticker && ["portefolje", "kurser"].includes(vis) ? kjop(liste()[valgt]) : skriv("k ")],
  s: ["Selg valgt aksje", () => skriv(vis === "portefolje" && S.beholdning[valgt] ? `s ${S.beholdning[valgt].ticker} alt ` : "s ")],
  g: ["Godkjenn ordre eller utbytte", () => vis === "ordre" ? godkjennOrdre() : utbytte(true)], e: ["Endre utbyttebeløp", endreUtbytte], f: ["Mine eller alle meldinger", () => { if (vis !== "meldinger") return bytt("meldinger"); alleM = !alleM; lesId = null; valgt = 0; tegn(); }],
  a: ["Avvis ordre eller utbytte, eller analyser melding", () => vis === "meldinger" ? analyser() : vis === "ordre" ? avvisOrdre() : utbytte(false)],
  u: ["Angre siste transaksjon", () => gjor(() => api("angre", {}), "Angret")],
  o: ["Oppdater kurser nå", () => { vink("Henter kurser …"); gjor(() => api("oppdater", {}), "Kursene er oppdatert"); }],
  l: ["Legg til aksje", () => { bytt("kurser"); $("sok").focus(); }],
  t: ["Automatisk start med Windows av/på", () => gjor(async () => { const r = await api("autostart", {paa: !R?.autostart}); vink(r.autostart ? "Appen starter nå sammen med Windows" : "Automatisk start er slått av"); })],
  "?": ["Vis tastene", () => $("hjelp").showModal()],
};
document.addEventListener("keydown", e => {
  if (e.ctrlKey || e.metaKey || e.altKey || document.querySelector("dialog[open]") || !S) return;
  const felt = e.target.matches("input,textarea");
  if (e.key === "Escape" && felt) { e.target.value = ""; e.target.blur(); if (e.target.id === "kommando") tolk(); else $("treff").replaceChildren(); return; }
  if (felt) return;
  const t = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  if (t === "Delete" && vis === "historikk" && S.transaksjoner[valgt]) {
    return slett(S.transaksjoner[valgt]);
  }
  slettId = null;
  if (t === "g" && e.shiftKey) visSamlet();
  else if (VIS[+t - 1]) bytt(VIS[+t - 1]);
  else if (t === "ArrowDown" || t === "ArrowUp") { valgt += t === "ArrowDown" ? 1 : -1; if (vis === "meldinger") lesId = synlige()[valgt = Math.max(0, Math.min(valgt, synlige().length - 1))]?.id; tegn(); }
  else if (t === "Enter" && !e.target.matches("button,a") && ["portefolje", "kurser"].includes(vis) && liste()[valgt]?.ticker) kjop(liste()[valgt]);
  else if (TASTER[t]) TASTER[t][1]();
  else return;
  e.preventDefault();
});
$("kommando").addEventListener("input", tolk);
$("lagreknapp").addEventListener("click", () => lagre());
$("angreknapp").addEventListener("click", TASTER.u[1]);
document.querySelectorAll("[data-skriv]").forEach(b => b.addEventListener("click", () => skriv(b.dataset.skriv)));
MOBIL.addEventListener("change", () => tegn());
$("kommando").addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); lagre(); } });
$("sok").addEventListener("input", () => {
  clearTimeout(sokTid); const q = $("sok").value.trim(), nr = ++sokNr;
  if (q.length < 2) return $("treff").replaceChildren();
  sokTid = setTimeout(async () => { try {
    const r = await api("sok?q=" + encodeURIComponent(q)); if (nr !== sokNr) return;
    $("treff").replaceChildren(...(r.length ? r.map((x, i) => el("button", {onclick: () => leggTil(x)}, `${x.ticker}, ${x.navn}`, i ? null : " ", i ? null : el("kbd", {}, "Enter"))) : [el("span", {class: "sub"}, "Ingen treff på Oslo Børs")]));
  } catch (e) { if (nr === sokNr) $("treff").replaceChildren(el("span", {class: "neg"}, e.message)); } }, 250);
});
$("sok").addEventListener("keydown", e => { if (e.key === "Enter") $("treff").querySelector("button")?.click(); });
async function leggTil(x) {
  $("sok").value = ""; $("treff").replaceChildren(); $("sok").blur();
  await gjor(() => api("aksje", {ticker: x.ticker}), `${x.ticker} er lagt til`);
  valgt = Math.max(0, S.kurser.findIndex(k => k.ticker === x.ticker)); tegn();
}
document.querySelectorAll("[data-vis]").forEach(b => b.addEventListener("click", () => bytt(b.dataset.vis)));
$("hjelpknapp").addEventListener("click", () => $("hjelp").showModal());
const par = (id, p) => $(id).append(...p.flatMap(([a, b]) => [el("dt", {}, a), el("dd", {}, b)]));
par("taster", [["1 2 3 4 5 6 7", "Bytt visning"], ["↑ ↓", "Velg rad"], ...Object.entries(TASTER).map(([k, v]) => [k.toUpperCase(), v[0]]), ["Shift G", "Bokfør alle utbytter samlet"], ["Delete", "Slett valgt transaksjon (to trykk)"], ["Esc", "Tøm feltet"]]);
par("skriv", [["k EQNR 30 384,50", "Kjøp 30 til kurs 384,50"], ["k EQNR 12000kr", "Kjøp for inntil 12 000 kr med kurtasje"], ["s DNB alt", "Selg alt til siste sluttkurs"], ["… 22.12.2026 g79", "Annen dato og kurtasje"], ["innskudd 5000", "Innskudd (også uttak)"], ["utb DNB 450", "Utbytte"], ["avstem 4210 95800", "Sammenlign kontanter og aksjer med banken"], ["kurtasje 79", "Endre minstekurtasje"], ["strategi verdi", "Bytt strategi for ordrelisten"], ["ai 3", "Månedstak for AI i dollar"], ["mobil pc.tail1.ts.net", "Tillat mobil via Tailscale"]]);
window.addEventListener("resize", () => S && tegn());
vink(HINT);
(async () => {
  try { await last(); } catch (e) { return vink(e.message, "feil"); }
  if (VIS.includes(location.hash.slice(1))) bytt(location.hash.slice(1));
  if (!S.transaksjoner.length) skriv("innskudd 100000");
  setInterval(() => last().catch(() => {}), S.kursdato ? 300000 : 5000);
})();
