import ast
import importlib
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock

extras = Path(__file__).resolve().parents[2] / 'providers/multiACE-1.94/klipper/extras'
pkg = types.ModuleType('dryer_limit_tests')
pkg.__path__ = [str(extras)]
sys.modules[pkg.__name__] = pkg
if 'serial' not in sys.modules:
    sys.modules['serial'] = types.ModuleType('serial')
    sys.modules['serial'].SerialException = OSError
driver = importlib.import_module(pkg.__name__ + '.ace_protocol_ace2k')

class DryerLimitTest(unittest.TestCase):
    def setUp(self):
        self.link = driver.Ace2kLink(types.SimpleNamespace(is_open=True), clock=lambda: 1.)
        self.link.dictionary = Mock()
        self.link.dictionary.has.return_value = True
        self.link.dictionary.constant.side_effect = lambda key, default: default
        self.link._dryer_state = Mock(return_value=0)
        self.link._dryer_call = Mock(return_value='ok')

    def test_accepts_exactly_65(self):
        result = self.link._dryer_request('drying', {'temp': 65, 'duration': 60}, 1)
        self.assertEqual(result['code'], 0)
        self.link._dryer_call.assert_called_once_with('ace2k_dryer_start', target_c=65, minutes=60)

    def test_rejects_66_without_sending_heat_command(self):
        result = self.link._dryer_request('drying', {'temp': 66, 'duration': 60}, 1)
        self.assertNotEqual(result['code'], 0)
        self.link._dryer_call.assert_not_called()

    def test_restored_auto_dry_temperature_obeys_limit(self):
        # Exercise the real effective-settings method with a previously saved
        # override from a release that allowed 70 C.
        tree = ast.parse((extras / 'ace.py').read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'MultiAce')
        method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '_auto_dry_for')
        module = ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[]))
        namespace = {}
        exec(compile(module, 'ace.py', 'exec'), namespace)
        host = types.SimpleNamespace(auto_dry_default={'temp': 50},
                                     _auto_dry_cfg={'0': {'temp': 70}},
                                     max_dryer_temperature=65)
        self.assertEqual(namespace['_auto_dry_for'](host, 0)['temp'], 65)
        self.assertEqual(host._auto_dry_cfg['0']['temp'], 70)

    def test_honors_lower_device_limit(self):
        self.link.dictionary.constant.side_effect = lambda key, default: 55 if key == 'ACE2K_DRYER_TARGET_MAX_C' else default
        result = self.link._dryer_request('drying', {'temp': 56, 'duration': 60}, 1)
        self.assertNotEqual(result['code'], 0)
        self.link._dryer_call.assert_not_called()

    def test_raw_dryer_commands_refuse_66_without_dispatch(self):
        tree = ast.parse((extras / 'ace.py').read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'MultiAce')
        methods = [n for n in cls.body if isinstance(n, ast.FunctionDef)
                   and n.name in ('cmd_A_DRY', 'cmd_A_DRYTEMP')]
        namespace = {}
        exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])),
                     'ace.py', 'exec'), namespace)
        host = types.SimpleNamespace(max_dryer_temperature=65, dry_auto_roll=False,
                                     _v2_resolve_ace=lambda g: 0,
                                     _ace_error=lambda *a, **kw: ValueError('temperature'),
                                     _v2_dispatch_and_wait=Mock())
        command = types.SimpleNamespace(get_int=lambda *args: 66)
        for name in ('cmd_A_DRY', 'cmd_A_DRYTEMP'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                namespace[name](host, command)
        host._v2_dispatch_and_wait.assert_not_called()

if __name__ == '__main__':
    unittest.main()
