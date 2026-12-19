import json,unittest
from vacature_ingestion.browser_export_intake import import_browser_export
class BrowserExportTests(unittest.TestCase):
 def test_actual_export_contract(self):
  rows={'schema':'vacancy-browser-export.v1','results':[{'url':'https://jobs.itlive.nl/wordpress-developer-junior'},{'url':'https://upwork.com/jobs/test'}]}
  out=import_browser_export(json.dumps(rows),[{'url':'https://wordpress.org/'}])
  self.assertEqual(out['browser']['input'],2)
  self.assertEqual(out['browser']['reasons']['freelance_marketplace'],1)
  self.assertEqual(out['browser']['marketplace_output'],0)
 def test_invalid_export(self):
  with self.assertRaises(ValueError):import_browser_export('{}')

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]