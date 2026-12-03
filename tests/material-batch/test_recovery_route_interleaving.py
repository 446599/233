"""Cross the actual head-load, source serialization, restart and retry boundaries."""
import importlib.util
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from test_recovery_admission import ROOT, ace

spec = importlib.util.spec_from_file_location(
    'staged_fixtures', ROOT / 'bundles/full-system-1902/test_staged_recovery_1925.py')
staged = importlib.util.module_from_spec(spec)
spec.loader.exec_module(staged)


class StopAtSnapshot(Exception):
    pass


class RouteInterleavingTests(TestCase):
    def setUp(self):
        self.machine = m = staged.LoadResumeTests().make('success')
        m._bg_staged = {}
        m._head_source = dict.fromkeys(range(4))
        m._material_batch.capture_load_park = Mock(return_value=None)
        m._save_head_source = lambda: ace.MultiAce._save_head_source(m)
        m.save_variable = lambda key, value, write: m.save_variables.allVariables.update({key: value})
        m.VARS_UNIT_KEYS = 'keys'
        m.VARS_UNIT_PARKED = 'parked'
        m._offline_head_route = lambda head: ace.MultiAce._offline_head_route(m, head)
        m._reconcile_filament_feed_init = Mock()
        m._loading_heads = set()
        m._connected_per_ace = {0: True, 1: True}
        m._reconnecting_per_ace = {}
        m._feed_op_running = lambda head: False
        m._reconcile_clear_head_route = lambda head: ace.MultiAce._reconcile_clear_head_route(m, head)
        self.load = staged.Cmd(HEAD=0, ACE=0, SLOT=0)

    def restart(self):
        self.machine._head_source = dict.fromkeys(range(4))
        ace.MultiAce._restore_head_source(self.machine)

    def test_rfid_rewrite_during_load_preserves_pending_across_restart(self):
        class PowerLoss(BaseException):
            pass

        m = self.machine
        def write_other_source(command):
            if command.startswith('FEED_AUTO'):
                self.assertTrue(m._head_source[0]['load_pending'])
                m._head_source[2] = {'ace_index': 1, 'slot': 2, 'color': 'FF00FF'}
                m._save_head_source()
                raise PowerLoss()

        m.gcode.run_script_from_command = write_other_source
        with self.assertRaises(PowerLoss):
            m._cmd_ACE_LOAD_HEAD_body(self.load)
        self.restart()
        self.assertTrue(m._head_source[0]['load_pending'])
        self.assertEqual(m._head_source[2]['color'], 'FF00FF')
        self.assertEqual(m._head_source[0]['route_uid'], 'uid:unit0')

    def test_live_partial_load_rejects_a_different_source_before_tool_or_feed(self):
        m = self.machine
        current = {'ace_index': 1, 'slot': 0, 'route_uid': 'uid:unit1', 'load_failed': True}
        m._head_source[0] = current
        run = m.gcode.run_script_from_command
        m.gcode.run_script_from_command = Mock(wraps=run)
        for request in (self.load, staged.Cmd(HEAD=0)):
            with self.assertRaisesRegex(ValueError, 'shared tube'):
                m._cmd_ACE_LOAD_HEAD_body(request)
            self.assertIs(m._head_source[0], current)
        m.gcode.run_script_from_command.assert_not_called()
        m._head_source[0] = None
        m._head_source[2] = current  # a different nozzle has its own tube
        with self.assertRaisesRegex(StopIteration, 'after staged clear'):
            m._cmd_ACE_LOAD_HEAD_body(self.load)
        self.assertEqual(m._head_source[0]['route_uid'], 'uid:unit0')
        self.assertIs(m._head_source[2], current)

    def test_retry_refused_before_motion_restores_old_route_then_success_confirms(self):
        m = self.machine
        old = dict(ace_index=0, slot=0, route_uid='uid:unit0', load_pending=True, load_failed=True)
        m._head_source[0] = old
        run = m.gcode.run_script_from_command
        def refuse(command):
            if command.startswith('FEED_AUTO'):
                m._material_batch._head_refused_before_motion = True
                raise ValueError('inlet empty')
        m.gcode.run_script_from_command = refuse
        with self.assertRaisesRegex(ValueError, 'inlet empty'):
            m._cmd_ACE_LOAD_HEAD_body(self.load)
        self.assertIs(m._head_source[0], old)
        self.assertTrue(m.save_variables.allVariables['source']['0']['load_pending'])
        m.gcode.run_script_from_command = run
        with self.assertRaisesRegex(StopIteration, 'after staged clear'):
            m._cmd_ACE_LOAD_HEAD_body(self.load)
        self.assertNotIn('load_pending', m.save_variables.allVariables['source']['0'])
        self.assertNotIn('load_failed', m._head_source[0])

    def test_uid_replacement_is_not_the_original_lane(self):
        m = self.machine
        m._head_source[0] = dict(ace_index=0, slot=0, route_uid='uid:previous', load_pending=True)
        m.gcode.run_script_from_command = Mock()
        with self.assertRaisesRegex(ValueError, 'shared tube'):
            m._cmd_ACE_LOAD_HEAD_body(self.load)
        m.gcode.run_script_from_command.assert_not_called()

    def print_start_to_snapshot(self):
        m = self.machine
        m._job_note_start = m._calibration_abort = m._write_virtual_tool_map = m._plan_virtual_preload = Mock()
        m._resolve_tool_pins = Mock(return_value={})
        m._sniff_print_gcode_loads = Mock(return_value=True)
        m._head_filament_present = lambda sensor, head: False
        m.printer.lookup_object = lambda name, default=None: (
            object() if name.startswith('filament_motion_sensor') else None)
        m._job_snapshot_sources = Mock(side_effect=StopAtSnapshot)
        with self.assertRaises(StopAtSnapshot):
            ace.MultiAce._on_print_start(m)

    def test_partial_bulk_return_and_old_version_both_keep_y_until_source_is_clear(self):
        m = self.machine
        m._head_source[0] = dict(ace_index=0, slot=0)
        m._retract_stops_with_host = lambda idx: True
        m._retract_pending = {}
        ace.MultiAce._retract_pending_mark(m, 0, 0, 930, 0)
        self.assertTrue(m.save_variables.allVariables['source']['0']['load_pending'])
        self.restart()
        self.print_start_to_snapshot()
        self.assertTrue(m._head_source[0]['load_pending'])
        m.save_variables.allVariables['source']['0'] = dict(ace_index=0, slot=0)
        m.save_variables.allVariables['keys'] = {'0': 'uid:unit0'}  # .39 device order
        self.restart()
        self.print_start_to_snapshot()
        self.assertTrue(m.save_variables.allVariables['source']['0']['load_pending'])
        m._gate_status_per_ace[0][0] = ace.GATE_EMPTY
        m._connected_per_ace[0] = False
        self.print_start_to_snapshot()
        self.assertIsNotNone(m._head_source[0])
        m._connected_per_ace[0] = True
        self.print_start_to_snapshot()
        self.assertIsNone(m._head_source[0])
        self.assertIsNone(m.save_variables.allVariables['source']['0'])

    def test_empty_hint_and_stale_inlet_never_clear_another_units_path(self):
        m = self.machine
        m._head_source[0] = dict(ace_index=0, slot=0, gate_empty=True, route_uid='uid:original')
        m._gate_status_per_ace[0][0] = ace.GATE_EMPTY
        self.print_start_to_snapshot()
        self.assertEqual(m._head_source[0]['route_uid'], 'uid:original')
        m._unit_key = lambda idx: 'uid:original'
        m._reconnecting_per_ace[0] = True
        self.print_start_to_snapshot()
        self.assertIsNotNone(m._head_source[0])
        m._reconnecting_per_ace[0] = False
        m._gate_status_per_ace[0][0] = ace.GATE_UNKNOWN  # initial state after reopen
        self.print_start_to_snapshot()
        self.assertIsNotNone(m._head_source[0])
        m._gate_status_per_ace[0][0] = ace.GATE_EMPTY
        self.print_start_to_snapshot()
        self.assertIsNone(m._head_source[0])
        m._head_source[0] = dict(ace_index=0, slot=0)  # unmatched pre-UID history
        self.print_start_to_snapshot()
        self.assertTrue(m._head_source[0]['load_pending'])

    def test_unreadable_finish_and_empty_nozzle_do_not_confirm_a_load(self):
        m = self.machine
        ff = m.printer.lookup_object('filament_feed mock')
        def lose_status(command):
            if command.startswith('FEED_AUTO'):
                ff.config.pop('load_finish')
        m.gcode.run_script_from_command = lose_status
        with self.assertRaises(ValueError):
            m._cmd_ACE_LOAD_HEAD_body(self.load)
        self.assertTrue(m.save_variables.allVariables['source']['0']['load_pending'])

    def test_display_auto_feed_routes_interrupted_lane_through_normal_guard(self):
        # Exercise the actual FEED_AUTO entry, before it changes machine state.
        cls = staged.methods(staged.EXTRAS / 'filament_feed_ace.py', 'FilamentFeed', {'cmd_FEED_AUTO'})
        method = cls.cmd_FEED_AUTO
        method.__globals__.update(FEED_CHANNEL_NUMS=2, FEED_STA_LOAD_FINISH='load_finish', FEED_OK=0)
        m = self.machine
        m._head_source[0] = dict(ace_index=1, slot=0, route_uid='uid:unit1', load_failed=True)
        m._in_internal_load_head = False
        m._ensure_active_ace_for_head = lambda head: m._active_device_index
        m._ace_slot_for_head = lambda head: 0
        commands = []
        def run(cmd):
            commands.append(cmd)
            params = {k: int(v) for k, v in (part.split('=') for part in cmd.split()[1:])}
            m._cmd_ACE_LOAD_HEAD_body(staged.Cmd(**params))
        feed = SimpleNamespace(printer=m.printer, ace=m, gcode=SimpleNamespace(run_script_from_command=run),
                               channel_state=['inited'], config={'auto_mode': [True]}, filament_ch=[0],
                               runout_sensor=[SimpleNamespace(get_status=lambda t: {'enabled': True})])
        gcmd = SimpleNamespace(get_int=lambda k, d=None, **kw: {'CHANNEL':0, 'LOAD':1}.get(k,d),
                               get=lambda k,d=None:d, get_raw_command_parameters=lambda:'CHANNEL=0 LOAD=1')
        with self.assertRaisesRegex(ValueError, 'shared tube'):
            method(feed, gcmd)
        self.assertEqual(commands, ['ACE_LOAD_HEAD HEAD=0 ACE=0 SLOT=0'])

    def test_implicit_retry_never_sends_a_second_partial_retract(self):
        m = self.machine
        m._retract_pending = {'0_0': {'head': 0, 'ace': 0, 'slot': 0, 'len': 300}}
        m._retract_pending_clear = m._retract_pending.pop
        m._finish_interrupted_retract = lambda *args: ace.MultiAce._finish_interrupted_retract(m, *args)
        m._retract = Mock()
        with self.assertRaisesRegex(StopIteration, 'after staged clear'):
            m._cmd_ACE_LOAD_HEAD_body(staged.Cmd(HEAD=0))
        m._retract.assert_not_called()
        self.assertEqual(m._retract_pending, {})

    def test_unplugged_before_reboot_blocks_only_its_y_and_clears_by_uid(self):
        m = self.machine
        m._is_print_active_or_paused = lambda: False
        parked = {}
        m._head_source[0] = dict(ace_index=1, slot=0, load_pending=True, route_uid='uid:unit1')
        m._unit_state_stores = lambda: [('head_source', m._head_source, m._save_head_source)]
        m._unit_state_split = ace.MultiAce._unit_state_split
        m._unit_state_join = ace.MultiAce._unit_state_join
        m._unit_tag_reads_remap = Mock()
        ace.MultiAce._unit_state_remap(m, {1: ('uid:unit1', None)}, parked)
        parked['uid:unit1']['overrides'] = {'0': {'material': 'PLA'}}
        m.save_variables.allVariables['parked'] = parked
        self.assertIsNone(m._head_source[0])
        self.assertIsNone(m._offline_head_route(1))
        with self.assertRaisesRegex(ValueError, 'offline ACE'):
            m._cmd_ACE_LOAD_HEAD_body(self.load)
        for uid, confirmed in [('uid:unit0', 1), ('uid:unit1', 0)]:
            with self.assertRaisesRegex(ValueError, 'Check the tip'):
                ace.MultiAce.cmd_ACE_CLEAR_HEADS(m, staged.Cmd(HEAD=0, SLOT=0, SERIAL=uid, CONFIRM_PAST_Y=confirmed))
        self.assertEqual(m._offline_head_route(0), ('uid:unit1', 0))
        confirm = staged.Cmd(HEAD=0, SLOT=0, SERIAL='uid:unit1', CONFIRM_PAST_Y=1)
        writer = m.save_variable
        def disk_full(key, value, write):
            writer(key, value, write)
            raise OSError('disk full')
        m.save_variable = disk_full
        with self.assertRaisesRegex(OSError, 'disk full'):
            ace.MultiAce.cmd_ACE_CLEAR_HEADS(m, confirm)
        self.assertEqual(m._offline_head_route(0), ('uid:unit1', 0))
        m.save_variable = writer
        ace.MultiAce.cmd_ACE_CLEAR_HEADS(m, confirm)
        self.assertIsNone(m._offline_head_route(0))
        self.assertEqual(m.save_variables.allVariables['parked']['uid:unit1']['overrides'], {'0':{'material':'PLA'}})

    def test_stock_load_persists_after_ready_before_first_ace_motion(self):
        m = self.machine
        m._in_internal_load_head = False
        m.dwell = Mock()
        m.send_request_to = Mock()
        m.wait_ace_motion_ready_on = Mock(side_effect=ValueError('busy'))
        with self.assertRaisesRegex(ValueError, 'busy'):
            ace.MultiAce._feed(m, 0, 800, 60, 0, ace=1, head=0)
        self.assertIsNone(m._head_source[0])
        m.send_request_to.assert_not_called()
        m.wait_ace_motion_ready_on = Mock()
        def send(idx, request, callback):
            row = m.save_variables.allVariables['source']['0']
            self.assertEqual((idx, request['params']['index']), (1, 0))
            self.assertTrue(row['load_pending'])
            self.assertEqual(row['route_uid'], 'uid:unit1')
        m.send_request_to.side_effect = send
        ace.MultiAce._feed(m, 0, 800, 60, 0, ace=1, head=0)
        self.restart()
        self.assertEqual(m._head_source[0]['route_uid'], 'uid:unit1')
