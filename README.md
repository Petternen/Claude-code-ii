# Porteføljeoversikt for Oslo Børs

Lokal app med verdi, avkastning mot OSEBX og risiko. Alt lagres i `data/portefolje.db` på din maskin.

## Start

Krever Python 3.11 eller nyere, ingen andre pakker.

- Windows: dobbeltklikk `start.bat`
- Mac/Linux: `./start.sh`
- Eksempelportefølje: `start.bat --demo`

Første gang står `innskudd 100000` klart. Trykk Enter. Trykk `?` for alle taster.

## Godt å vite

- Kurser kommer fra Yahoo Finance (uoffisielt grensesnitt), hentes ved start og hver time.
- `avstem <kontanter> <aksjeverdi>` sammenligner med tallene i SpareBank 1.
- Kurtasje er satt til 0,05 %, minimum 95 kr. Endre med `kurtasje 79`.
- Tabeller fra banken kan limes inn. Tolkningen er ikke prøvd mot en ekte fil fra SpareBank 1.
- Kopi av databasen lagres daglig i `data/backup`, de siste 30 beholdes.
- Appen gir ikke kjøps- eller salgsråd ennå. Se `PLAN.md`.

## Rapport og varsler (tast 5)

Trykk `T` for å starte appen skjult sammen med Windows. Da henter den kurser hver time og viser skrivebordsvarsler ved:

- fall på 10 % eller mer på én dag i en aksje du eier
- samlet fall på 25 % og 40 % fra toppen
- brutte grenser, utbytte til godkjenning, papirhandel og ny ukesrapport

Ukesrapporten lages lørdag, eller neste gang appen er åpen. PC-en må være på for at varsler skal komme.

## Strategier (tast 4)

Ti fiktive porteføljer på 100 000 kr. Startvalgene ligger låst i `radgiver/startvalg.json`. Første handel er til sluttkurs
første børsdag etter 23.12.2026. Appen tar igjen dagene den har vært lukket, bare med data som var kjent den enkelte dagen.

Historisk test på nytt: `python -m radgiver.historisk`. Slett `data/historikk.pickle` først for å hente ferske data.

Tester: `python -m unittest`
