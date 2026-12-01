"""Exercise the actual writer, host journal, and batch clearance together."""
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
        device._staged_route_identity_valid = lambda head, ace, slot: True
        device._clear_staged_checked = Mock(
            side_effect=lambda head, ace, slot, uid: device._bg_staged.pop(head))
        self.writes = []
        self.before_release = None
        self.lane_seq = 16

        def request(idx, payload, callback):
            self.assertEqual(idx, ACE)
            self.writes.append(payload['method'])
            if payload['method'] == 'native_exit_release' and self.before_release:
                self.before_release()
            reply = self.link._execute(payload)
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

    def report(self, time, *, present, fg=6):
        self.r.t = time
        self.link._dispatch('ace2k_sensors_state',
                            {'switches': 7 | int(present) << SLOT, 'age_ms': 0})
        self.link._dispatch('ace2k_feed_state', {'mode': bytes(4), 'seq': bytes([16, 16, 16, self.lane_seq])})
        self.link._dispatch('ace2k_lane_counters',
                            {'encoder_um': struct.pack('<4i', 55, 66, 77, 88),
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

    def test_runout_alone_cannot_clear(self):
        self.event(12.2, 4)
        self.report(13, present=False)
        self.poll()
        self.assert_held()
        self.assertEqual(self.task.state, 'recovery')

    def test_stuck_without_matching_runout_keeps_the_recovery_hold(self):
        self.event(12.2, 7)
        self.event(12.3, 4, seq=18)
        self.report(18, present=False)
        self.poll()
        self.assert_held()
        self.assertEqual(self.task.state, 'recovery')

    def test_connection_change_during_verification_keeps_the_durable_claim(self):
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
