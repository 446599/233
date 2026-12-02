import importlib
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock

extras = Path(__file__).resolve().parents[2] / 'providers/multiACE-1.94/klipper/extras'
pkg = types.ModuleType('rotation_driver_tests')
pkg.__path__ = [str(extras)]
sys.modules[pkg.__name__] = pkg
if 'serial' not in sys.modules:
    sys.modules['serial'] = types.ModuleType('serial')
    sys.modules['serial'].SerialException = OSError
driver = importlib.import_module(pkg.__name__ + '.ace_protocol_ace2k')


class DriverRotationTest(unittest.TestCase):
    def setUp(self):
        self.link = driver.Ace2kLink(types.SimpleNamespace(is_open=True), clock=lambda: 1.)
        self.link.dictionary = Mock()
        self.link.dictionary.has.return_value = True
        self.link.dictionary.constant.side_effect = lambda name, *args: int(name == 'ACE2K_FEED_DRY_ROTATE')
        self.link._dryer_state = Mock(return_value=2)
        self.link._in_use = 0
        self.link._native_exit = Mock()
        self.link._native_exit.reserved.return_value = False
        self.link._lanes_tick = Mock()
        self.link._next_seq = Mock(return_value=17)
        self.link._evidence_sensors = (1., 0)
        self.link._feed = (1., {'mode': bytes([0, 0, 0, 0])})
        self.params = {'index': 0, 'token_hi': 10, 'token_lo': 20}

    @staticmethod
    def answer(command, response, **kw):
        return {k: kw[k] for k in ('lane', 'seq', 'token_hi', 'token_lo')} | {'accepted': 1, 'stopped': 1}

    def test_unsupported_mcu_never_receives_command(self):
        self.link.dictionary.constant.side_effect = None
        self.link.dictionary.constant.return_value = 0
        self.link._call = Mock()
        self.assertNotEqual(self.link._dry_rotation_request('dry_rotate_start', self.params, 1)['code'], 0)
        self.link._call.assert_not_called()

    def test_present_inlet_is_never_rotated(self):
        self.link._call = Mock()
        self.link._evidence_sensors = (1., 1)
        self.assertNotEqual(self.link._dry_rotation_request('dry_rotate_start', self.params, 1)['code'], 0)
        self.link._call.assert_not_called()

    def test_empty_inlet_allows_rotation_despite_recorded_downstream_source(self):
        self.link._in_use = 1
        self.link._call = Mock(side_effect=self.answer)
        self.assertEqual(self.link._dry_rotation_request('dry_rotate_start', self.params, 1)['code'], 0)

    def test_old_recovery_record_does_not_block_empty_inlet(self):
        self.link._native_exit.blocked.return_value = True
        self.link._native_exit.reserved.return_value = False
        self.link._call = Mock(side_effect=self.answer)
        self.assertEqual(self.link._dry_rotation_request('dry_rotate_start', self.params, 1)['code'], 0)

    def test_active_lane_operation_is_not_interrupted(self):
        self.link._native_exit.reserved.return_value = True
        self.link._call = Mock()
        self.assertNotEqual(self.link._dry_rotation_request('dry_rotate_start', self.params, 1)['code'], 0)
        self.link._call.assert_not_called()

    def test_retry_uses_same_sequence_and_token(self):
        self.link._call = Mock(side_effect=[None, self.answer('x', 'y', lane=0, seq=17, token_hi=10, token_lo=20)])
        first = self.link._dry_rotation_request('dry_rotate_start', self.params, 1)
        second = self.link._dry_rotation_request('dry_rotate_start', self.params, 1)
        self.assertNotEqual(first['code'], 0)
        self.assertEqual(second['code'], 0)
        self.assertEqual(self.link._call.call_args_list[0].kwargs, self.link._call.call_args_list[1].kwargs)
        self.link._next_seq.assert_called_once_with(0)

    def test_stale_token_cannot_stop_new_rotation(self):
        self.link._call = Mock(side_effect=self.answer)
        self.assertEqual(self.link._dry_rotation_request('dry_rotate_start', self.params, 1)['code'], 0)
        wrong = dict(self.params, token_lo=21)
        self.assertNotEqual(self.link._dry_rotation_request('dry_rotate_stop', wrong, 2)['code'], 0)
        self.assertEqual(self.link._call.call_count, 1)
        self.assertEqual(self.link._dry_rotation_request('dry_rotate_stop', self.params, 2)['code'], 0)

    def test_stale_reply_is_not_accepted(self):
        self.link._call = Mock(return_value={'lane': 0, 'seq': 17, 'token_hi': 10, 'token_lo': 99, 'accepted': 1})
        self.assertNotEqual(self.link._dry_rotation_request('dry_rotate_start', self.params, 1)['code'], 0)
        self.assertIn(0, self.link._dry_rotations)  # retain ownership until token-checked stop

    def test_not_drying_does_not_start_motor(self):
        self.link._dryer_state.return_value = 0
        self.link._call = Mock()
        self.assertNotEqual(self.link._dry_rotation_request('dry_rotate_start', self.params, 1)['code'], 0)
        self.link._call.assert_not_called()

    def test_generic_terminal_event_does_not_release_token_ownership(self):
        self.link._call = Mock(side_effect=self.answer)
        self.assertEqual(self.link._dry_rotation_request('dry_rotate_start', self.params, 1)['code'], 0)
        self.link._on_event({'lane': 0, 'seq': 17, 'mode': 9, 'kind': 0})
        self.assertIn(0, self.link._dry_rotations)
        self.assertEqual(self.link._dry_rotation_request('dry_rotate_stop', self.params, 2)['code'], 0)

    def test_retry_does_not_restart_after_drying_stopped(self):
        self.link._call = Mock(return_value=None)
        self.link._dry_rotation_request('dry_rotate_start', self.params, 1)
        self.link._dryer_state.return_value = 0
        self.assertNotEqual(self.link._dry_rotation_request('dry_rotate_start', self.params, 1)['code'], 0)
        self.assertEqual(self.link._call.call_count, 1)

    def test_scheduler_rotates_only_when_enabled_and_settles_owned_move(self):
        now = [1.0]
        self.link._now = lambda: now[0]
        self.link._call = Mock(side_effect=self.answer)
        self.link._dry_rotation_tick()
        self.link._call.assert_not_called()
        self.link._dry_rotation_enabled = True
        self.link._dry_rotation_tick()
        self.assertEqual(self.link._call.call_args.args[0], 'ace2k_dry_rotate_start')
        self.assertEqual(len(self.link._dry_rotations), 1)
        self.link._dry_rotation_enabled = False
        now[0] += 0.1
        self.link._dry_rotation_tick()
        self.assertEqual(self.link._call.call_args.args[0], 'ace2k_dry_rotate_stop')
        self.assertFalse(self.link._dry_rotations)

    def test_scheduler_continues_to_next_empty_lane_when_first_has_filament(self):
        self.link._dry_rotation_enabled = True
        self.link._evidence_sensors = (1., 1)
        self.link._call = Mock(side_effect=self.answer)
        self.link._dry_rotation_tick()
        self.assertEqual(self.link._call.call_args.kwargs['lane'], 1)

    def test_scheduler_never_starts_when_stopped(self):
        self.link._dry_rotation_enabled = True
        self.link._dry_rotation_stop_requested = True
        self.link._call = Mock()
        self.link._dry_rotation_tick()
        self.link._call.assert_not_called()

    def test_continuous_rotation_renews_without_stopping_and_stops_when_disabled(self):
        now = [1.0]
        self.link._now = lambda: now[0]
        self.link.dictionary.constant.side_effect = lambda name, *args: int(name in (
            'ACE2K_FEED_DRY_ROTATE', 'ACE2K_FEED_DRY_ROTATE_RENEW'))
        self.link._evidence_sensors = (1., 0xE)  # only slot 1 is empty
        def answer(command, response, **kw):
            return self.answer(command, response, **kw) | {'renewed': 1}
        self.link._call = Mock(side_effect=answer)
        self.link._dry_rotation_enabled = True
        self.link._dry_rotation_tick()
        start = self.link._call.call_args
        self.assertEqual(start.args[0], 'ace2k_dry_rotate_start')
        self.assertEqual(start.kwargs['length_um'], 100000)
        now[0] += 2.1
        self.link._dry_rotation_tick()
        self.assertEqual(self.link._call.call_args.args[0], 'ace2k_dry_rotate_renew')
        self.assertIn(0, self.link._dry_rotations)
        self.link._dry_rotation_enabled = False
        self.link._dry_rotation_tick()
        self.assertEqual(self.link._call.call_args.args[0], 'ace2k_dry_rotate_stop')
        self.assertFalse(self.link._dry_rotations)

    def test_continuous_rotation_starts_all_empty_lanes(self):
        self.link.dictionary.constant.side_effect = lambda name, *args: int(name in (
            'ACE2K_FEED_DRY_ROTATE', 'ACE2K_FEED_DRY_ROTATE_RENEW'))
        self.link._call = Mock(side_effect=self.answer)
        self.link._dry_rotation_enabled = True
        self.link._dry_rotation_tick()
        self.assertEqual(set(self.link._dry_rotations), {0, 1, 2, 3})


if __name__ == '__main__':
    unittest.main()
