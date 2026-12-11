# Vacatureflow: stappenplan, checklist en scorekaart

Stand 12 december 2026 (Vietnam). De productiescore blijft indicatief **7/10**: dit voorstel is geïsoleerd getest, de actuele combinatie van echte bronnen en productie nog niet opnieuw.

## Wat nu is gedaan

- [x] Webactueel-workflow + vacature-skill als regie; register als bronlijst, GitHub voor code, NovaCloud voor uitvoering. Geen nieuwe scheduler, plug-in of betaalde API.
- [x] Dezelfde ingelezen laatste pagina en afronding in één atomaire opslag. Tussentijdse pagina's blijven opgeslagen vóór het volgende verzoek. Onderbreking, fouten en het teruglezen van rapporten worden niet omzeild.
- [x] Extra uitkomst naast de bestaande technische status. ‘Vacaturerecords gevonden’, ‘exact werkgeversbord leeg’, ‘officiële nulmelding gezien’, ‘lijst niet bevestigd’, ‘geblokkeerd’ en ‘niet bereikt’ worden onderscheiden. Een overkoepelend ATS telt niet als leeg doordat één werkgever leeg is. Een ruwe vacature is geen match; de nieuwe velden veranderen geen selectie of zoekrechten.
- [x] A/B: zeven paren met wisselende volgorde, dezelfde 198 **fictieve** bronrijen, 4 workers en dezelfde antwoorden (zonder netwerk). Onafhankelijke vergelijking van bron- en taakstatussen, ruwe vacature-identiteiten, antwoordhashes, oproepen en nul inhoudelijke schrijf-/inzendacties. Alle 14 resultaten hebben dezelfde genormaliseerde hash. Beide: 198 verzoeken, 163 dezelfde voorlopige vacatures, 7 blokkades, 28 onbevestigde lijsten. Opslagacties **589 → 398** (-32,4%); mediaan **1,1817 → 0,8416 seconde** (-28,8%). Dit meet lokaal reken- en schrijfwerk, niet de snelheid van NovaCloud of de echte bronnen.
- [x] Regressietests op het normale codepad, waaronder een storing tussen twee pagina's. Een pagina die al is opgehaald blijft in de voortgang staan.
- [ ] Vergelijk de twee GitHub-revisies via dezelfde bevoegde runtime en bronlijst. Noteer afzonderlijk ophalen, officiële controle, eventuele online aanvulling en het private pakket. Gebruik de reeds geplande ronde als live referentie; geen extra volledige scan nu.
- [ ] Verwerk daarna de grootste **relevante** gaten: eerst officiële (liefst Nederlandse) werkgevers met aantoonbare WordPress/UX-rollen, een toegestane ATS-feed en stabiele bron. Laat geweigerde routes ongemoeid. Vervang op bewezen aanbod en unieke dekking, niet om de score op te poetsen. Controleer dat oude bronhistorie behouden blijft.
- [ ] Beoordeel nieuwe/oud bijgewerkte/gesloten/dubbele, al-beantwoorde, hybride en onduidelijke vacatures op een vaste gelabelde verzameling. Bij 0–4 bevestigde matches: één aanvullende zoekroute via Exa en Webzoek, officiële pagina voor beslissend bewijs; vergelijk unieke extra matches en niet het ruwe aantal hits. Bij 5: geen extra brede zoekronde; controleer privé-oplevering met Drive, relevante portfolio-bewijzen en zo nodig echte formuliervragen. Nooit automatisch indienen.

## Scorekaart

| Onderdeel | Indicatieve live score | Voor volle punten aantonen |
| --- | ---: | --- |
| Dekking en bereik | 1,5 / 3 | Elke actieve bron verantwoord; voorgestelde doelgrens: ≥90% bruikbare lijsten of controleerbare echte nulmeldingen op vaste relevante lijst in drie vergelijkbare rondes. Controleer de belangrijkste werkgevers apart; dezelfde feed telt niet tweemaal als onafhankelijk bereik. |
| Vacaturekwaliteit | 2,5 / 3 | Op vaste, afzonderlijk beoordeelde voorbeelden geen oude, gesloten, reeds gesolliciteerde of niet passende rollen toelaten; ook geen bekende goede rol missen. Werkelijke publicatiedatum, NL-remote, salaris bij echte uren en historie verifiëren. |
| Snelheid en herstel | 1,5 / 2 | Dezelfde of betere bronuitkomsten en resultaten bij gelijke omstandigheden. Meet tijd en verzoeken per fase; beoordeel ook uitschieters over meer rondes, niet enkel één snel voorbeeld. Rollback beschikbaar; fouten niet als ‘leeg’ tellen. |
| Samenwerking en oplevering | 1,5 / 2 | Eén aantoonbare volledige keten register → worker/GitHub → skills → officiële controle → zo nodig aanvulling → privéoplevering. Alleen het werkelijke aantal matches melden, nooit met minder goede kandidaten aanvullen. |

De historische ronde had 111 technisch bruikbare uitkomsten op 198 rijen; handcontrole ontdekte ook één bedrijvengids en scoped/dubbele leegtemeldingen. Dat is geen nieuwe telling na wijziging #417, geen volledig bereik en ook geen meting van alle vacatures op internet. Een 10 betekent aantoonbaar goed gedrag binnen afgebakende scope, niet altijd vijf rollen of 100% van internet.

## Wat niet doen

Geen maximale paralleliteit blind forceren. Geen blokkades omzeilen, geen ongedocumenteerde feeds of vergelijkbare data dubbel verzamelen, en geen Cache-Control/HTTP 304 inzetten zonder apart bewijs dat wijzigingen, sluitingen en fouten goed blijven werken. Geen nieuwe softwarelaag als GitHub, NovaCloud en Dot-tools al genoeg zijn.

## Onderbouwing

- [Stanford, Manning, Raghavan en Schütze: evalueren met vaste, beoordeelde voorbeelden](https://nlp.stanford.edu/IR-book/html/htmledition/information-retrieval-system-evaluation-1.html). Daaruit volgt de test met bekende goede en slechte rollen; vergelijk zowel onterechte treffers als gemiste goede vacatures.
- [Dean en Barroso, The Tail at Scale](https://research.google/pubs/the-tail-at-scale/) en [Google SRE: tijd, fouten en belasting samen meten](https://sre.google/sre-book/monitoring-distributed-systems/). Voor deze workflow: meet trage bronnen afzonderlijk en vergelijk het resultaat bij gelijke bronset.
- [AWS: time-outs en begrensd herproberen](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/). Eerst dubbele lokale opslag verwijderen; de bestaande grenzen per aanbieder niet versoepelen.
- [Google Search: oorspronkelijke vacaturedatum en verval](https://developers.google.com/search/docs/appearance/structured-data/job-posting). Officiële pagina blijft nodig; een platformtijd of herplaatsing telt niet vanzelf opnieuw.
