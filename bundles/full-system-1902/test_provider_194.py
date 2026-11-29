"""Exercise behavior at the upstream and 233 integration boundaries."""
import ast
from dataclasses import replace
from importlib import import_module
import logging
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from compose_1923 import SOURCE


def engine_method(filename, name):
    source = SOURCE / 'klipper/extras' / filename
    tree = ast.parse(source.read_text())
    return next(node for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef) and node.name == name)


def load_method(filename, name, **namespace):
    method = engine_method(filename, name)
    exec(compile(ast.Module(body=[method], type_ignores=[]), filename, 'exec'), namespace)
    return namespace[name]


class Provider194Test(unittest.TestCase):
    def test_only_near_target_cold_pull_timeouts_are_tolerated(self):
        package = ModuleType('_provider_194')
        package.__path__ = [str(SOURCE / 'klipper/extras')]
        with patch.dict(sys.modules, {package.__name__: package}):
            protocol = import_module('.ace_protocol_ace2k', package=package.__name__)

        unwind = load_method('ace_bg_swap.py', '_ace_unwind')
        for cold_pull, length, kind, travel_um, expected in (
                (True, 35, 10, -30858, 'within_tolerance'),
                (True, 35, 10, -30500, 'within_tolerance'),
                (True, 35, 10, -30499, 'timeout'),
                (True, 35, 10, 0, 'timeout'),
                (False, 35, 10, -31000, 'timeout'),
                (True, 30, 10, -26000, 'timeout'),
                (True, 35, 7, -31000, 'stuck'),
                (True, 35, 9, -31000, 'motor_stalled')):
            with self.subTest(cold_pull=cold_pull, length=length, kind=kind, travel_um=travel_um):
                link = protocol.Ace2kLink.__new__(protocol.Ace2kLink)
                link._lp = 'unit: '
                link._jobs, link._follow, link._tag_reads, link._lane_motion = {}, {}, {}, {}
                link._follow_want, link._follow_lost, link._moved_mm = set(), {}, [0.] * 4
                link._motion_seq = 0
                link._sensors = None
                link._native_exit = SimpleNamespace(blocked=lambda _: False)
                link._yield_auto = Mock()
                link.dictionary = SimpleNamespace(has=lambda name: name == 'ace2k_feed_clear',
                                                  constant=lambda name, default: default)
                link._send = Mock()

                def start(job):
                    job['seq'] = 17
                    return 'ok'

                link._start_piece = start
                controller = SimpleNamespace(
                    _cap=lambda *_: False, _move_seq=lambda *_: 0,
                    _resp_rejected=lambda reply: reply['code'] != 0,
                    _ace_send=lambda _, __, req: link._motion(req['method'], req['params'], 0))
                ace = SimpleNamespace(_protocols={0: SimpleNamespace(NAME='ace2k')})
                self.assertTrue(unwind(controller, ace, 0, 3, length, 80,
                                       wait=False, cold_pull=cold_pull))
                with self.assertLogs(level='INFO') as trace:
                    link._on_event(dict(lane=3, seq=17, kind=kind, filament_um=travel_um))
                link._send.assert_called_once_with('ace2k_feed_clear', lane=3)
                motion = link._lane_motion[3]
                self.assertEqual(motion['stop'], expected)
                self.assertEqual(motion['mm'], round(abs(travel_um) / 1000., 1))
                self.assertEqual(link._moved_mm[3], -abs(travel_um) / 1000.)
                if expected == 'within_tolerance':
                    self.assertNotIn('timeout', '\n'.join(trace.output))

    def make_bowden_route(self, **settings):
        package = ModuleType('_provider_194')
        package.__path__ = [str(SOURCE / 'klipper/extras')]
        with patch.dict(sys.modules, {package.__name__: package}):
            runtime = import_module('.material_batch_runtime', package=package.__name__)
        ace = SimpleNamespace(
            auto_bowden_length=True, _ace_mode='multi', _swap_in_progress=False,
            _protocols={0: SimpleNamespace(NAME='ace2k')},
            _head_source={3: {'ace_index': 0, 'slot': 3}}, _bg_staged={},
            _unit_key=lambda _: 'uid:test',
            unload_retry=3,
            head_uses_ace=lambda _: True, _head_sensor_present=Mock(return_value=True),
            reactor=SimpleNamespace(monotonic=lambda: 1.0))
        vars(ace).update(settings)
        batch = runtime.MaterialBatchRuntime(ace, SimpleNamespace(mask=lambda _: 0))
        batch._identity = Mock(return_value=('port', object()))
        batch._park_link_intact = Mock(return_value=True)
        batch._print_idle = Mock(return_value=False)
        return batch, runtime.Selection(0, 3, 'uid:test', 'port', object(), 'encoder_unload',
                                        anchor=(1377367, 0), flow_start_encoder=2938630)

    def test_automatic_swap_uses_current_encoder_after_cold_pull_and_probe(self):
        for sign in (1, -1):
            with self.subTest(encoder_direction=sign):
                batch, selection = self.make_bowden_route()
                selection = replace(selection, anchor=(sign * 1377367, 0),
                                    flow_start_encoder=sign * 2938630)
                batch._fresh_park_sample = Mock(side_effect=[
                    (sign * 3038630, 10), (sign * 2998630, 20),
                    (sign * 2848630, 30), (sign * 1481367, 40)])
                batch.remember_loaded_park(3, selection)
                task = batch.background_park_return(batch.background_park_selection(3, 0, 3))
                self.assertEqual(batch.background_park_remaining(task), 1518)
                self.assertEqual(batch.background_park_remaining(task), 1368)
                batch.ace._head_sensor_present.return_value = False
                batch.verify_background_park(task)
                self.assertIn((selection.uid, 3), batch._stopped_park)

    def test_automatic_swap_requires_verified_parking_before_next_load(self):
        batch, selection = self.make_bowden_route()
        batch._fresh_park_sample = Mock(return_value=(2938630, 10))
        batch.remember_loaded_park(3, selection)
        task = batch.background_park_return(batch.background_park_selection(3, 0, 3))
        with self.assertRaisesRegex(RuntimeError, 'sensor state changed'):
            batch.verify_background_park(task)
        batch.ace._head_sensor_present.return_value = False
        batch._fresh_park_sample.return_value = (2038630, 20)
        with self.assertRaisesRegex(RuntimeError, 'no verified endpoint'):
            batch.verify_background_park(task)

    def test_automatic_swap_refuses_unmeasured_or_changed_route(self):
        batch, selection = self.make_bowden_route(_swap_in_progress=True)
        with self.assertRaisesRegex(RuntimeError, 'No measured Bowden length'):
            batch.background_park_selection(3, 0, 3)
        with self.assertRaisesRegex(RuntimeError, 'No measured Bowden length'):
            batch.head_park_plan(3, 0, 3, 0)
        batch.remember_loaded_park(3, selection)
        self.assertEqual(batch.head_park_plan(3, 0, 3, 0), (selection, 150))
        batch._park_link_intact.return_value = False
        with self.assertRaisesRegex(RuntimeError, 'No measured Bowden length'):
            batch.background_park_selection(3, 0, 3)
        batch.ace.auto_bowden_length = False
        self.assertIsNone(batch.background_park_selection(3, 0, 3))
        self.assertEqual(batch.head_park_plan(3, 0, 3, 900), (None, 900))

    def test_confirmed_load_keeps_stock_preload_but_clears_completion_flag(self):
        method = engine_method('ace.py', '_cmd_ACE_LOAD_HEAD_body')
        reset = next(node for node in ast.walk(method) if isinstance(node, ast.Try)
                     and any(isinstance(child, ast.Assign) and
                             any(isinstance(var, ast.Name) and var.id == 'prev_state'
                                 for var in child.targets)
                             for child in ast.walk(node)))
        code = compile(ast.Module(body=[reset], type_ignores=[]), 'ace.py', 'exec')
        for old, reference, expected in (
                ('preload_finish', object(), 'preload_finish'),
                ('preload_finish', None, 'inited'),
                ('load_finish', object(), 'inited')):
            with self.subTest(state=old, measured=reference is not None):
                feed = SimpleNamespace(channel_state=[old], config={'load_finish': [True]})
                ace = SimpleNamespace(printer=SimpleNamespace(lookup_object=lambda *args: feed))
                exec(code, dict(self=ace, channel=0, ff_module='filament_feed left',
                                park_reference=reference, logging=logging))
                self.assertEqual(feed.channel_state, [expected])
                self.assertEqual(feed.config['load_finish'], [False])

    def run_unload_prepare(self, slot, *, swap=False, failed_move=None):
        method = engine_method('filament_feed_ace.py', '_do_feed')
        stage = next(node for node in ast.walk(method) if isinstance(node, ast.If)
                     and ast.unparse(node.test) == 'stage == FEED_UNLOAD_STAGE_PREPARE')
        code = compile(ast.Module(body=stage.body, type_ignores=[]),
                       'filament_feed_ace.py', 'exec')
        commands = []
        def run(command):
            command = command.strip()
            commands.append(command)
            if command == failed_move:
                raise RuntimeError('toolhead movement failed')
        thermal_return = None if slot is None else SimpleNamespace(selection=SimpleNamespace(slot=slot))
        ace = SimpleNamespace(_material_batch=SimpleNamespace(thermal_return=thermal_return),
                              _swap_in_progress=swap)
        feed = SimpleNamespace(ace=ace, filament_ch=[2], gcode=SimpleNamespace(run_script_from_command=run),
                               channel_state=['inited'], channel_error=['ok'],
                               channel_error_state=[None], toolhead=Mock(),
                               _set_channel_state=Mock(), _check_homing_xy=lambda: False)
        constants = dict(ch=0, filament_unload_temp=245, logging=logging,
                         FEED_OK='ok', FEED_SWAP_PRECOOL_TEMP=0)
        for name in ('PREPARE', 'HOMING', 'PICKING', 'HEATING', 'HEAT_FINISH', 'FAIL'):
            constants['FEED_STA_UNLOAD_' + name] = name
        for name in ('MOVE_HOME', 'MOVE_SWITCH', 'MOVE', 'HEAT'):
            constants['FEED_ERR_' + name] = name
        if failed_move is not None:
            with self.assertRaisesRegex(RuntimeError, 'movement failed'):
                exec(code, dict(constants, self=feed))
        else:
            exec(code, dict(constants, self=feed))
        return commands

    def test_unload_preheat_targets_only_the_confirmed_head_and_keeps_the_wait(self):
        original = ['G28 X Y', 'T2 A0', 'MOVE_TO_DISCARD_FILAMENT_POSITION', 'M109 S245']
        self.assertEqual(self.run_unload_prepare(2), [original[0], 'M104 S245 T2 A0', *original[1:]])
        for slot, swap in ((None, False), (1, False), (2, True)):
            with self.subTest(slot=slot, swap=swap):
                self.assertEqual(self.run_unload_prepare(slot, swap=swap), original)

    def test_unload_preheat_turns_off_the_target_if_tool_pick_fails(self):
        self.assertEqual(self.run_unload_prepare(2, failed_move='T2 A0'),
                         ['G28 X Y', 'M104 S245 T2 A0', 'T2 A0', 'M104 S0 T2 A0'])

    def test_tipform_pacing_requires_a_new_measured_terminal_on_the_same_lane(self):
        wait = load_method('ace.py', '_wait_tipform_unwind',
                           RETRACT_END_POLL=0.2, logging=logging)
        selection = SimpleNamespace(ace=2, slot=1)
        terminal = dict(seq=12, slot=1, kind='retract', target=35,
                        running=False, stop='distance', mm=34.8)
        for change, connected, expected_end in (
                ({}, True, 0.4),
                ({'seq': 11}, True, 1.0),
                ({'slot': 0}, True, 1.0),
                ({'target': 5}, True, 1.0),
                ({'kind': 'feed'}, True, 1.0),
                ({'running': True}, True, 1.0),
                ({'stop': 'stuck'}, True, 1.0),
                ({'stop': 'lost_event'}, True, 1.0),
                ({'unmeasured': True}, True, 1.0),
                ({'mm': 20}, True, 1.0),
                ({}, False, 1.0)):
            with self.subTest(change=change, connected=connected):
                clock = [0.]

                def pause(until):
                    clock[0] = until
                    return until

                def report(ace, slot):
                    self.assertEqual((ace, slot), (2, 1))
                    return dict(terminal, **change) if clock[0] >= 0.4 else None

                controller = SimpleNamespace(
                    reactor=SimpleNamespace(monotonic=lambda: clock[0], pause=pause),
                    _material_batch=SimpleNamespace(_park_link_intact=lambda _: connected),
                    _move_report=report)
                wait(controller, selection, seq=11, length=35, delay=1.)
                self.assertAlmostEqual(clock[0], expected_end)

    def test_unmeasured_retract_reports_failure_for_its_own_operation(self):
        verify = load_method('filament_feed_ace.py', '_unit_retract_short', logging=logging)
        report = {'running': False, 'kind': 'retract', 'slot': 2, 'seq': 7,
                  'short': 0, 'unmeasured': True, 'stop': 'lost_event'}
        feed = SimpleNamespace(_unit_motion=lambda slot: report)

        self.assertTrue(verify(feed, 0, 2, 6))
        self.assertFalse(verify(feed, 0, 2, 7))
        self.assertFalse(verify(feed, 0, 0, 6))
        report.update(unmeasured=False, stop='distance')
        self.assertFalse(verify(feed, 0, 2, 6))

    def test_raw_and_native_readings_share_signed_encoder_decode(self):
        dispatch = load_method('ace_protocol_ace2k.py', '_dispatch', struct=struct)
        link = SimpleNamespace(_now=lambda: 10.0)
        report = {'encoder_um': struct.pack('<4i', -10, 20, -30, 40),
                  'fg': struct.pack('<4I', 10, 20, 30, 40)}
        dispatch(link, 'ace2k_lane_counters', report)
        self.assertEqual(link._enc, (10.0, [-10, 20, -30, 40]))
        self.assertIs(link._evidence_enc, link._enc)
        self.assertEqual(link._fg, (10.0, [10, 20, 30, 40]))

        for size in (15, 17):
            with self.subTest(size=size):
                dispatch(link, 'ace2k_lane_counters',
                         {**report, 'encoder_um': (report['encoder_um'] + b'\0')[:size]})
                self.assertIsNone(link._evidence_enc)
                self.assertEqual(link._enc, (10.0, [-10, 20, -30, 40]))

    def test_status_reports_unplugged_device_even_with_saved_socket(self):
        present = load_method('ace.py', '_unit_device_present', os=os)
        status = engine_method('ace.py', 'get_status')
        field = next(value for node in ast.walk(status) if isinstance(node, ast.Dict)
                     for key, value in zip(node.keys, node.values)
                     if isinstance(key, ast.Constant) and key.value == 'unit_present')
        expression = compile(ast.Expression(field), 'ace.py', 'eval')
        with TemporaryDirectory() as folder:
            socket = Path(folder) / 'hub-j3'
            socket.touch()
            ace = SimpleNamespace(_ace_devices=[str(socket)], _connected_per_ace={0: False},
                                  _unit_is_real=lambda _: True)
            ace._unit_device_present = lambda idx: present(ace, idx)
            self.assertTrue(eval(expression, {'self': ace, 'i': 0}))
            socket.unlink()
            self.assertFalse(eval(expression, {'self': ace, 'i': 0}))
