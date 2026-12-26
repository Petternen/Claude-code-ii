# Investeringsrådgiver: plan

## Rammer

| Tema | Valg |
|---|---|
| Bruker | Kun eier, egen portefølje |
| Megler | SpareBank 1, aksjesparekonto (ASK) |
| Univers | Hovedsakelig aksjer i OSEBX |
| Horisont | 10 år, med hyppigere bytte av enkelte aksjer |
| Tålt fall | 50 % |
| Stil | Hovedsakelig enkeltaksjer |
| Råd | Ukentlig, pluss varsel ved viktige hendelser |
| Utførelse | Eier legger inn ordre selv fra ferdig ordreliste |
| Størrelse | 100 000 kr, starter i kontanter |

## Kostnader styrer designet

Kurtasje: 0,05 %, minimum 95 kr (enkelte banker oppgir 79 kr). Beregnet med 95 kr:

| Handel | Kurtasje én vei | Kjøp og salg |
|---|---|---|
| 5 000 kr | 1,90 % | 3,80 % |
| 10 000 kr | 0,95 % | 1,90 % |
| 20 000 kr | 0,48 % | 0,95 % |

Spread kommer i tillegg. Ett bytte i måneden (ett salg og ett kjøp) koster
2 280 kr i året, 2,28 % av 100 000 kr.

## Regler, startverdier som testes i fase 3

- 7-10 aksjer, maks 15 % per aksje og 30 % per sektor.
- Kjernedel ca. 70 %: vurderes kvartalsvis.
- Aktiv del ca. 30 %: vurderes ukentlig, maks ett bytte i måneden.
- Minste ordre 10 000 kr. Nye innskudd brukes til rebalansering før salg.
- Et bytte foreslås bare når forventet fordel er minst to ganger kostnaden.
- Ved 25 % fall fra toppen: full gjennomgang. Ved 40 %: stopp i nye kjøp til eier har bekreftet strategien.
- Referanse: OSEBX med utbytte, etter kostnader.

## Ukentlig flyt

1. Hent sluttkurser, børsmeldinger og valuta automatisk.
2. Ranger aksjene på verdi, kvalitet, momentum og risiko.
3. Claude leser meldinger, oppgir kilde og argumenterer mot hvert forslag.
4. Lag ordreliste: ticker, antall, limitkurs, kurtasje og begrunnelse.
5. Eier godkjenner eller avviser fra tastaturet og legger inn ordren i SpareBank 1.
6. Loggfør rådet og mål det mot OSEBX.

Varsler: resultatvarsel, emisjon, utbyttekutt, oppkjøpsbud, handelsstans og kursfall over 10 % på en dag.

## Faser

| Fase | Leveranse | Ferdig når |
|---|---|---|
| 1 (bygget) | Import av beholdning, kurser, oversikt | Tallene stemmer med SpareBank 1 |
| 2 (bygget) | Regelmotor og ordreliste | Tester er grønne |
| 3 (delvis) | Historisk test med kostnader | Testet på data den ikke er tilpasset, inkludert avnoterte selskaper |
| 4 (bygget) | Børsmeldinger og AI-analyse | Alle påstander har kilde |
| 5 (bygget) | Ukesrapport og varsler | Fire uker stabil drift |
| 6 (startet) | Papirhandel i 3-6 måneder | Eier godkjenner bruk med ekte penger |

Hvis strategien ikke slår OSEBX etter kostnader i fase 3, anbefales indeksfond som kjerne.

## Prognoser

Prognosen er en sannsynlighet, ikke et kursmål: «58 % sjanse for å slå OSEBX de neste 6 månedene».

1. Mål: avkastning minus OSEBX, 1, 6 og 12 måneder frem.
2. Signaler: momentum, verdi, kvalitet, lav risiko, resultatoverraskelser og innsidehandel.
3. Bare opplysninger som var kjent på prognosedagen brukes.
4. Start med lik vekting av signalene. En mer avansert modell tas bare i bruk hvis den er bedre på usette data.
5. Rullende test: tilpass på gamle år, prøv på det neste, flytt frem.
6. Sammenlign med tre enkle alternativer: OSEBX, lik vekt i alle aksjer og tilfeldig utvalg.
7. Kalibrer: av prognosene på 60 % skal omtrent 60 % slå til.
8. Alle prognoser låses med dato og måles i appen.

Feilkilde: dagens indeksliste mangler selskaper som falt ut. En test på bare disse blir for god.

## Strategitest

Ti strategier handler fiktivt med samme kapital, kurtasje (0,05 %, minimum 95 kr) og antatt spread (0,15 % per handel).
Reglene endres ikke underveis. Nye ideer blir nye strategier med egen startdato.

Krav for å anbefale en strategi med ekte penger:

1. Slår minst 90 % av tilfeldige porteføljer i historisk test.
2. Slår OSEBX i begge halvdeler av testperioden.
3. Oppfører seg som ventet i minst 6 måneder med papirhandel.
4. Største fall er innenfor 50 %.

Kjente svakheter: avnoterte selskaper mangler, regnskapstall finnes bare for fire år, og emisjoner kan være feil justert hos kilden.

## Teknikk

Python og SQLite, lokal webapp styrt fra tastatur på PC og med trykk på mobil. Datakilder ligger bak et felles grensesnitt, så de kan byttes.

## Uavklart

- Om SpareBank 1 kan eksportere beholdning. Ellers: innliming eller skjermbilde.
- Kilde for regnskapstall, og historikk for avnoterte selskaper.
- Vilkår for bruk av Yahoo-data (uoffisielt grensesnitt).

## Datakilder, testet 26.12.2026

| Kilde | Resultat |
|---|---|
| Yahoo Finance | Virker: 10 år daglige kurser for EQNR og OSEBX, utbytte for EQNR. 16 dager mangler verdi for OSEBX |
| Norges Bank | Virker: EUR/NOK |
| Euronext, NewsWeb | Sidene svarer, uthenting av innhold er ikke testet |
| EODHD | Kan nås, men avviste demonøkkelen. Krever betalt nøkkel |
