# Vacature Radar — uitvoerprompt voor overlap, QA en opruiming

## Doel
Verbeter het bestaande `Yolol100/vacature-engine` zonder tweede broneigenaar,
zonder privacyverlies en zonder onbewezen "volledige" vacaturedekking te claimen.

## Bronautoriteit en rollen
- Live Vacature Register `Config` en `Bronnen` bepalen het beleid en de actieve bron-ID's.
- Google Apps Script haalt goedgekeurde directe ATS/RSS-feeddata op en schrijft
  uitsluitend onbevestigde kandidaten in de bestaande Radar.
- GitHub Actions onderzoekt geplande openbare browser/web-bronnen; laat de
  expliciet aan Apps Script gedelegeerde fastlane-ID's ongemoeid.
- Een op verzoek uitgevoerde `deep`-scan mag alle actieve 233 bron-ID's proberen,
  inclusief directe ATS-adapters, zonder te claimen dat iedere vacature is ontdekt.
- De skill `vacature-search` doet officiële verificatie. Alleen bevestigde
  volledig remote functies, uitvoerbaar vanuit Nederland en met materiële
  WordPress/WooCommerce/Elementor/webdesign/frontend-werkzaamheden worden getoond.
  Maximaal twee secundaire feiten mogen bij voorlopige kandidaten ontbreken;
  onbekende Nederlandse werktoestemming betekent niet geverifieerd.

## Uitvoering (bewijs vóór conclusie)
1. Lees eerst het actuele Register, Radar, de actieve skills en GitHub-code.
   Controleer status/versies/trigger zonder bestaande configuratie te overschrijven.
2. Maak een baseline in een geïsoleerde branch; leg rollback vast.
3. Pas de kleinste veilige wijziging toe. Gebruik precies één centrale
   kandidaatwachtrij en bestaande URL-/ATS-ID-/werkgever-functie-deduplicatie.
   Bewaar verschillende functies op dezelfde careers-URL afzonderlijk.
4. Scan alleen publieke gegevens in GitHub. Publiceer geen kandidaat-CV,
   persoonsgegevens, application history, tokens of private Drive-data.
5. Test positieve en negatieve scenario's: 30-minutentrigger; single trigger;
   elke actieve bron-ID één uitkomst; gescheiden fastlane; volledige on-demand
   scan; time-outs, 403/429, geblokkeerde zoekmachines, JSON/schema-mismatch,
   ongeldige URLs, stale snapshots, dubbele bron-ID; vacaturedoublure;
   reeds gesolliciteerd/afgewezen; verschillende ATS-ID's; volledig remote;
   Nederland werktoestemming; vakinhoud; missende secundaire feiten; geen
   auto-sollicitaties en geen automatische promotie van een kandidaat.
6. Draai bestaande offline JS/Python suites, CI en gecontroleerde productie-
   readbacks. Noteer dependencies en externe beperkingen apart van codefouten.
7. Herstel uitsluitend aantoonbare gebreken, hertest, voer een onafhankelijke
   veiligheids-/privacyreview uit en controleer diff, secrets en scope.
8. Ruim alleen aantoonbaar overbodige tijdelijke bestanden en dubbele
   technische routes op. Behoud alle historiek, bron-ID's, CV's, dossiers
   en traceerbare werkresultaten. Geen destructieve live cleanup zonder
   betrouwbare backup en controleerbare vervanger.
9. Open PR en merge pas wanneer relevante CI en regressies slagen. Live Apps
   Script-deploy alleen na exacte codehash-, trigger- en rollbackreadback.
   Verwar GitHub-succes niet met live Google Script-synchronisatie.

## Acceptatie
Rapporteer per onderdeel PASS, NO_CHANGE, PARTIAL, BLOCKED of NOT_RUN;
met testbewijs, gewijzigde bestanden, commit/PR, huidige runtimebron en
resterende risico's. Claim nooit 100% dekking of geverifieerde vacatures
op basis van een bereikbare homepage of zoekresultaat.
