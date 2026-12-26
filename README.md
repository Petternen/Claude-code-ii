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

## Ordre (tast 6)

Viser hva som må kjøpes og selges for å følge valgt strategi. `G` godkjenner og kopierer ticker, `G` igjen bokfører, `A` avviser.
Listen er merket som utkast til strategien har bestått kravene i `PLAN.md`. Appen sender aldri ordre til banken.

## Mobil

Appen kjører på PC-en, og telefonen kobler seg til privat gjennom Tailscale. PC-en må være på.

1. Installer Tailscale på PC og telefon med samme konto.
2. Kjør `tailscale serve --bg 8765` på PC-en. Den viser en adresse som slutter på `.ts.net`.
3. Skriv `mobil <adressen uten https://>` i appen på PC-en og trykk Enter.
4. Åpne adressen på telefonen og velg «Legg til på Hjem-skjerm».

Alle enheter på din Tailscale-konto får tilgang. Ikke bruk `tailscale funnel`, som åpner for hele internett. Slå av med `mobil av`.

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
