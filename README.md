# Vacature Engine

Eén aangevraagde zoekopdracht, één openbare GitHub-verzamelroute en één [Vacature Register](https://docs.google.com/spreadsheets/d/1Owg3s5ZzPuCYTucp6ArgUNoWijKDr2TwvgbAUsJWdz0/edit). Muse beheert het register en het vacaturebeleid; Webactueel Workflow is de enige controller.

## Normale zoekflow

Volg uitsluitend de [actuele vijfstappenroute](docs/GITHUB-PUBLIC-ROUTE.md). Die beschrijft de toegestane zoekbronnen, private beoordeling, ontdubbeling, exacte linkcontrole en oplevering. Het openbare resultaat bevat geen kandidaatfit, privéhistorie of registerwrites.

Gebruik één noodzakelijke private registerbatch. Raadpleeg JobSnapshots en mailbox alleen bij ontbrekend bewijs of onduidelijke historie; behoud eerdere sollicitaties en expliciete uitsluitingen. Geen tweede scan, timer, betaalde route of gegokt bewijs.

## Alleen op afzonderlijk verzoek

Cv, motivatie en sollicitatievoorbereiding zijn geen standaard zoekstappen; volg de live Config en bestaande [application boundary](docs/FORM-APPLICATION-PACK.md). Alleen een expliciet goedgekeurde exacte batch mag na de vereiste preflight worden verzonden of ingediend. De repository verstuurt niets. De bestaande `vacature_engine.mail_artifacts.verify_unsent_eml_cv` kan aangeleverde conceptbytes en de exacte DOCX-bijlage controleren; geen verzending of registerwrite.

## Grenzen

- `vacature-engine` does not generate CV or motivation prose; it does not infer candidate experience.
- Preserve the canonical Register, candidate evidence, feedback and application history; no private history leaves the authorized private review route or enters public GitHub artifacts.
- GitHub Actions provides offline CI and the explicit on-request public workflow, never scheduled vacancy searches.
- No automatic source promotion, new score model, second collector or fabricated verification.

## Historische en technische naslag

De oude [VPS-data-first providerroute](ingestion/docs/PROVIDER-CHAIN.md), [private review- en rankingcontracten](docs/VERIFIED-RANKING-HANDOFF.md) en bestaande parsers, helpers en broncatalogi blijven onderhouds- en herstelcontext. Zij vormen geen tweede actieve zoekroute of bron voor actuele policy. Laat de VPS-reserve en bijbehorende historie intact totdat de volledige vervangende keten bewezen is. De [actuele vijfstappenroute](docs/GITHUB-PUBLIC-ROUTE.md) bepaalt de cutover-voorwaarden.
