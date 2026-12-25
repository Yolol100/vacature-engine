"""Protect the module discovery ordering required by Python isolated mode."""
import unittest
from pathlib import Path

class BrokerIsolatedImportTests(unittest.TestCase):
 def test_trusted_module_path_before_detection(self):
  source=(Path(__file__).resolve().parents[1]/'deployment/novacloud/vacancy_broker.py').read_text()
  self.assertLess(source.index('sys.path.insert(0, str(Path(__file__).resolve().parent))'),source.index("importlib.util.find_spec('vacature_ingestion')"))
