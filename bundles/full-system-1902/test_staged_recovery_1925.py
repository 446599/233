"""Offline tests against production method bodies; no printer or motor I/O."""

import ast
import importlib
import logging
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[2]
EXTRAS = ROOT / 'providers/multiACE-1.94/klipper/extras'
package = types.ModuleType('staged_test_provider')
package.__path__ = [str(EXTRAS)]
sys.modules[package.__name__] = package
runtime = importlib.import_module(package.__name__ + '.material_batch_runtime')


def methods(path, class_name, names):
    tree = ast.parse(path.read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    nodes = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(nodes) == len(names)
    module = ast.Module(
        body=[ast.ClassDef(name='Subject', bases=[], keywords=[], body=nodes, decorator_list=[])],
        type_ignores=[],
    )
    ast.fix_missing_locations(module)
    ns = {
        'logging': logging,
        '__name__': package.__name__ + '.ace',
        '__package__': package.__name__,
        'BG_STAGED_STOP_WINDOW': 180.0,
        'GATE_EMPTY': 0,
        'ACE_UNWIND_SPEED_FALLBACK': 80,
    }
    exec(compile(module, str(path), 'exec'), ns)
    return ns['Subject']


Subject = methods(
    EXTRAS / 'ace.py',
    'MultiAce',
    {
        '_bg_staged_sweep',
        '_bg_staged_serialized',
        '_save_bg_staged_checked',
        '_strict_staged_route',
        '_staged_route_identity_valid',
        '_staged_stop_identity_valid',
        '_bg_staged_stop_tick',
        '_stop_staged_feed',
        '_restore_bg_staged',
        '_clear_confirmed_bg_staged',
        '_clear_staged_checked',
        '_forget_cleared_stage',
        'cmd_ACE_CLEAR_HEADS',
    },
)


class Cmd:
    def __init__(self, **params):
        self.params = params

    def get_int(self, key, default=None):
        return self.params.get(key, default)

    def get(self, key, default=None):
        return self.params.get(key, default)

    def error(self, msg):
        return ValueError(msg)


class StagedTests(unittest.TestCase):
    def setUp(self):
        self.o = o = Subject()
        o._bg_staged = {0: (0, 0), 1: (1, 1)}
        o._bg_staged_identity = {}
        o._bg_staged_uid = {}
        o._offline_head_route = lambda head: None
        o._protocols = {0: types.SimpleNamespace(NAME='ace2k'), 1: types.SimpleNamespace(NAME='ace2k')}
        o._bg_left_empty = {0, 1}
        o._bg_staged_stop_pending = set()
        o._bg_staged_stop_inflight = set()
        o._bg_staged_stop_deadline = 10
        o._bg_staged_stop_timer = 1
        o._head_source = {0: None, 1: None, 2: None, 3: None}
        o._feed_op_running = lambda head: False
        o.VARS_ACE_HEAD_SOURCE = "source"
        o._loading_heads = set()
        o._connected_per_ace = {0: True, 1: True}
        o._swap_in_progress = False
        o._head_sensor_present = lambda head: False
        o.VARS_ACE_BG_STAGED = 'var'
        o.save_variables = types.SimpleNamespace(allVariables={})
        o.save_variable = lambda key, value, write: o.save_variables.allVariables.update({key: value})
        o._save_bg_staged = lambda: None
        o._save_head_source = lambda: o.save_variable(o.VARS_ACE_HEAD_SOURCE, dict(o._head_source), write=True)
        o._clear_filament_display = lambda h: None
        o._audit_state = lambda *a: None
        o._sync_ptc_to_active_ace = lambda: None
        o.log_always = lambda *a: None
        o._t = lambda *a, **kw: ''
        o._disp = lambda h: h + 1
        o._ace_error = lambda g, msg, **kw: ValueError(msg)
        o._new_head_source = lambda: {i: None for i in range(4)}
        o.printer = types.SimpleNamespace(
            lookup_object=lambda name, *a: (
                types.SimpleNamespace(get_status=lambda t: {'state': 'standby'})
                if name == 'print_stats'
                else None
            )
        )
        o.reactor = types.SimpleNamespace(NEVER=999, register_async_callback=lambda cb: self.queue.append(cb))
        self.queue = []
        self.attempted = {}
        self.clear_calls = []
        self.r = o._material_batch = types.SimpleNamespace(
            _idle=lambda **kwargs: True,
            native=types.SimpleNamespace(mask=lambda ace: 0),
            _identity=lambda ace, slot, uid, **kwargs: (
                ('port', self.link)
                if uid == 'uid:correct'
                else (_ for _ in ()).throw(ValueError('identity changed'))
            ),
            _fresh_park_sample=lambda *a, **k: (1, 1),
            now=lambda: 0,
            _same=lambda selection: True,
            _staged_park={0: 'anchor', 1: 'other'},
            clear_head_recovery=lambda *a: self.clear_calls.append(a),
        )
        self.link = object()
        o._unit_key = lambda i: 'uid:correct'
        o._serials = {0: self.link, 1: object()}
        o._bg_staged_identity[0] = ('uid:correct', self.link)
        self.confirm = dict(HEAD=0, ACE=0, SLOT=0, SERIAL='uid:correct', CONFIRM_PAST_Y=1)

    def test_sweep_never_infers_empty_path_from_sensor(self):
        self.o._bg_staged_sweep(1)
        self.assertEqual(self.o._bg_staged, {0: (0, 0), 1: (1, 1)})

    def test_identity_tracks_connection_without_park_origin(self):
        o = self.o
        o._unit_key = lambda i: 'uid:correct'
        o._serials = {0: self.link}
        o._bg_staged_identity[0] = ('uid:correct', self.link)
        self.assertTrue(o._staged_route_identity_valid(0, 0, 0))
        o._serials[0] = object()
        self.assertFalse(o._staged_route_identity_valid(0, 0, 0))

    def test_mixed_legacy_and_unknown_sweep(self):
        o = self.o
        o._bg_staged = {0: (0, 0), 1: (1, 1), 2: (2, 2)}
        o._bg_left_empty = {0, 1, 2}
        o._protocols[1] = types.SimpleNamespace(NAME='v1')
        o._bg_staged_stop_pending = {(2, 2)}
        o._bg_staged_sweep(1)
        self.assertEqual(o._bg_staged, {0: (0, 0), 2: (2, 2)})

    def test_uid_restore_allows_same_unit_but_not_replacement(self):
        o = self.o
        o.save_variables = types.SimpleNamespace(allVariables={'var': {'0': [0, 0, 'uid:correct']}})
        o.VARS_ACE_BG_STAGED = 'var'
        o._bg_staged = {}
        o._bg_left_empty = set()
        o._schedule_staged_feed_stop = lambda: None
        o._restore_bg_staged()
        o._serials[0] = object()
        self.assertEqual(o._bg_staged[0], (0, 0))
        self.assertTrue(o._staged_stop_identity_valid(0, 0))
        self.assertTrue(o._staged_route_identity_valid(0, 0, 0))
        o._unit_key = lambda i: 'uid:replacement'
        self.assertFalse(o._staged_stop_identity_valid(0, 0))
        self.assertFalse(o._staged_route_identity_valid(0, 0, 0))

    def test_serialized_uid_is_backward_readable_and_legacy_can_restore(self):
        o = self.o
        o._bg_staged_uid[0] = 'uid:correct'
        saved = o._bg_staged_serialized()
        self.assertEqual(saved['0'][:2], [0, 0])
        self.assertEqual(saved['0'][2], 'uid:correct')
        o.save_variables = types.SimpleNamespace(allVariables={'var': {'0': saved['0'][:2]}})
        o.VARS_ACE_BG_STAGED = 'var'
        o._bg_staged = {}
        o._bg_staged_uid = {}
        o._bg_left_empty = set()
        o._schedule_staged_feed_stop = lambda: None
        o._restore_bg_staged()
        self.assertEqual(o._bg_staged[0], (0, 0))
        self.assertNotIn(0, o._bg_staged_uid)

    def test_save_failure_rolls_back_variable_table(self):
        o = self.o
        o.VARS_ACE_BG_STAGED = 'var'
        o.save_variables = types.SimpleNamespace(allVariables={'var': {'old': [1, 1]}})
        o._bg_staged_uid[0] = 'uid:correct'

        def fail(k, v, write=False):
            o.save_variables.allVariables[k] = v
            raise OSError('disk')

        o.save_variable = fail
        with self.assertRaises(OSError):
            o._save_bg_staged_checked()
        self.assertEqual(o.save_variables.allVariables['var'], {'old': [1, 1]})

    def test_legacy_restore_with_source_preserves_original_behavior(self):
        self.o._protocols[0] = types.SimpleNamespace(NAME='v2')
        self.o._head_source[0] = {'ace_index': 0, 'slot': 0}
        self.o.save_variables = types.SimpleNamespace(allVariables={'var': {'0': [0, 0]}})
        self.o.VARS_ACE_BG_STAGED = 'var'
        self.o._bg_staged = {}
        self.o._bg_left_empty = set()
        self.o._schedule_staged_feed_stop = lambda: None
        self.o._restore_bg_staged()
        self.assertEqual(self.o._bg_staged, {})

    def test_restore_with_failed_source_and_old_tuple(self):
        self.o._head_source[0] = {'ace_index': 0, 'slot': 0, 'load_failed': True}
        self.o.save_variables = types.SimpleNamespace(allVariables={'var': {'0': [0, 0]}})
        self.o.VARS_ACE_BG_STAGED = 'var'
        self.o._bg_staged = {}
        self.o._bg_left_empty = set()
        self.o._schedule_staged_feed_stop = lambda: None
        self.o._restore_bg_staged()
        self.assertEqual(self.o._bg_staged[0], (0, 0))
        self.assertIn((0, 0), self.o._bg_staged_stop_pending)

    def test_stop_waits_for_callback_and_retains_rejected_or_timeout(self):
        o = self.o
        o._bg_staged_stop_pending = {(0, 0)}
        o._stop_feeding = lambda *a, **kw: False
        o._bg_staged_stop_tick(1, self.attempted)
        self.assertIn((0, 0), o._bg_staged_stop_pending)
        self.queue.pop()(1)
        self.assertIn((0, 0), o._bg_staged_stop_pending)
        o._connected_per_ace[0] = False
        o._bg_staged_stop_tick(10, self.attempted)
        self.assertIn((0, 0), o._bg_staged_stop_pending)

    def test_legacy_restart_stop_does_not_deadlock_on_rejection(self):
        o = self.o
        o._protocols[0] = types.SimpleNamespace(NAME='v1')
        o._bg_staged_stop_pending = {(0, 0)}
        o._stop_feeding = lambda *a, **kw: False
        o._bg_staged_stop_tick(1, self.attempted)
        self.assertNotIn((0, 0), o._bg_staged_stop_pending)
        self.queue.pop()(1)
        o._bg_staged_sweep(2)
        self.assertNotIn(0, o._bg_staged)

    def test_stop_skips_wrong_or_unknown_identity_and_allows_same_uid_reconnect(self):
        o = self.o
        o._bg_staged_stop_pending = {(0, 0)}
        o._stop_feeding = lambda *a, **kw: True
        o._unit_key = lambda i: 'uid:replacement'
        o._bg_staged_stop_tick(1, self.attempted)
        self.assertEqual(self.queue, [])
        o._bg_staged_identity.clear()
        o._unit_key = lambda i: 'uid:correct'
        o._bg_staged_stop_tick(2, self.attempted)
        self.assertEqual(self.queue, [])
        o._bg_staged_identity[0] = ('uid:correct', self.link)
        o._serials[0] = object()
        o._bg_staged_stop_tick(3, self.attempted)
        self.assertEqual(len(self.queue), 1)
        o._unit_key = lambda i: 'uid:replacement'
        self.queue.pop()(3)
        self.assertIn((0, 0), o._bg_staged_stop_pending)

    def test_clear_allows_other_lane_activity(self):
        self.r.native.mask = lambda ace: 2
        self.o.cmd_ACE_CLEAR_HEADS(Cmd(**self.confirm))
        self.assertNotIn(0, self.o._bg_staged)

    def test_rejected_stop_dispatched_only_once_per_link(self):
        o = self.o
        o._bg_staged_stop_pending = {(0, 0)}
        o._stop_feeding = lambda *args, **kwargs: False
        o._bg_staged_stop_tick(1, self.attempted)
        self.queue.pop()(1)
        o._bg_staged_stop_tick(2, self.attempted)
        self.assertFalse(self.queue)
        self.assertIn((0, 0), o._bg_staged_stop_pending)
        o._serials[0] = object()
        o._bg_staged_stop_tick(3, self.attempted)
        self.assertEqual(len(self.queue), 1)

    def test_clear_write_failure_preserves_route_and_can_retry(self):
        writer = self.o.save_variable

        source = dict(ace_index=0, slot=0, route_uid='uid:correct', load_pending=True)
        self.o._head_source[0] = source
        original = self.o._bg_staged_serialized()
        self.o.save_variables.allVariables[self.o.VARS_ACE_BG_STAGED] = original
        def fail_write(key, value, write):
            writer(key, value, write)
            raise OSError('disk full')

        self.o.save_variable = fail_write
        with self.assertRaisesRegex(ValueError, 'disk full'):
            self.o.cmd_ACE_CLEAR_HEADS(Cmd(**self.confirm))
        self.assertEqual(self.o._bg_staged[0], (0, 0))
        self.assertFalse(self.clear_calls)
        self.assertEqual(self.o._head_source[0], source)
        self.assertEqual(self.o.save_variables.allVariables[self.o.VARS_ACE_BG_STAGED], original)
        self.assertNotIn(self.o.VARS_ACE_HEAD_SOURCE, self.o.save_variables.allVariables)
        self.o.save_variable = writer
        self.o.cmd_ACE_CLEAR_HEADS(Cmd(**self.confirm))
        self.assertNotIn(0, self.o._bg_staged)

    def test_stop_acceptance_clears_pending_only_after_callback(self):
        o = self.o
        o._bg_staged_stop_pending = {(0, 0)}
        o._stop_feeding = lambda *a, **kw: True
        o._bg_staged_stop_tick(1, self.attempted)
        self.assertIn((0, 0), o._bg_staged_stop_pending)
        self.queue.pop()(1)
        self.assertNotIn((0, 0), o._bg_staged_stop_pending)

    def test_explicit_confirm_clears_only_matching_route(self):
        self.o._bg_staged_stop_pending = {(0, 0)}
        self.o.cmd_ACE_CLEAR_HEADS(Cmd(**self.confirm))
        self.assertEqual(self.o._bg_staged, {1: (1, 1)})
        self.assertEqual(self.r._staged_park, {1: 'other'})
        self.assertEqual(self.clear_calls, [(0, 0, 0, 'uid:correct')])
        self.assertFalse(self.o._bg_staged_stop_pending)

    def test_wrong_new_unit_cannot_clear_saved_uid(self):
        o = self.o
        o._bg_staged_uid[0] = 'uid:original'
        with self.assertRaisesRegex(ValueError, 'different unit UID'):
            o.cmd_ACE_CLEAR_HEADS(Cmd(**self.confirm))
        self.assertEqual(o._bg_staged[0], (0, 0))
        self.assertEqual(self.clear_calls, [])

    def test_failed_or_unsafe_confirmation_retains_record(self):
        for patch in ({'SERIAL': 'uid:wrong'}, {'SLOT': 1}, {'CONFIRM_PAST_Y': 0}):
            with self.subTest(patch=patch):
                with self.assertRaises(ValueError):
                    self.o.cmd_ACE_CLEAR_HEADS(Cmd(**(self.confirm | patch)))
                self.assertEqual(self.o._bg_staged[0], (0, 0))
        self.o._bg_staged_stop_inflight.add((0, 0))
        with self.assertRaises(ValueError):
            self.o.cmd_ACE_CLEAR_HEADS(Cmd(**self.confirm))
        self.assertEqual(self.o._bg_staged[0], (0, 0))

    def test_pending_route_clear_requires_same_idle_lane_and_confirmation(self):
        o = self.o
        del o._bg_staged[0]
        src = dict(ace_index=0, slot=0, route_uid='uid:correct', load_pending=True)
        o._head_source[0] = src
        o._head_source[2] = dict(ace_index=1, slot=2)
        with self.assertRaisesRegex(ValueError, 'CONFIRM_PAST_Y'):
            o.cmd_ACE_CLEAR_HEADS(Cmd(HEAD=0))
        o.cmd_ACE_CLEAR_HEADS(Cmd())
        self.assertEqual(o._head_source[0], src)
        self.assertIsNone(o._head_source[2])
        o._loading_heads.add(0)
        with self.assertRaisesRegex(ValueError, 'idle'):
            o.cmd_ACE_CLEAR_HEADS(Cmd(**self.confirm))
        o._loading_heads.clear()
        with self.assertRaises(ValueError):
            o.cmd_ACE_CLEAR_HEADS(Cmd(**(self.confirm | dict(SERIAL='uid:wrong'))))
        o.cmd_ACE_CLEAR_HEADS(Cmd(**self.confirm))
        self.assertIsNone(o._head_source[0])
        self.assertEqual(self.clear_calls, [(0, 0, 0, 'uid:correct')])

    def test_clear_does_not_consume_changed_source_or_failed_write(self):
        o = self.o
        del o._bg_staged[0]
        base = dict(ace_index=0, slot=0, route_uid='uid:correct', load_pending=True)
        o._head_source[0] = dict(base)
        o._material_batch._fresh_park_sample = lambda *a, **kw: o._head_source[0].update(slot=1)
        with self.assertRaisesRegex(ValueError, 'changed'):
            o.cmd_ACE_CLEAR_HEADS(Cmd(**self.confirm))
        self.assertEqual(o._head_source[0]['slot'], 1)
        o._material_batch._fresh_park_sample = lambda *a, **kw: None
        o._head_source[0] = dict(base)
        saved = {'0': dict(base)}
        o.save_variables.allVariables[o.VARS_ACE_HEAD_SOURCE] = saved
        def disk_full():
            o.save_variables.allVariables[o.VARS_ACE_HEAD_SOURCE] = {'0': None}
            raise OSError('disk full')
        o._save_head_source = disk_full
        with self.assertRaisesRegex(OSError, 'disk full'):
            o.cmd_ACE_CLEAR_HEADS(Cmd(**self.confirm))
        self.assertEqual(o._head_source[0], base)
        self.assertEqual(o.save_variables.allVariables[o.VARS_ACE_HEAD_SOURCE], saved)
        self.assertFalse(self.clear_calls)

    def test_unqualified_clear_keeps_staged_source(self):
        src = {'ace_index': 0, 'slot': 0, 'load_failed': True}
        self.o._head_source[0] = src
        self.o.cmd_ACE_CLEAR_HEADS(Cmd())
        self.assertEqual(self.o._head_source[0], src)
        with self.assertRaises(ValueError):
            self.o.cmd_ACE_CLEAR_HEADS(Cmd(HEAD=0))
        self.assertEqual(self.o._bg_staged[0], (0, 0))


class LoadResumeTests(unittest.TestCase):
    def make(self, result):
        T = methods(EXTRAS / 'ace.py', 'MultiAce', {'_cmd_ACE_LOAD_HEAD_body', '_stamp_pending_load', '_pending_load_problem'})
        o = T()
        self.o = o
        o._last_load_ok = True
        o._head_source = {0: None}
        o._bg_staged = {0: (0, 0)}
        o._bg_left_empty = {0}
        o._bg_staged_stop_pending = set()
        o._ace_mode = 'multi'
        o._active_device_index = 0
        o._swap_in_progress = False
        o._ace_devices = ['usb0', 'usb1']
        o._gate_status_per_ace = {0: [1] * 4}
        o.gate_status = [1] * 4
        o._offline_head_route = lambda head: None
        o._refuse_during_manual_load = lambda *a: None
        o.head_uses_ace = lambda h: True
        o._calibration_route_occupied = lambda: None
        o._wait_bg_op = lambda *a: None
        o._ensure_ace_available = lambda i: True
        o._unit_key = lambda i: 'uid:unit%d' % i
        o._strict_staged_route = lambda *a: True
        o._staged_route_identity_valid = lambda *a: True
        o._bg_staged_identity = {}
        o._bg_staged_uid = {}
        o._head_is_loaded = lambda h: False
        o._test_sensor = False
        o._head_sensor_present = lambda h: o._test_sensor
        o._is_print_active_or_paused = lambda: False
        o._ace_error = lambda cmd, msg, **kw: ValueError(msg)
        o._disp = lambda x: x + 1
        o._t = lambda *a, **kw: ''
        o.log_always = lambda *a: None
        o._finish_interrupted_retract = lambda *a: None
        o._material_batch = types.SimpleNamespace(
            take_staged_park=lambda *a: 'original-anchor',
            head_attempt=lambda *a: None,
            pending_load_park=None,
            _owns_head_motion=False,
        )
        o.toolhead = types.SimpleNamespace(
            get_extruder=lambda: types.SimpleNamespace(get_name=lambda: 'extruder')
        )
        o.EXTRUDER_MAP = {0: ('mock', 0)}
        o.VARS_ACE_HEAD_SOURCE = 'source'
        o.VARS_ACE_REVISION = 'rev'
        o.save_variables = types.SimpleNamespace(allVariables={})
        o._inherit_prev_capture = lambda h, a, s, d: d
        o._overlay_override = lambda a, s, d: d
        o._save_head_source = lambda pending_head=None: None
        o._save_bg_staged = lambda: None
        o._read_wheel_counts = lambda *a: None
        o._audit_state = lambda *a: None
        ff = types.SimpleNamespace(
            channel_state=['inited'], config={'load_finish': [True], 'auto_mode': [True]}
        )

        class Printer:
            def lookup_object(self, n, default=None):
                if n.startswith('filament_feed'):
                    return ff
                return None

        o.printer = Printer()

        def run(cmd):
            if cmd.startswith('FEED_AUTO'):
                if result == 'error':
                    raise RuntimeError('feed failed')
                ff.config['load_finish'][0] = result == 'success'
                if result == 'success':
                    o._test_sensor = True

        o.gcode = types.SimpleNamespace(run_script_from_command=run)
        o.reactor = types.SimpleNamespace(monotonic=lambda: 0, pause=lambda t: None)
        # End just after source persistence and staged clearing.
        o._info = {'slots': [{'rfid': 1}]}
        o._device_color_hex = lambda si: 'ffffff'

        class Done:
            def discard(self, head):
                raise StopIteration('after staged clear')

        o._ghost_heads = Done()
        return o

    def test_failed_resume_preserves_staged(self):
        o = self.make('error')
        with self.assertRaisesRegex(RuntimeError, 'feed failed'):
            o._cmd_ACE_LOAD_HEAD_body(Cmd(HEAD=0, ACE=0, SLOT=0))
        self.assertEqual(o._bg_staged, {0: (0, 0)})
        self.assertTrue(o._head_source[0]['load_failed'])

    def test_silent_skip_preserves_staged(self):
        o = self.make('skip')
        with self.assertRaises(ValueError):
            o._cmd_ACE_LOAD_HEAD_body(Cmd(HEAD=0, ACE=0, SLOT=0))
        self.assertEqual(o._bg_staged, {0: (0, 0)})
        self.assertIsNone(o._head_source[0])
        self.assertTrue(o._material_batch._head_refused_before_motion)

    def test_confirmed_resume_clears_staged(self):
        o = self.make('success')
        with self.assertRaises(StopIteration):
            o._cmd_ACE_LOAD_HEAD_body(Cmd(HEAD=0, ACE=0, SLOT=0))
        self.assertEqual(o._bg_staged, {})

    def test_other_source_never_reaches_feed(self):
        o = self.make('success')
        with self.assertRaises(ValueError):
            o._cmd_ACE_LOAD_HEAD_body(Cmd(HEAD=0, ACE=1, SLOT=0))
        self.assertEqual(o._bg_staged, {0: (0, 0)})


class BackgroundTests(unittest.TestCase):
    def test_different_source_is_refused_even_with_failed_head_source(self):
        T = methods(EXTRAS / 'ace_bg_swap.py', 'AceBgSwap', {'_load_core'})
        o = T()
        o._slot_status = lambda *a: 'ready'
        ace = types.SimpleNamespace(
            _bg_staged={0: (0, 0)},
            _serials={1: object()},
            _bg_dock_coil={},
            _head_source={0: {'ace_index': 1, 'slot': 0, 'load_failed': True}},
        )
        with self.assertRaisesRegex(RuntimeError, 'another filament'):
            o._load_core(0, ace, None, None, None, None, 1, 0, 200, 0)
        self.assertEqual(ace._bg_staged, {0: (0, 0)})

    def test_staged_persistence_failure_prevents_feed_start(self):
        T = methods(EXTRAS / 'ace_bg_swap.py', 'AceBgSwap', {'_mark_staged'})
        ace = types.SimpleNamespace(
            _bg_staged={},
            _bg_staged_identity={},
            _bg_staged_uid={},
            _bg_left_empty=set(),
            _unit_key=lambda i: 'uid:correct',
            _serials={0: object()},
            _connected_per_ace={0: True},
            _strict_staged_route=lambda i: True,
            _save_bg_staged_checked=lambda: (_ for _ in ()).throw(OSError('disk')),
        )
        with self.assertRaisesRegex(OSError, 'disk'):
            T()._mark_staged(ace, 0, 0, 0)
        self.assertEqual(ace._bg_staged, {})
        self.assertEqual(ace._bg_staged_uid, {})

    def test_persistence_failure_preserves_existing_hold(self):
        T = methods(EXTRAS / 'ace_bg_swap.py', 'AceBgSwap', {'_mark_staged'})
        ace = types.SimpleNamespace(
            _bg_staged={0: (0, 0)},
            _bg_staged_identity={0: ('uid:a', object())},
            _bg_staged_uid={0: 'uid:a'},
            _bg_left_empty={0},
            _strict_staged_route=lambda i: True,
            _save_bg_staged_checked=lambda: (_ for _ in ()).throw(OSError('disk')),
        )
        with self.assertRaises(OSError):
            T()._mark_staged(ace, 0, 0, 0)
        self.assertEqual(ace._bg_staged, {0: (0, 0)})
        self.assertEqual(ace._bg_staged_uid, {0: 'uid:a'})


class StaleFeedTests(unittest.TestCase):
    def simulate(self, prior, results):
        T = methods(EXTRAS / 'ace_bg_swap.py', 'AceBgSwap', {'_load_core'})
        o = T()
        calls = []
        results = iter(results)
        o._slot_status = lambda *a: 'ready'
        o._set_state = lambda *a: None
        o._check_docked = lambda *a: None
        o._say = lambda *a: None
        o._dh = lambda n: n + 1
        o._dwell_fan = lambda *a: None
        o._ace_unwind = lambda *a, **k: None
        o._pause = lambda *a: None
        o._bg_dec_log = lambda *a: None
        o._blocked_same_place = lambda *a: False
        o._release_heat = lambda *a: None
        o._relax_buffer = lambda *a: None
        o._ace_feed_to_gears = lambda *a: (next(results), (None, 0, None, None))

        def mark(ace, h, a, s):
            ace._bg_staged[h] = (a, s)

        def clear(ace, h):
            calls.append('clear')
            ace._bg_staged.pop(h, None)

        o._mark_staged = mark
        o._clear_staged = clear
        park = types.SimpleNamespace(
            capture_load_park=lambda *a, **kw: 'origin',
            remember_transport_park=lambda *a: None,
            _staged_park={0: 'origin'},
        )
        ace = types.SimpleNamespace(
            _bg_staged={0: (0, 0)} if prior else {},
            _serials={0: object()},
            _bg_staged_stop_pending=set(),
            _bg_dock_coil={},
            _strict_staged_route=lambda a: True,
            _staged_route_identity_valid=lambda *a: True,
            _is_empty_status=lambda s: False,
            _material_batch=park,
            get_feed_speed=lambda a: 20,
            get_load_length=lambda a, s: 1000,
            head_load_retry={},
            load_retry=1,
            head_load_retry_retract={},
            load_retry_retract=50,
        )
        with self.assertRaises(RuntimeError):
            o._load_core(0, ace, None, None, None, None, 0, 0, 200, 0, transport_only=True)
        return ace, calls

    def test_stale_first_new_only_releases(self):
        ace, calls = self.simulate(False, ['stale'])
        self.assertEqual(calls, ['clear'])
        self.assertEqual(ace._bg_staged, {})

    def test_stale_prior_or_after_partial_preserves(self):
        for prior, results in ((True, ['stale']), (False, ['partial', 'stale'])):
            with self.subTest(prior=prior):
                ace, calls = self.simulate(prior, results)
                self.assertEqual(calls, [])
                self.assertEqual(ace._bg_staged, {0: (0, 0)})


if __name__ == '__main__':
    unittest.main()
