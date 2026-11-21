# Radar bronverdeling (2026-11)

## Taken en modus
- Geplande GitHub-runs en Windows-watchdog `mode=full`: controle van alle actieve bron-ID's, maar voor goedgekeurde directe ATS/RSS-bronnen uitsluitend `delegated_fastlane`; geen dubbele HTTP-check. Status `checked_at` blijft leeg voor deze IDs. De normale Apps Script-fastlane bezit deze directe API/RSS-checks.
- Handmatige `mode=deep`: probeert elk van de 233 actuele actieve bron-ID's rechtstreeks, inclusief de gedelegeerde bronnen, voor een volledige, expliciet verzochte brondekkingsaudit. Deze controle kan technisch beperkt zijn en bewijst niet dat iedere vacature is gezien.
- Apps Script is de enige schrijver van onbevestigde radar-kandidaten in Google Sheets; GitHub publiceert alleen openbare gegevens naar `radar-public-data/latest.json`.
- De Register `Bronnen` en `Config` zijn de enige autoriteit voor bronstatus en beleidscriteria.
- Duplicaten, sollicitatiehistorie, geografische toegang en beroepsfit worden niet afgeleid uit enkel een publieke zoekindex. Definitieve verificatie gebeurt uitsluitend in `vacature-search` op expliciet verzoek.

## Onafhankelijkheidscontrole
Per run is `source_count = attempted + delegated_fastlane + remaining` slechts waar wanneer alle andere statuses expliciet als `remaining` worden gerapporteerd; volg hiervoor de daadwerkelijke `checked_at` en `delegated_fastlane` velden. Een gedelegeerde bron telt niet als HTTP-fout en evenmin als door GitHub bezocht. De dashboardwaarde 'openbare checks' is uitsluitend GitHub's daadwerkelijke bezoeken. Een broncheck is nooit gelijk aan een geverifieerde vacature.

## Test- en uitrolregels
Draai `node --test automation/google-apps-script/radar.test.cjs` en `python -m unittest discover -s ingestion/tests -p test_scheduled_worker.py`; volledige CI omvat eigen dependencies uit `ingestion/pyproject.toml`. PR review en succesvolle CI vóór samenvoegen. Voor Apps Script geldt apart: gecontroleerde exact-code sync, triggers, live Config, en readback; GitHub-merging is geen automatisch Apps Script-deploy.
