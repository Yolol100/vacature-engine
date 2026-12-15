# Vacature Engine

Eén handmatige zoekopdracht, één bestaande API/ATS/feed-first engine en één [Vacature Register](https://docs.google.com/spreadsheets/d/1Owg3s5ZzPuCYTucp6ArgUNoWijKDr2TwvgbAUsJWdz0/edit). Webactueel Workflow is de enige controller; de vacature-search-skill bepaalt de inhoudelijke route.

## Normale zoekflow

1. **Context:** lees in één noodzakelijke registerbatch de live Config, vacature- en sollicitatiehistorie (Vacatures, Applications, ApplicationEvents), Feedback en relevant CandidateEvidence. Hervat dezelfde zoekopdracht met een geldige runreceipt van vandaag uitsluitend wanneer policy-hash, bronrapporthash en actieve engine-pin overeenkomen. Een bewust nieuwe expliciete zoekopdracht krijgt precies één actuele data-first run, ook op dezelfde dag. JobSnapshots alleen bij ontbrekend bewijs; mailbox alleen bij onduidelijke historie.
2. **Zoeken:** gebruik één bestaande, geautoriseerde NovaCloud data-first run volgens het [providercontract](ingestion/docs/PROVIDER-CHAIN.md). Behoud de verplichte probe, offline plan en live start wanneer een nieuwe run nodig is. Lees het exacte rapport via de bestaande status- en pagineringsroute. Geen legacy registered-first-route, tweede volledige scan of automatische achtergrondscan. Hervat alleen ontbrekende pagina's van dezelfde run.
3. **Verifiëren:** dedupliceer op exacte vacature-URL of stabiel ATS-ID; bescherm eerdere sollicitaties en expliciete uitsluitingen. Controleer de officiële werkgevers- of ATS-pagina eenmaal per resterende kandidaat, waar toegestaan parallel. De live Config bepaalt alle harde eisen, waaronder oorspronkelijke publicatiedatum, remote werken vanuit Nederland, high-income werkgever/hiring market, taal, materiële WordPress-fit, gegarandeerd bruto contractloon en kandidaatbewijs. Pas de bestaande private [final review en ranking](docs/VERIFIED-RANKING-HANDOFF.md) toe; onbekend bewijs blijft pending.
4. **Opleveren:** gebruik de bestaande gerichte ChatGPT-web/browserfallback uitsluitend bij tekort en wanneer Config dit vereist/toestaat. Freehire is hoogstens één aanvullende discovery-fallback volgens de actieve skill; zonder officiële functielink geen geverifieerde match. Lever maximaal vijf unieke geverifieerde vacatures met officiële links en bewijs, plus pending-aantallen, brondekking en echte blokkades. Geen opvulresultaten.

## Alleen op afzonderlijk verzoek

Cv, motivatie en sollicitatievoorbereiding zijn geen standaard zoekstappen; volg de live Config en bestaande [application boundary](docs/FORM-APPLICATION-PACK.md). Alleen een expliciet goedgekeurde exacte batch mag na de vereiste preflight worden verzonden of ingediend. De repository verstuurt niets. De bestaande `vacature_engine.mail_artifacts.verify_unsent_eml_cv` kan aangeleverde conceptbytes en de exacte DOCX-bijlage controleren; geen verzending of registerwrite.

## Grenzen

- `vacature-engine` does not generate CV or motivation prose; it does not infer candidate experience.
- Before preparing a shortlist, always review prior vacancies/applications and
   `Feedback` in the canonical Register. This is part of the single register batch in step 1.
- No personal application history leaves Google Sheets.
- GitHub Actions retains offline CI, not live or scheduled vacancy searches.

Het Vacature Register blijft de bron van waarheid; alle bestaande tabbladen, historie, Feedback, CandidateEvidence, JobSnapshots en cv's blijven behouden. Bronnen is geen primaire zoekinput; alleen bij nul geverifieerde rollen kan het volgens de bestaande fallback als vrijblijvende onderzoekshulp dienen. Geen registerwrites tijdens normaal zoeken, behalve bij uitdrukkelijk toegestane Config-trigger of verzoek. Geen betaalde routes, Google/SerpApi/SearXNG, automatische bronpromotie, tweede scanner, nieuw scoremodel of verzonnen kandidaatbewijs. Privébewijs blijft buiten de acquisitieworker en GitHub.

De primaire broncatalogus blijft de bestaande current_discovery planner met ingestion/source-specs.deploy.json; historische parsers en helpers blijven compatibel. NovaCloud voert acquisitie uit; ChatGPT coördineert en beoordeelt met de bestaande private review. GitHub Actions draait alleen de bestaande regressietests en statische beveiligingsanalyse (ingestion-tests.yml), geen live of geplande zoekopdrachten.
