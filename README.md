# Vacature Engine - on-demand API, ATS en feed discovery

Deze repository is alleen een hulpmiddel voor handmatig zoeken, beoordelen en het voorbereiden van sollicitaties. Er worden geen vacatures automatisch gescand, geen achtergrondschema's gestart en geen sollicitaties verstuurd.

## Enige bron van waarheid
Het [Vacature Register](https://docs.google.com/spreadsheets/d/1Owg3s5ZzPuCYTucp6ArgUNoWijKDr2TwvgbAUsJWdz0/edit) blijft intact, inclusief Config, Bronnen, Vacatures, Applications, ApplicationEvents, Feedback, CandidateEvidence en JobSnapshots. Sollicitatiegeschiedenis en cv's worden niet in deze repository opgeslagen en niet verwijderd.

## Handmatig zoeken
1. Alleen na een expliciet gebruikersverzoek: lees live Config en de bestaande sollicitatiehistorie (Vacatures, Applications, ApplicationEvents en Feedback), met relevant kandidaatbewijs. Bronnen is geen primaire zoekinput.
2. Gebruik de [API/ATS/feed-first zoekroute](ingestion/docs/PROVIDER-CHAIN.md): compacte beoordeelde datakoppelingen, actuele gerichte API-queries en onafhankelijk bevestigde dynamische ATS-tenants. Geen automatische HTML-discovery of oude bronnenlijst. Verifieer de resultaten; zoek bij tekort via de bestaande geautoriseerde ChatGPT-web/browser-route. Alleen bij nul geverifieerde rollen kan Bronnen als vrijblijvende online onderzoekshulp worden geraadpleegd. Geen achtergrondscans.
3. Controleer originele publicatiedatum, volledig remote werken vanuit Nederland, taal, betrouwbaarheid en passend WordPress-, WooCommerce- of Elementor-werk, inclusief relevant UX/UI- of frontendwerk binnen dit ecosysteem.
4. Verwijder dubbele of al afgewezen/ingediende rollen uit de shortlist. Onbewezen kandidaten zijn nooit geverifieerde vacatures. Sla relevante handmatig gecontroleerde gegevens alleen op in het originele Vacature Register.
5. Maak desgevraagd een cv/sollicitatieconcept. Voorbereiding blijft de standaard. Alleen de uitvoerende `vacature-search`-workflow mag een expliciet goedgekeurde exacte sollicitatiebatch inclusief indiening afhandelen wanneer de actuele Register Config, actieve skills, werkgeverinstructies en runtime/QA-gates dat toestaan. De repository zelf verstuurt niets. Zie [Form application pack boundary](docs/FORM-APPLICATION-PACK.md).

De primaire broncatalogus staat in de bestaande current_discovery planner; ingestion/source-specs.deploy.json levert de hergebruikte adapterdefinities. Het oude bronnenregister blijft read-only beschikbaar voor de optionele onderzoeksfallback, niet als uitvoeringsplan. Oude live zoekentrypoints worden niet gebruikt. Historische parsers, receipts en pure ranking-/historiehelpers blijven compatibel totdat de vervanging is vrijgegeven. Google/SerpApi/SearXNG en betaalde routes blijven uitgeschakeld.

## Controles
.github/workflows/ingestion-tests.yml draait uitsluitend regressietests en statische codebeveiligingsanalyse bij push, pull request of handmatige CI-start, geen tijdgestuurde vacaturezoekopdrachten of live brononderzoek. Het bronregister, motivatiebrieven, cv's en sollicitatiegeschiedenis blijven extern in hun bestaande opslag.

## Scheiding van taken
`vacature-engine` does not generate CV or motivation prose.

Voor een lokaal `.eml`-concept kan `vacature_engine.mail_artifacts.verify_unsent_eml_cv` controleren of de actuele DOCX exact als bijlage is opgenomen. Controleer desgewenst ook ontvanger en onderwerp. De helper leest alleen aangeleverde bytes; hij verstuurt geen e-mail en wijzigt het Register niet.
The `Feedback` tab in the Vacature Register is mandatory input before preparing a shortlist.

## Veiligheidsgrenzen
GitHub Actions retains offline CI, maar voert geen geplande zoekopdrachten uit.
De zoekhelper does not infer candidate experience; het maakt geen feiten of sollicitaties aan.
Vóór een nieuwe shortlist: always review prior vacancies/applications and
   `Feedback` in het canonieke Register om doublures te voorkomen.

No personal application history leaves Google Sheets.
