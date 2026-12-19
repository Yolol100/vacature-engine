import unittest
from scripts.build_release_bundle import source_files, ROOT

class FullRuntimeBundleTests(unittest.TestCase):
    def test_required_runtime_included(self):
        paths={p.relative_to(ROOT).as_posix() for p in source_files()}
        for path in ('src/vacature_engine/simple.py',
                     'ingestion/src/vacature_ingestion/vacancy_review_policy.py',
                     'ingestion/src/vacature_ingestion/joint_intake.py',
                     'ingestion/src/vacature_ingestion/handoff_replay_guard.py',
                     'application-assistant/runner.cjs',
                     'deployment/novacloud/vacancy_broker.py',
                     'deployment/novacloud/connector_egress.py'):
            with self.subTest(path=path): self.assertIn(path, paths)
    def test_no_test_environment_artifacts(self):
        for p in source_files():
            with self.subTest(path=str(p)):
                self.assertFalse(any(x in ('node_modules','.venv','.git','__pycache__') for x in p.parts))
