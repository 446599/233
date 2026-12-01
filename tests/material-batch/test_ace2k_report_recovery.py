import importlib
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock


extras = Path(__file__).resolve().parents[2] / 'providers/multiACE-1.94/klipper/extras'
pkg = types.ModuleType('ace2k_report_tests')
pkg.__path__ = [str(extras)]
sys.modules[pkg.__name__] = pkg
if 'serial' not in sys.modules:
    sys.modules['serial'] = types.ModuleType('serial')
    sys.modules['serial'].SerialException = OSError
driver = importlib.import_module(pkg.__name__ + '.ace_protocol_ace2k')


class ReportRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.link = driver.Ace2kLink(types.SimpleNamespace(is_open=True), clock=lambda: 1.)
        self.link._ready = True
        self.link.clock_freq = 120000000
        self.link.dictionary = Mock()
        self.link._call = Mock(return_value=None)
        self.link._send = Mock(return_value=True)
        self.link._pump = Mock()
        self.link._sensors = (1., 0)

    def request(self, method='get_status'):
        return self.link._execute({'id': 1, 'method': method})

    def test_notice_restores_all_reports_once_outside_dispatch(self):
        self.link._dispatch('ace2k_reports_off', {})
        self.link._send.assert_not_called()
        self.request()
        periods = [call.args[0] for call in self.link._send.call_args_list
                   if call.kwargs == {'rest_ticks': 120000000}]
        self.assertEqual(periods, [command for command, _ in driver.REPORT_PERIODS])
        self.link._send.assert_called_with('ace2k_lane_polarity_query')
        calls = self.link._send.call_count
        self.request()
        self.assertEqual(self.link._send.call_count, calls)

    def test_partial_subscription_is_retried_on_next_request(self):
        self.link._dispatch('ace2k_reports_off', {})
        self.link._send.side_effect = [None] + [True] * (2 * len(driver.REPORT_PERIODS) + 1)
        self.request()
        self.assertTrue(self.link._reports_off)
        self.request()
        self.assertFalse(self.link._reports_off)

    def test_stop_precedes_subscription(self):
        self.link._dispatch('ace2k_reports_off', {})
        self.link._motion = Mock()
        self.request('stop_feed_filament')
        self.link._motion.assert_called_once_with('stop_feed_filament', {}, 1)
        self.link._send.assert_not_called()
        self.assertTrue(self.link._reports_off)

    def test_polarity_is_optional_and_uses_mcu_lane_order(self):
        slots = self.request()['result']['slots']
        self.assertTrue(all('encoder_polarity' not in slot for slot in slots))
        self.link._dispatch('ace2k_lane_polarity', {'states': b'\x02\x01\x00\x02'})
        self.link._dispatch('ace2k_lane_polarity', {'states': b'\x02\x01'})
        slots = self.request()['result']['slots']
        self.assertEqual([slot['encoder_polarity'] for slot in slots],
                         ['reversed', 'normal', 'unknown', 'reversed'])
