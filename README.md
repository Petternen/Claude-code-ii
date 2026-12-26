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

Tester: `python -m unittest`
