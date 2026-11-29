"""Exercise the bulk-return guard from the merged provider."""
import ast
import logging
from types import SimpleNamespace
import unittest

from compose_1923 import SOURCE


class BulkReturnEvidenceTest(unittest.TestCase):
    def test_unmeasured_retract_reports_failure_for_its_own_operation(self):
        feed = SOURCE / 'klipper/extras/filament_feed_ace.py'
        tree = ast.parse(feed.read_text())
        method = next(node for node in ast.walk(tree)
                      if isinstance(node, ast.FunctionDef) and node.name == '_unit_retract_short')
        namespace = {'logging': logging}
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(feed), 'exec'), namespace)
        verify = namespace[method.name]
        report = {'running': False, 'kind': 'retract', 'slot': 2, 'seq': 7,
                  'short': 0, 'unmeasured': True, 'stop': 'lost_event'}
        feed = SimpleNamespace(_unit_motion=lambda slot: report)

        self.assertTrue(verify(feed, 0, 2, 6))
        self.assertFalse(verify(feed, 0, 2, 7))
        self.assertFalse(verify(feed, 0, 0, 6))
        report.update(unmeasured=False, stop='distance')
        self.assertFalse(verify(feed, 0, 2, 6))
