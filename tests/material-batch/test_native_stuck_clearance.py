"""Exercise the actual writer, host session, and batch clearance together."""
import importlib
import struct
import types
import unittest
from pathlib import Path
from unittest.mock import Mock

from test_recovery_admission import batch_runtime, fixture

native = importlib.import_module('batchprod.host_native_exit')
protocol = importlib.import_module('batchprod.ace_protocol_ace2k')

UNIT = 'uid:00000001-00000002-00000003'
ACE = 1
SLOT = 3


class NativeStuckClearanceTests(unittest.TestCase):
    def setUp(self):
        fixture.MaterialRuntimeTests.setUp(self)
        raw = types.SimpleNamespace(is_open=True, write=Mock(side_effect=len))
        self.link = protocol.Ace2kLink(raw, clock=self.r.monotonic)
        self.link._ready = True
        self.link.uid = struct.pack('<3I', 1, 2, 3)
        self.link._in_use = 12
        self.link.dictionary = types.SimpleNamespace(
            has=lambda name: True, encode=Mock(return_value=b'payload'),
            constant=lambda name, default: default)
        self.link._xfer = Mock(return_value=True)
        self.link._wait = Mock(return_value=({'lane': SLOT, 'accepted': 1}, None))
        for name in ('_pump', '_tick', '_tag_tick', '_dryer_tick'):
            setattr(self.link, name, Mock())

        device = self.a
        device.printer.lookup_object = lambda *args: types.SimpleNamespace(
            state='standby', get_status=lambda when: {'state': 'standby'})
        device._unit_key = lambda idx: UNIT
        device._serials[ACE] = self.link
        device._bg_staged = {2: (ACE, 2), SLOT: (ACE, SLOT)}
        device._bg_staged_uid = {2: UNIT, SLOT: UNIT}
        device._gate_status_per_ace = {ACE: [1, 1, 1, 1]}
        device._staged_route_identity_valid = lambda head, ace, slot: True
        device._clear_staged_checked = Mock(
            side_effect=lambda head, ace, slot, uid: device._bg_staged.pop(head))
        self.writes = []
        self.drop_reply_once = None
        self.before_start = None
        self.before_release = None
        self.lane_seq = 16

        def request(idx, payload, callback):
            self.assertEqual(idx, ACE)
            self.writes.append(payload['method'])
            if payload['method'] == 'native_exit_start' and self.before_start:
                self.before_start()
            if payload['method'] == 'native_exit_release' and self.before_release:
                self.before_release()
            reply = self.link._execute(payload)
            if payload['method'] == self.drop_reply_once:
                self.drop_reply_once = None
                return
            if callback is not None:
                callback(self=device, response=reply)

        device.send_request_to = request
        self.host = native.HostNativeExit(device, Path(self.tmp.name) / 'native.json')
        self.addCleanup(self.host.close)
        self.runtime.native = self.host
        self.report(10, present=True)
        proof = native.ReleasedHeadProof(ACE, SLOT, UNIT, 'usb1', self.link, 88, 6, 10)
        self.token = self.host.begin_released(proof, 60000)
        selection = batch_runtime.Selection(ACE, SLOT, UNIT, 'usb1', self.link, 'head_eject')
        self.task = batch_runtime.Task('task', 'batch', 'eject', selection,
                                       state='native', token=self.token)
        self.runtime.tasks[self.task.id] = self.task
        self.report(11, present=True)
        self.poll()
        self.report(12, present=True)
        self.poll()
        self.assertEqual(self.host.jobs[self.token].state, 'running')
        self.assertEqual(self.host.jobs[self.token].identity['seq'], 17)
        self.lane_seq = 17

    def report(self, time, *, present, fg=6, encoder=88, mode=0):
        self.r.t = time
        self.a._gate_status_per_ace[ACE][SLOT] = int(present)
        modes = bytes([0, 0, 0, mode])
        switches = 7 | int(present) << SLOT
        self.a._info_per_ace = {ACE: protocol.make_status(switches, {'mode': modes})}
        self.link._dispatch('ace2k_sensors_state',
                            {'switches': switches, 'age_ms': 0})
        self.link._dispatch('ace2k_feed_state', {'mode': modes, 'seq': bytes([16, 16, 16, self.lane_seq])})
        self.link._dispatch('ace2k_lane_counters',
                            {'encoder_um': struct.pack('<4i', 55, 66, 77, encoder),
                             'fg': struct.pack('<4I', 3, 4, 5, fg)})

    def event(self, time, kind, *, lane=SLOT, seq=17):
        self.r.t = time
        self.link._dispatch('ace2k_feed_event', {'lane': lane, 'seq': seq, 'kind': kind,
                                                'mode': 3, 'motor_um': 100, 'filament_um': -90})

    def poll(self):
        self.host.tick(self.r.t)
        self.runtime.tick(self.r.t)

    def assert_held(self):
        self.assertEqual(self.host.mask(ACE), 1 << SLOT)
        self.assertTrue(self.link._native_exit.blocked(SLOT))
        self.a._clear_staged_checked.assert_not_called()

    def test_correlated_stuck_then_runout_clears_only_after_two_stopped_empty_samples(self):
        self.event(12.2, 7)
        self.poll()
        self.assertEqual(self.host.jobs[self.token].state, 'verifying')
        self.event(12.3, 4, seq=16)
        self.event(12.4, 4, lane=2)
        self.report(13, present=False)
        self.poll()
        self.assert_held()
        self.event(13.1, 4)
        self.report(14, present=False)
        self.poll()
        self.assert_held()
        self.report(15, present=False, fg=7)
        self.poll()
        self.assert_held()
        self.report(16, present=False, fg=7)
        self.poll()

        self.assertEqual(self.host.mask(ACE), 0)
        self.assertFalse(self.link._native_exit.blocked(SLOT))
        self.a._clear_staged_checked.assert_called_once_with(SLOT, ACE, SLOT, UNIT)
        self.assertEqual(self.a._bg_staged, {2: (ACE, 2)})
        self.assertEqual(self.task.state, 'failed')
        self.assertIn('恢复锁已解除', self.task.detail)
        self.assertEqual(self.writes.count('native_exit_start'), 1)
        self.assertNotIn('native_exit_stop', self.writes)

    def test_reinsert_before_release_retains_both_holds(self):
        self.event(12.2, 7)
        self.event(12.3, 4)
        self.report(13, present=False)
        self.poll()
        self.report(14, present=False)
        self.before_release = lambda: self.link._dispatch(
            'ace2k_sensors_event', {'lane': SLOT, 'kind': 0, 'level': 1})
        self.poll()
        self.assert_held()
        self.assertEqual(self.task.state, 'recovery')

    def test_late_stop_preserves_stuck_runout_and_reports_failed_instead_of_cancelled(self):
        self.event(12.2, 7)
        self.event(12.3, 4)
        self.report(13, present=False)
        self.poll()
        self.assert_held()
        self.link._send = Mock(wraps=self.link._send)
        self.assertTrue(self.runtime.stop(self.task.id)['accepted'])
        self.assertFalse(any(c.args[0] == 'ace2k_feed_stop' for c in self.link._send.call_args_list))
        self.assert_held()
        self.report(14, present=False)
        self.poll()
        self.assertEqual(self.task.state, 'failed')
        self.assertEqual(self.host.mask(ACE), 0)
        self.assertEqual(self.writes.count('native_exit_start'), 1)

    def test_stuck_runout_with_filament_returns_recovery_and_clears_after_removal(self):
        self.event(12.2, 7)
        self.event(12.3, 4)
        self.report(13, present=True)
        self.poll()
        self.report(18, present=True)
        self.poll()
        self.assertEqual(self.task.state, 'recovery')
        self.assert_held()
        status_count = self.writes.count('native_exit_status')
        self.report(20, present=True)
        self.poll()
        self.assertEqual(self.writes.count('native_exit_status'), status_count)
        self.report(21, present=False)
        self.poll()
        self.assert_held()
        self.report(22, present=False)
        self.poll()
        self.assertEqual(self.task.state, 'failed')
        self.assertEqual(self.host.mask(ACE), 0)
        self.assertNotIn('native_exit_stop', self.writes)

    def test_stop_without_idle_evidence_reaches_motor_and_keeps_the_first_terminal(self):
        self.event(12.2, 7)
        self.link._send = Mock(wraps=self.link._send)
        self.assertTrue(self.runtime.stop(self.task.id)['accepted'])
        self.link._send.assert_any_call('ace2k_feed_stop', lane=SLOT)
        self.event(12.3, 4)
        self.event(12.4, 1)
        self.report(13, present=False)
        self.poll()
        self.assert_held()
        self.report(14, present=False)
        self.poll()
        self.assertEqual(self.task.state, 'failed')
        self.assertEqual(self.host.mask(ACE), 0)

    def test_verified_empty_lane_waits_for_current_route_to_be_available_again(self):
        stats = self.a.printer.lookup_object('print_stats')
        self.a.printer.lookup_object = lambda *args: stats
        self.event(12.2, 13)
        self.report(13, present=False)
        self.poll()
        stats.state = 'printing'
        self.report(14, present=False)
        self.poll()
        self.assert_held()
        status_count = self.writes.count('native_exit_status')
        self.report(15, present=False)
        self.poll()
        self.assertEqual(self.writes.count('native_exit_status'), status_count)
        stats.state = 'standby'
        for now in (20, 21):
            self.report(now, present=False)
            self.poll()
        self.assertEqual(self.task.state, 'failed')
        self.assertEqual(self.host.mask(ACE), 0)
        self.assertEqual(self.a._bg_staged, {2: (ACE, 2)})
        self.assertEqual(self.writes.count('native_exit_start'), 1)

    def test_runout_alone_cannot_clear(self):
        self.event(12.2, 4)
        self.report(13, present=False)
        self.poll()
        self.assert_held()
        self.assertEqual(self.task.state, 'recovery')

    def test_unload_incomplete_recovers_after_removal_in_the_same_session(self):
        self.event(12.2, 13)
        self.poll()
        self.assert_held()
        self.assertEqual(self.task.state, 'recovery')
        self.report(18, present=True)
        self.poll()
        self.assert_held()
        self.report(19, present=False, mode=7)
        self.poll()
        self.assert_held()

        # A separate RUNOUT notification may be absent. Two fresh ready and
        # empty reports with the original sequence can still confirm clearance.
        self.link._native_exit.recovery_mask = (1 << SLOT) | (1 << 2)
        self.a._lane_report_sent = {ACE: 'old mask'}
        self.report(20, present=False)
        self.poll()
        self.assert_held()
        self.report(21, present=False)
        self.poll()

        self.assertEqual(self.host.mask(ACE), 0)
        self.assertFalse(self.link._native_exit.blocked(SLOT))
        self.assertTrue(self.link._native_exit.blocked(2))
        self.assertNotIn(ACE, self.a._lane_report_sent)
        self.assertEqual(self.task.state, 'failed')
        self.assertEqual(self.a._bg_staged, {2: (ACE, 2)})
        self.assertEqual(self.writes.count('native_exit_start'), 1)

    def test_lost_release_ack_is_read_back_without_resending_start(self):
        self.event(12.2, 6)
        self.report(13, present=False)
        self.poll()
        self.report(14, present=False)
        self.drop_reply_once = 'native_exit_release'
        self.poll()
        self.assertEqual(self.host.jobs[self.token].state, 'releasing')
        self.assertFalse(self.link._native_exit.blocked(SLOT))
        self.report(20, present=False)
        self.poll()
        self.assertEqual(self.task.state, 'complete')
        self.assertEqual(self.host.mask(ACE), 0)
        self.assertEqual(self.writes.count('native_exit_start'), 1)
        self.assertEqual(self.writes.count('native_exit_release'), 2)

    def retry_after_stop(self):
        self.assertTrue(self.host.cancel(self.token))
        self.event(12.2, 1)
        for now in (13, 14):
            self.report(now, present=True)
            self.poll()
        self.assertEqual(self.task.state, 'cancelled')
        proof = native.ReleasedHeadProof(ACE, SLOT, UNIT, 'usb1', self.link, 88, 6, 14)
        return self.host.begin_released(proof, 60000)

    def test_confirmed_start_refusal_releases_the_lane(self):
        retry = self.retry_after_stop()
        self.link._wait.return_value = ({'lane': SLOT, 'accepted': 0}, None)
        for now in (15, 16):
            self.report(now, present=True)
            self.poll()
        self.assertEqual(self.host.jobs[retry].state, 'failed')
        self.assertEqual(self.host.mask(ACE), 0)
        self.assertFalse(self.link._native_exit.blocked(SLOT))
        self.assertEqual(self.a._bg_staged[SLOT], (ACE, SLOT))

    def test_parking_change_between_prepare_and_start_does_not_lock_the_lane(self):
        retry = self.retry_after_stop()
        self.before_start = lambda: self.report(16.1, present=True, encoder=89)
        for now in (15, 16):
            self.report(now, present=True)
            self.poll()
        self.assertEqual(self.host.jobs[retry].state, 'failed')
        self.assertEqual(self.host.mask(ACE), 0)
        self.assertFalse(self.link._native_exit.blocked(SLOT))
        self.assertEqual(self.a._bg_staged[SLOT], (ACE, SLOT))

    def test_lost_abort_receipt_is_read_back_only_for_the_refused_task(self):
        token = self.retry_after_stop()
        self.link._wait.return_value = ({'lane': SLOT, 'accepted': 0}, None)
        self.drop_reply_once = 'native_exit_abort'
        for now in (15, 16):
            self.report(now, present=True)
            self.poll()
        self.assertFalse(self.link._native_exit.blocked(SLOT))
        self.assertEqual(self.host.mask(ACE), 1 << SLOT)
        identity = self.host.jobs[token].identity
        for key, value in (('token', 'unknown'), ('uid', 'another'), ('epoch', 'new'),
                           ('index', 2), ('seq', identity['seq'] + 1)):
            response = self.link._execute(dict(method='native_exit_abort', params=dict(identity, **{key: value})))
            self.assertNotEqual(response['code'], 0)
        self.assertNotEqual(self.link._execute(dict(method='native_exit_release', params=identity))['code'], 0)
        self.report(22, present=True)
        self.poll()
        self.assertEqual(self.host.jobs[token].state, 'failed')
        self.assertEqual(self.host.mask(ACE), 0)
        self.assertEqual(self.a._bg_staged[SLOT], (ACE, SLOT))
        self.assertEqual(self.writes.count('native_exit_abort'), 2)
        self.assertEqual(self.writes.count('native_exit_start'), 2)  # setup job + refused job
        self.link.uid = struct.pack('<3I', 4, 5, 6)
        request = dict(method='native_exit_abort', params=identity)
        self.assertNotEqual(self.link._execute(request)['code'], 0)
        self.link.uid = struct.pack('<3I', 1, 2, 3)
        self.link._native_exit.invalidate()
        self.assertNotEqual(self.link._execute(request)['code'], 0)

    def test_verified_stop_releases_motion_but_keeps_staged_filament(self):
        self.assertTrue(self.host.cancel(self.token))
        self.event(12.2, 1)
        self.report(13, present=True)
        self.poll()
        self.assert_held()
        self.report(14, present=True)
        self.poll()
        self.assertEqual(self.host.mask(ACE), 0)
        self.assertFalse(self.link._native_exit.blocked(SLOT))
        self.assertEqual(self.task.state, 'cancelled')
        self.assertEqual(self.a._bg_staged[SLOT], (ACE, SLOT))
        self.a._clear_staged_checked.assert_not_called()

    def test_restart_ignores_legacy_journal_even_if_unreadable_as_json(self):
        path = Path(self.tmp.name) / 'native.json'
        path.write_text('corrupt old journal', encoding='utf-8')
        with self.assertRaises(BlockingIOError):
            native.HostNativeExit(self.a, path)
        self.host.close()
        restarted = native.HostNativeExit(self.a, path)
        self.addCleanup(restarted.close)
        self.assertEqual(restarted.status(), [])
        self.assertEqual(restarted.mask(ACE), 0)
        self.assertEqual(self.a._bg_staged[SLOT], (ACE, SLOT))

    def test_stuck_without_matching_runout_keeps_the_recovery_hold(self):
        self.event(12.2, 7)
        self.event(12.3, 4, seq=18)
        self.report(18, present=False)
        self.poll()
        self.assert_held()
        self.assertEqual(self.task.state, 'recovery')

    def test_connection_change_during_verification_keeps_the_live_claim(self):
        self.event(12.2, 7)
        self.event(12.3, 4)
        self.report(13, present=False)
        self.poll()
        self.a._serials[ACE] = object()
        self.report(14, present=False)
        self.poll()
        self.assert_held()
        self.assertEqual(self.task.state, 'recovery')

    def test_native_unloaded_still_reports_success(self):
        self.event(12.2, 6)
        self.report(13, present=False)
        self.poll()
        self.report(14, present=False)
        self.poll()
        self.assertEqual(self.host.mask(ACE), 0)
        self.assertEqual(self.task.state, 'complete')
        self.a._clear_staged_checked.assert_called_once_with(SLOT, ACE, SLOT, UNIT)
