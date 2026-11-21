# Radar bronverdeling (2026-11)

## Taken en modus
- Geplande GitHub-runs en Windows-watchdog `mode=full`: 233 bron-ID's aanwezig; momenteel 13 ondersteunde Apps Script-ID's uitsluitend `delegated_fastlane` (`checked_at` leeg) en 220 publieke GitHub-URL-checks. De Apps Script-fastlane bezit die 13 directe ATS/RSS-bronnen. De vier technische `publicfeeds`-descriptors zijn niet geïmplementeerd in Apps Script en worden daarom juist door GitHub gecontroleerd. Het Register blijft eigenaar van bronstatus; dit onderscheid voorkomt stille dekkingsgaten en dubbele scans.
- Handmatige `mode=deep`: probeert elk van de 233 actuele actieve bron-ID's rechtstreeks, inclusief de gedelegeerde bronnen, voor een volledige, expliciet verzochte brondekkingsaudit. Deze controle kan technisch beperkt zijn en bewijst niet dat iedere vacature is gezien.
- Apps Script is de enige schrijver van onbevestigde radar-kandidaten in Google Sheets; GitHub publiceert alleen openbare gegevens naar `radar-public-data/latest.json`.
- De Register `Bronnen` en `Config` zijn de enige autoriteit voor bronstatus en beleidscriteria.
- Duplicaten, sollicitatiehistorie, geografische toegang en beroepsfit worden niet afgeleid uit enkel een publieke zoekindex. Definitieve verificatie gebeurt uitsluitend in `vacature-search` op expliciet verzoek.

## Onafhankelijkheidscontrole
Per run is `source_count = attempted + delegated_fastlane + remaining` slechts waar wanneer alle andere statuses expliciet als `remaining` worden gerapporteerd; volg hiervoor de daadwerkelijke `checked_at` en `delegated_fastlane` velden. Een gedelegeerde bron telt niet als HTTP-fout en evenmin als door GitHub bezocht. De dashboardwaarde 'openbare checks' is uitsluitend GitHub's daadwerkelijke bezoeken. Een broncheck is nooit gelijk aan een geverifieerde vacature.

## Test- en uitrolregels
Draai `node --test automation/google-apps-script/radar.test.cjs` en `python -m unittest discover -s ingestion/tests -p test_scheduled_worker.py`; volledige CI omvat eigen dependencies uit `ingestion/pyproject.toml`. PR review en succesvolle CI vóór samenvoegen. Voor Apps Script geldt apart: gecontroleerde exact-code sync, triggers, live Config, en readback; GitHub-merging is geen automatisch Apps Script-deploy.
