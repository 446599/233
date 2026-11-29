"""Exercise the 1.94 provider's actual timer, command refusals and park references."""

from contextlib import contextmanager
from dataclasses import replace
import logging
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import test_provider_194 as provider


class CommsPauseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for name in (
            '_schedule_comms_pause',
            '_comms_pause_target',
            '_comms_loss_feeds',
            '_pause_for_comms_loss',
            '_is_actively_printing',
        ):
            setattr(cls, name, provider.load_method('ace.py', name, logging=logging))

    def setUp(self):
        self.print_stats = SimpleNamespace(state='printing')
        self.bg = SimpleNamespace(_busy=set(), _lanes_of_ops=lambda: self.lanes)
        self.lanes = {}
        self.bg.heads_using_unit = provider.load_method('ace_bg_swap.py', 'heads_using_unit').__get__(self.bg)
        objects = {'print_stats': self.print_stats, 'ace_bg_swap': self.bg}
        self.printer = SimpleNamespace(lookup_object=objects.get)
        self._head_source = {3: {'ace_index': 0, 'slot': 3}}
        self._bg_staged, self._loading_heads = {}, set()
        self._head_sensor_present = lambda head: False
        self._job_active_head = lambda: 2
        self._serial_failed_per_ace = {0: True, 1: False}
        self._connected_per_ace = {0: False, 1: True}
        self._reconnecting_per_ace = {}
        self._serial_failed_pause_sent = self._swap_in_progress = False
        self._disp = lambda i: i + 1
        self._t = lambda key, **kwargs: str(kwargs)
        self.log_warn = Mock()
        self.reactor = Mock(NOW=0, NEVER=1000)
        self.gcode = Mock()

    def fire(self, when_waiting=lambda: None):
        @contextmanager
        def mutex():
            when_waiting()
            yield

        self.gcode.get_mutex = mutex
        self._schedule_comms_pause(0)
        callback = self.reactor.register_timer.call_args.args[0]
        self.assertEqual(callback(0), self.reactor.NEVER)
        return [c.args[0] for c in self.gcode.run_script_from_command.call_args_list]

    def test_lost_source_changes_while_queued(self):
        cmds = self.fire(lambda: self._head_source[3].update(ace_index=1))
        self.assertEqual(cmds, [])
        self.assertFalse(self._serial_failed_pause_sent)

    def test_finished_cancelled_or_paused_during_wait(self):
        for state in ('complete', 'cancelled', 'paused'):
            with self.subTest(state=state):
                self.assertEqual(self.fire(lambda: setattr(self.print_stats, 'state', state)), [])
                self.assertFalse(self._serial_failed_pause_sent)
                self.print_stats.state = 'printing'

    def test_dependency_may_move_to_another_offline_unit(self):
        def reroute():
            self._head_source[3]['ace_index'] = 1
            self._serial_failed_per_ace[1] = True
            self._connected_per_ace[1] = False

        cmds = self.fire(reroute)
        self.assertEqual(cmds[-1], 'PAUSE')
        self.assertIn("'ace': 2", cmds[0])
        self.assertIn("'head': 4", cmds[0])

    def test_true_loss_and_restored_unit(self):
        self.assertEqual(self._comms_pause_target(0), (0, 3))
        self._serial_failed_per_ace[0] = False
        self._connected_per_ace[0] = True
        self.assertEqual(self.fire(), [])

    def test_failed_load_in_unused_branch_does_not_pause_another_head(self):
        self._head_source[3]['load_failed'] = True
        self.assertEqual(self.fire(), [])
        self._head_sensor_present = lambda h: h == 3
        self.assertEqual(self.fire()[-1], 'PAUSE')

    def test_failed_pause_can_be_requested_again(self):
        self.gcode.run_script_from_command.side_effect = [None, RuntimeError('printer unavailable')]
        with self.assertLogs(level='WARNING'):
            self.assertEqual(self.fire()[-1], 'PAUSE')
        self.assertFalse(self._serial_failed_pause_sent)

    def test_staged_and_background_dependencies_only(self):
        self._head_source.clear()
        self._bg_staged[1] = (0, 1)
        self.assertIsNone(self._comms_pause_target(0))  # unused head, midway to Y
        self._loading_heads.add(1)
        self.assertEqual(self._comms_pause_target(0), (0, 1))
        self._loading_heads.clear()
        self._head_sensor_present = lambda h: h == 1
        self.assertEqual(self._comms_pause_target(0), (0, 1))
        self._bg_staged.clear()
        self.lanes[2] = {(1, 3), (0, 1)}
        self.assertIsNone(self._comms_pause_target(0))  # historical operation
        self.bg._busy.add(2)
        self.assertEqual(self._comms_pause_target(0), (0, 2))
        self.assertEqual(self.fire()[-1], 'PAUSE')


class RestartStopTest(unittest.TestCase):
    def test_changed_connection_drops_reply_or_retry(self):
        stop = provider.load_method('ace.py', '_stop_feeding', STOP_FEED_RETRIES=3,
                                    STOP_FEED_RETRY_DELAY=0.2, logging=logging)
        for checks in ((True, False), (True, True, False)):
            with self.subTest(checks=checks):
                device = SimpleNamespace(_tipform_send=Mock(return_value={'code': 0}),
                                         _tipform_rejected=Mock(return_value=len(checks) == 3),
                                         reactor=Mock())
                device.reactor.monotonic.return_value = 1
                self.assertFalse(stop(device, 1, idx=0, still_current=Mock(side_effect=checks)))
                device._tipform_send.assert_called_once()


class ParkScopeTest(unittest.TestCase):
    def test_capture_uses_target_lane(self):
        batch, _ = provider.Provider194Test().make_bowden_route()
        batch.ace._head_source.clear()
        batch.ace._head_sensor_present.return_value = False
        batch._fresh_park_sample = Mock(return_value=(2000, 0))
        for busy, expected in [([], True), ([1], True), ([3], False), ([1, 3], False)]:
            with self.subTest(busy=busy):
                batch.ace._bg_lanes_on = lambda _: busy
                got = batch.capture_load_park(3, 0, 3, False)
                self.assertEqual(got is not None, expected)

    def test_forget_does_not_destroy_another_reference(self):
        batch, selection = provider.Provider194Test().make_bowden_route()
        batch._park_store = Mock()
        ref = (selection, 2000, 7)
        for uid, slot, retain in [
            ('uid:other', 3, True),
            (selection.uid, 0, True),
            (selection.uid, 3, False),
        ]:
            with self.subTest(uid=uid, slot=slot):
                batch._park_reference = ref
                batch._park_selection = Mock(return_value=replace(selection, uid=uid, slot=slot))
                batch.park_forget(Mock())
                self.assertEqual(batch._park_reference, ref if retain else None)
                batch._park_store().forget.assert_called_with(uid, slot)


class RefusalTest(unittest.TestCase):
    def test_valid_administrative_commands_refuse_only_the_request(self):
        class Refusal(Exception):
            def __init__(self, message, **data):
                super().__init__(message)
                self.data = data

        cmd = SimpleNamespace(
            get_int=lambda key, *args, **kw: 4 if key == 'TOOL' else 0,
            get=lambda key, default: 'ace2k',
            error=Refusal,
        )
        ace = SimpleNamespace(
            _ace_devices=['test'],
            _hub_port_order=False,
            _unit_is_real=lambda _: True,
            _connected_per_ace={0: True},
            _is_actively_printing=lambda: True,
            _is_print_active_or_paused=lambda: True,
            _is_unit_sentinel=lambda _: False,
            _disp=lambda i: i + 1,
            _t=lambda key: key,
            _cap=lambda *args: 'engine',
            printer=SimpleNamespace(lookup_object=lambda *args: SimpleNamespace(state='printing')),
        )
        ace._ace_error = provider.load_method('ace.py', '_ace_error').__get__(ace)
        for cmd_name in (
            'ACE_FW_RELEASE',
            'ACE_FW_SET_DRIVER',
            'ACE_SET_DRIVER',
            'ACE_LOCATE',
            'ACE_UNIT_ASSIGN',
            'ACE_UNIT_FORGET',
            'ACE_SET_TOOL',
        ):
            with self.subTest(command=cmd_name), self.assertRaises(Refusal) as error:
                provider.load_method(
                    'ace.py', 'cmd_' + cmd_name, FW_FLASH_ENGINES={'engine'}, VIRTUAL_TOOL_MAX=19
                )(ace, cmd)
            self.assertEqual((error.exception.data['level'], error.exception.data['action']), (2, 'none'))
