from dataclasses import replace
import importlib
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
PRODUCTION_EXTRAS = ROOT / "providers/multiACE-1.94/klipper/extras"
BUNDLE_TESTS = ROOT / "bundles/ace2k-native-slot-exit"
package = types.ModuleType("batchprod")
package.__path__ = [str(PRODUCTION_EXTRAS)]
sys.modules[package.__name__] = package
batch_runtime = importlib.import_module("batchprod.material_batch_runtime")
sys.modules["material_batch_runtime"] = batch_runtime
serial = types.ModuleType("serial")
serial.SerialException = Exception
sys.modules.setdefault("serial", serial)
ace = importlib.import_module("batchprod.ace")
sys.path.insert(0, str(BUNDLE_TESTS))
spec = importlib.util.spec_from_file_location(
    "batchfixture", BUNDLE_TESTS / "test_material_batch_runtime.py"
)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class GcodeRequest:
    def get_int(self, key, default=None):
        return {"HEAD": 0, "ACE": 0, "SLOT": 0}.get(key, default)

    def get(self, key, default=None):
        return (
            str(self.get_int(key, default))
            if self.get_int(key, default) is not None
            else None
        )

    def get_float(self, key, default=None, **limits):
        return default

    def error(self, message):
        return RuntimeError(message)


class RecoveryAdmissionTests(unittest.TestCase):
    def setUp(self):
        fixture.MaterialRuntimeTests.setUp(self)
        self.device = self.a
        self.reactor = self.r
        self.device.auto_bowden_length = False
        self.device._swap_in_progress = False
        self.device._gate_status_per_ace = {
            unit_index: [1] * 4 for unit_index in range(4)
        }
        self.device._bg_staged_identity = {}
        self.device._material_batch = self.runtime
        self.device._staged_route_identity_valid = (
            lambda head, unit, slot: ace.MultiAce._staged_route_identity_valid(
                self.device, head, unit, slot
            )
        )

    def test_local_upgrade_uses_outstanding_work_not_parked_material(self):
        ace = types.SimpleNamespace(_loading_heads=set(), _retract_pending={},
                                    _bg_staged={1: (0, 1)})
        runtime = types.SimpleNamespace(ace=ace, head_running=None, tasks={})
        def idle():
            return batch_runtime.MaterialBatchRuntime.ota_motion_idle(runtime, include_parked=False)

        self.assertFalse(batch_runtime.MaterialBatchRuntime.ota_motion_idle(runtime))
        for state in ('complete', 'recovery', 'awaiting_parking'):
            runtime.tasks[1] = types.SimpleNamespace(state=state)
            with self.subTest(state=state):
                self.assertTrue(idle())
        for state in ('queued', 'sampling', 'stopping', 'native', 'head_running'):
            runtime.tasks[1].state = state
            with self.subTest(state=state):
                self.assertFalse(idle())
        runtime.tasks.clear()
        ace._retract_pending[1] = True
        self.assertFalse(idle())

    def test_head_mode_confirm_checks_the_lane_without_treating_slot_as_head(self):
        self.device._ace_mode = 'head'
        self.device.head_uses_ace = lambda head: head == 0
        self.assertFalse(self.runtime._idle())
        self.assertTrue(self.runtime._idle(any_mode=True))
        uid = self.device._unit_key(1)
        with self.assertRaises(ValueError):
            self.runtime._identity(1, 3, uid)
        port, link = self.runtime._identity(1, 3, uid, physical_only=True)
        route = batch_runtime.Selection(1, 3, uid, port, link, 'confirm_clear')
        self.assertTrue(self.runtime._same(route))
        self.device._serials[1] = object()
        self.assertFalse(self.runtime._same(route))

    def test_swap_retries_only_the_original_unfinished_strand_without_unloading(self):
        class ReachedLoad(BaseException):
            pass

        gcmd = GcodeRequest()
        route = dict(ace_index=0, slot=0, route_uid='uid:test', load_pending=True)
        m = Mock()
        m._pending_load_problem = lambda *args: ace.MultiAce._pending_load_problem(m, *args)
        m._head_source, m._loading_heads, m._bg_staged = {0: route}, set(), {}
        m._ghost_heads, m._bg_left_empty, m._fa_load_disable = set(), set(), set()
        m.swap_anti_ooze_retract = .5
        m._head_sensor_present.return_value = False
        m._unit_key.return_value = 'uid:test'
        m._is_actively_printing.return_value = True
        m._disp = lambda head: head + 1
        m.toolhead.get_extruder.return_value.get_name.return_value = 'extruder'
        m.toolhead.get_extruder.return_value.get_heater.return_value.target_temp = 215
        m._gate_status_per_ace, m._feed_assist_per_ace, m._swap_print_temp = {}, {}, {}
        m.gate_status = [ace.GATE_AVAILABLE] * 4
        m._await_known_gate.return_value = ace.GATE_AVAILABLE
        m._get_swap_temp.return_value = 215
        m._active_device_index, m._auto_feed_enabled = 0, True
        m._pos_snapshot.return_value = ([0.] * 4, 1., True, 0., 0.)
        m._head_filament_present.return_value = False
        m.purge_desc.return_value = (0, 'stock')
        sensor = Mock()
        m.printer.lookup_object.side_effect = lambda name, *args: (
            sensor if name.startswith('filament_motion_sensor') else Mock())
        moves = []
        def dispatch(line):
            moves.append(line)
            if line.startswith('ACE_LOAD_HEAD'):
                raise ReachedLoad()
        m.gcode.run_script_from_command.side_effect = dispatch
        for reason in ('different source', 'different slot staged', 'sensor occupied',
                       'sensor unreadable', 'same head busy'):
            with self.subTest(reason=reason):
                m._unit_key.return_value = 'uid:replacement' if reason == 'different source' else 'uid:test'
                m._head_sensor_present.return_value = {
                    'sensor occupied': True, 'sensor unreadable': None}.get(reason, False)
                m._loading_heads = {0} if reason == 'same head busy' else set()
                m._bg_staged = {0: (0, 1)} if reason == 'different slot staged' else {}
                ace.MultiAce._cmd_ACE_SWAP_HEAD_body(m, gcmd)
                m._pause_for_recovery.assert_called_once()
                m._pause_for_recovery.reset_mock()
                self.assertEqual(moves, [])
        m._loading_heads.clear()
        with self.assertRaises(ReachedLoad):
            ace.MultiAce._cmd_ACE_SWAP_HEAD_body(m, gcmd)
        self.assertEqual([x for x in moves if x.startswith(('ACE_LOAD_HEAD','ACE_UNLOAD_HEAD'))],
                         ['ACE_LOAD_HEAD HEAD=0 ACE=0 SLOT=0'])
        m._arm_fa_for.assert_not_called()

    def row(self, unit, slot):
        return fixture.MaterialRuntimeTests.row(self, unit, slot)

    def preview(self, action, rows):
        return fixture.MaterialRuntimeTests.preview(self, action, rows)

    def start(self, preview, confirm=True):
        return fixture.MaterialRuntimeTests.start(self, preview, confirm)

    def make_recovery(
        self, action="load", route="head_load", uid="uid:unit0", token=""
    ):
        selection = batch_runtime.Selection(
            0, 0, uid, "usb0", self.device._serials[0], route
        )
        task = batch_runtime.Task(
            "old", "oldbatch", action, selection, state="recovery", token=token
        )
        self.runtime.tasks[task.id] = task
        return task

    def missing_loaded_route(self):
        self.device._head_source[3] = {"ace_index": 1, "slot": 3}
        self.sensors[3] = True
        self.runtime._park_store().forget("uid:unit1", 3)
        self.device._bg_staged_uid = {}
        self.device._released_eject_anchor = {}
        self.device._save_bg_staged_checked = Mock()
        self.n.begin_released = self.n.begin_parked

    def test_fixed_length_unload_with_no_park_record_reaches_normal_feed(self):
        self.missing_loaded_route()
        a, rt = self.device, self.runtime
        a._active_device_index = 1
        a._ace_section_retract_length_slot = {}
        a._ace_section_retract_length = {0: 1350, 1: 1630}
        a.retract_length = 1950
        a.get_retract_length = lambda unit, slot: ace.MultiAce.get_retract_length(a, unit, slot)
        rt._park_length = Mock(side_effect=AssertionError('manual unload consulted calibration'))
        rt._loaded_park[3] = replace(rt.head_attempt(1, 3), route='encoder_unload',
                                     anchor=(0, 0), flow_start_encoder=1_300_000)
        for override, expected in ((0, 1630), (880, 880)):
            plan, distance = rt.head_park_plan(3, 1, 3, override)
            self.assertEqual(plan.route, 'head_unload')
            a._retract_length_override = distance or None
            self.assertEqual(ace.MultiAce._resolve_retract_length(a, 3), expected)
        a._ace_section_retract_length_slot[1, 3] = 1510
        def unload(line):
            self.assertEqual(line, 'ACE_UNLOAD_HEAD HEAD=3 ACE=1 SLOT=3')
            plan, override = rt.head_park_plan(3, 1, 3, 0)
            a._retract_length_override = override or None
            self.assertEqual(ace.MultiAce._resolve_retract_length(a, 3), 1510)
            self.sensors[3] = False
            a._last_unload_ok = True
            a._head_source[3] = None
        a.gcode.run_script_from_command.side_effect = unload
        batch = self.start(self.preview('unload', [self.row(1, 3)]))
        rt.tick(10)
        self.reactor.callbacks.pop(0)(10)
        self.assertEqual(rt.tasks[batch['tasks'][0]].state, 'complete')
        self.assertEqual(self.started, [])
        rt._park_length.assert_not_called()

    def test_fixed_length_keeps_auto_and_physical_source_checks_separate(self):
        self.missing_loaded_route()
        a, rt = self.device, self.runtime
        a.auto_bowden_length = True
        self.assertFalse(self.preview('unload', [self.row(1, 3)])['ticket'])
        a.auto_bowden_length = False
        a._head_source[3]['route_uid'] = 'uid:replacement'
        result = self.preview('unload', [self.row(1, 3)])
        self.assertFalse(result['ticket'])
        self.assertIn('recorded head source', result['slots'][0]['detail'])
        a._head_source[3]['route_uid'] = a._unit_key(1)
        self.sensors[3] = False
        self.assertFalse(self.preview('unload', [self.row(1, 3)])['ticket'])
        a._head_source[3] = None
        self.assertIsNone(rt.capture_load_park(3, 1, 3, None))
        self.assertFalse(self.sent)
        a.gcode.run_script_from_command.assert_not_called()

    def test_explicit_eject_releases_known_head_then_requires_native_completion(self):
        self.missing_loaded_route()
        self.device._head_source[2] = {"ace_index": 1, "slot": 2}
        self.sensors[2] = True
        self.assertTrue(self.preview("unload", [self.row(1, 3)])["ticket"])
        preview = self.preview("eject", [self.row(1, 3)])
        self.assertFalse(preview["needs_parking_confirmation"])
        batch = self.start(preview, False)
        task = self.runtime.tasks[batch["tasks"][0]]

        def unload(command):
            self.assertEqual(command, "ACE_UNLOAD_HEAD HEAD=3 ACE=1 SLOT=3")
            self.assertEqual(self.runtime.head_eject_selection(3, 1, 3), task.selection)
            plan, length = self.runtime.head_park_plan(3, 1, 3, 0, eject=True)
            self.assertEqual((plan, length), (task.selection, batch_runtime.PROBE_MM))
            self.device._bg_staged[3] = (1, 3)
            self.device._bg_staged_uid[3] = "uid:unit1"
            self.device._head_source[3] = None
            self.sensors[3] = False
            self.device._last_unload_ok = True

        self.device.gcode.run_script_from_command.side_effect = unload
        self.device._clear_staged_checked = Mock()
        self.runtime.tick(10)
        self.reactor.callbacks.pop(0)(10)
        self.assertEqual((task.state, len(self.started)), ("native", 1), task.detail)
        proof = self.started[0]
        self.assertIsInstance(proof, batch_runtime.ReleasedHeadProof)
        self.assertEqual((proof.ace, proof.slot), (1, 3))
        self.runtime.tick(11)
        self.device._clear_staged_checked.assert_not_called()
        self.n.jobs[task.token].state = "complete"
        self.runtime.tick(12)
        self.device._clear_staged_checked.assert_called_once_with(3, 1, 3, "uid:unit1")
        self.assertEqual(task.state, "complete")
        self.assertTrue(self.sensors[2])

    def test_missing_reference_does_not_authorize_uncertain_or_failed_release(self):
        self.missing_loaded_route()
        self.device._gate_status_per_ace[1][3] = 0
        self.assertFalse(self.preview("eject", [self.row(1, 3)])["ticket"])
        self.device._gate_status_per_ace[1][3] = 1
        self.device._bg_staged[3] = (2, 3)
        self.assertFalse(self.preview("eject", [self.row(1, 3)])["ticket"])
        self.device._bg_staged.clear()
        batch = self.start(self.preview("eject", [self.row(1, 3)]), False)
        self.device._last_unload_ok = False
        self.runtime.tick(10)
        self.reactor.callbacks.pop(0)(10)
        self.assertEqual(self.runtime.tasks[batch["tasks"][0]].state, "recovery")
        self.assertEqual(self.started, [])

    def test_retry_released_lane_requires_identical_stationary_counters(self):
        self.missing_loaded_route()
        self.device._bg_staged[3] = (1, 3)
        self.device._bg_staged_uid[3] = "uid:unit1"
        self.device._head_source[3] = None
        self.sensors[3] = False
        row = [self.row(1, 3)]
        self.assertFalse(self.preview("eject", row)["ticket"])
        self.device._released_eject_anchor[3] = (1, 3, "uid:unit1", *self.counters[1,3])
        preview = self.preview("eject", row)
        self.assertTrue(preview["ticket"])
        self.assertFalse(preview["needs_parking_confirmation"])
        self.start(preview, False)
        self.runtime.tick(10)
        self.assertEqual(len(self.started), 1)
        self.assertIsInstance(self.started[0], batch_runtime.ReleasedHeadProof)
        self.device.gcode.run_script_from_command.assert_not_called()
        self.runtime.tasks.clear()
        self.counters[1,3] = (500, 600)
        self.assertFalse(self.preview("eject", row)["ticket"])

    def test_native_guard_transfers_only_the_released_lanes_in_use_bit(self):
        guard_module = importlib.import_module("batchprod.native_link_guard")
        worker_cls = importlib.import_module("batchprod.native_exit_worker").NativeExitWorker
        link_cls = importlib.import_module("batchprod.ace_protocol_ace2k").Ace2kLink
        from struct import pack
        link = link_cls(types.SimpleNamespace(is_open=True), clock=lambda: 10.)
        link._ready = True
        link.uid = pack("<3I", 1, 2, 3)
        link.dictionary = types.SimpleNamespace(has=lambda name: True, constant=lambda name, default: default)
        link._in_use = 12
        link._feed = (10., {"mode": bytes(4), "seq": bytes(4)})
        link._send = Mock(return_value=True)
        link._native_exit = guard_module.NativeExitLinkGuard(link)
        worker = worker_cls(link, None)
        request = dict(token="a", uid="uid:00000001-00000002-00000003", index=3, park_anchor=[1, 2])
        with self.assertRaisesRegex(RuntimeError, "in use"):
            worker.request("native_exit_prepare", request)
        with self.assertRaises(ValueError):
            worker.request("native_exit_prepare", dict(request, released_head=2))
        link._follow_want.add(3)
        with self.assertRaisesRegex(RuntimeError, "in use"):
            worker.request("native_exit_prepare", dict(request, released_head=3))
        link._follow_want.clear()
        self.assertEqual(worker.request("native_exit_prepare", dict(request, released_head=3))["state"], "preparing")
        self.assertEqual(link._in_use_sent[1], 12)
        self.assertEqual(link._native_exit.mask(), 8)

    def test_split_start_response_and_fresh_unload_report_never_repeat_start(self):
        wire_module = importlib.import_module("batchprod.native_unload_wire")
        fixture_path = BUNDLE_TESTS / "test_native_unload_wire.py"
        wire_spec = importlib.util.spec_from_file_location("wire_fixture", fixture_path)
        wire_fixture = importlib.util.module_from_spec(wire_spec)
        with unittest.mock.patch.object(sys, "path", sys.path + [str(ROOT / "bundles/multiace-190")]):
            wire_spec.loader.exec_module(wire_fixture)
        for proof in ("response", "matching", "other_seq", "other_mode", "stale"):
            with self.subTest(proof=proof):
                f = wire_fixture.NativeUnloadWireTest()
                f.setUp()
                op = importlib.import_module("batchprod.native_eject_contract").Operation(**vars(f.op))
                wire = wire_module.NativeUnloadWire(f.link, op, f.guard, f.pack_block)
                reports = iter([(None,1), ({"lane":2,"accepted":1},None)])
                def wait(*args):
                    if proof == "response":
                        return next(reports)
                    f.link._feed = (12.0 if proof == "stale" else 12.15,
                                    {"mode":[0,0,2 if proof=="other_mode" else 3,0],
                                     "seq":[0,0,18 if proof=="other_seq" else 17,0]})
                    return None, 1
                f.link._wait.side_effect = wait
                result = wire.start(f.a, f.b, **f.kw)
                f.link._raw.write.assert_called_once()
                if proof in ("response", "matching"):
                    self.assertEqual(result, "started")
                    f.link._send.assert_not_called()
                else:
                    self.assertEqual(result, "unconfirmed")
                    f.link._send.assert_called_once_with("ace2k_feed_stop", lane=2)

    def test_released_native_route_requires_original_staged_owner_and_empty_head(self):
        self.missing_loaded_route()
        host = importlib.import_module("batchprod.host_native_exit")
        controller = host.HostNativeExit(self.device, Path(self.tmp.name) / "journal.json")
        self.addCleanup(controller.owner.close)
        self.device.printer.lookup_object = lambda *args: types.SimpleNamespace(state="standby")
        proof = host.ReleasedHeadProof(1, 3, "uid:unit1", "usb1", self.device._serials[1], 10, 20, 10.)
        self.device._bg_staged[3] = (1, 3)
        self.device._bg_staged_uid[3] = proof.uid
        self.assertFalse(controller._exit_route(proof))
        self.sensors[3] = False
        self.device._head_source[3] = None
        self.assertTrue(controller._exit_route(proof))
        with self.assertRaises(ValueError):
            controller.begin_parked(proof, 60000)
        self.device._serials[1] = object()
        self.assertFalse(controller._exit_route(proof))

    def test_same_failed_load_retry_without_erasing_mapping(self):
        task = self.make_recovery()
        self.device._head_source[0] = {"ace_index": 0, "slot": 0, "load_failed": True}
        self.device._serials[0] = object()
        self.assertTrue(self.preview("load", [self.row(0, 0)])["ticket"])
        self.assertFalse(self.preview("load", [self.row(1, 0)])["ticket"])
        self.device._unit_key = lambda unit_number: (
            "uid:new" if unit_number == 0 else "uid:unit" + str(unit_number)
        )
        self.assertFalse(
            self.preview("load", [dict(ace=0, slot=0, serial="uid:new")])["ticket"]
        )
        self.assertEqual(task.state, "recovery")

    def test_failed_head_with_calibration_only_unload_when_same_uid_and_present(self):
        self.make_recovery()
        self.device._head_source[0] = {"ace_index": 0, "slot": 0, "load_failed": True}
        self.sensors[0] = True
        preview_result = self.preview("unload", [self.row(0, 0)])
        self.assertTrue(preview_result["ticket"])
        self.runtime._park_store().forget("uid:unit0", 0)
        self.assertFalse(self.preview("unload", [self.row(0, 0)])["ticket"])

    def test_boot_restores_the_route_without_requiring_a_previous_batch_task(self):
        device = self.device
        device.VARS_ACE_HEAD_SOURCE = 'ace__head_source'
        device.VARS_UNIT_KEYS = 'ace__unit_keys'
        device.save_variables = types.SimpleNamespace(allVariables={
            device.VARS_ACE_HEAD_SOURCE: {
                '0': dict(ace_index=0, slot=0, load_failed=True),
                '1': dict(ace_index=1, slot=1),
            },
            device.VARS_UNIT_KEYS: {'0': 'uid:unit0'},
        })
        device._reconcile_filament_feed_init = Mock()
        ace.MultiAce._restore_head_source(device)
        self.assertTrue(device._head_source[0]['load_pending'])
        self.assertEqual(device._head_source[1], dict(ace_index=1, slot=1))
        self.assertTrue(self.preview('load', [self.row(0, 0)])['ticket'])
        self.assertFalse(self.preview('load', [self.row(1, 0)])['ticket'])
        device._unit_key = lambda unit: 'uid:replacement'
        self.assertFalse(self.preview('load', [dict(ace=0, slot=0, serial='uid:replacement')])['ticket'])

        device.save_variable = Mock()
        device._head_source[1]['load_pending'] = True
        ace.MultiAce._save_head_source(device)
        saved = device.save_variable.call_args.args[1]
        self.assertNotIn('load_failed', saved['0'])
        self.assertTrue(saved['0']['load_pending'])
        self.assertTrue(saved['1']['load_pending'])
        self.assertTrue(device._head_source[1]['load_pending'])

    def test_first_empty_status_only_clears_a_matching_unverified_source(self):
        device = self.device
        device._swap_in_progress = False
        device._reconnecting_per_ace = {}
        device._loading_heads = set()
        device._feed_op_running = lambda head: False
        device._head_filament_present = lambda sensor, head: self.sensors[head]
        device.printer.lookup_object = lambda name, default=None: (
            None if name == 'ace_bg_swap' else object())
        self.sensors[0] = self.sensors[1] = False
        source = dict(ace_index=0, slot=0, load_pending=True, route_uid='uid:unit0')
        device._head_source[0] = source
        device._head_source[1] = dict(ace_index=0, slot=0)
        device._save_head_source = Mock()
        device._t = lambda key, **values: key
        device._disp = lambda number: number + 1
        device.log_always = Mock()
        device._bg_staged[0] = (0, 0)
        ace.MultiAce._clear_sources_on_slot_empty(device, 0, 0, pending_only=True)
        self.assertEqual(device._head_source[0], source)
        device._bg_staged.clear()

        ace.MultiAce._clear_sources_on_slot_empty(device, 0, 0, pending_only=True)
        self.assertIsNone(device._head_source[0])
        self.assertEqual(device._head_source[1], dict(ace_index=0, slot=0))
        device._save_head_source.assert_called_once()

    def test_reconnecting_ace_ignores_parked_retract_and_restores_source(self):
        device = self.device
        parked = {'uid:unit0': {
            'retract_pending': {'0': {'len': 900, 'head': 0}},
            'head_source': {'0': {'slot': 0, 'load_failed': True}},
        }}
        pending = {}
        device._unit_state_stores = lambda: [
            ('retract_pending', pending, None), ('head_source', device._head_source, None)]
        device._unit_state_join = ace.MultiAce._unit_state_join

        ace.MultiAce._unit_state_unpark(device, 'uid:unit0', 0, parked)
        self.assertEqual(pending, {})
        self.assertEqual(parked, {})
        self.assertTrue(device._head_source[0]['load_pending'])
        self.assertEqual(device._head_source[0]['route_uid'], 'uid:unit0')

    def test_staged_reference_survives_failed_retry(self):
        self.device._gate_status_per_ace = {0: [1] * 4}
        selection = self.runtime.head_attempt(0, 0)
        self.runtime.remember_transport_park(0, selection)
        self.device._bg_staged[0] = (0, 0)
        self.sensors[0] = True
        self.assertTrue(self.preview("load", [self.row(0, 0)])["ticket"])
        self.assertIs(self.runtime.take_staged_park(0, 0, 0), selection)
        self.assertIs(self.runtime.take_staged_park(0, 0, 0), selection)

    def test_partial_staged_source_and_sensor_matrix(self):
        self.device._gate_status_per_ace = {0: [1] * 4, 1: [1] * 4}
        selection = self.runtime.head_attempt(0, 0)
        self.runtime.remember_transport_park(0, selection)
        self.device._bg_staged[0] = (0, 0)
        for detected, expected in (
            (False, True),
            (True, True),
            (None, False),
            (1, False),
        ):
            self.sensors[0] = detected
            self.assertEqual(
                bool(self.preview("load", [self.row(0, 0)])["ticket"]), expected
            )
        self.sensors[0] = False
        self.assertFalse(self.preview("load", [self.row(1, 0)])["ticket"])
        self.device._unit_key = lambda unit_index: (
            "uid:replacement" if unit_index == 0 else "uid:unit" + str(unit_index)
        )
        self.assertFalse(
            self.preview("load", [dict(ace=0, slot=0, serial="uid:replacement")])[
                "ticket"
            ]
        )

    def test_partial_staged_without_anchor_uses_live_staged_identity(self):
        # The recorded identity may exist even when sampling the park anchor failed.
        self.device._bg_staged[0] = (0, 0)
        self.device._bg_staged_identity[0] = ("uid:unit0", self.device._serials[0])
        self.sensors[0] = False

        preview_result = self.preview("load", [self.row(0, 0)])

        self.assertTrue(preview_result["ticket"])
        self.assertIsNone(self.runtime.take_staged_park(0, 0, 0))

    def test_partial_staged_without_identity_or_after_reconnect_is_rejected(self):
        self.device._bg_staged[0] = (0, 0)
        self.sensors[0] = False
        no_identity = self.preview("load", [self.row(0, 0)])

        self.device._bg_staged_identity[0] = ("uid:unit0", self.device._serials[0])
        self.device._serials[0] = object()
        after_reconnect = self.preview("load", [self.row(0, 0)])

        self.assertFalse(no_identity["ticket"])
        self.assertFalse(after_reconnect["ticket"])

    def test_partial_staged_with_replacement_uid_is_rejected(self):
        self.device._bg_staged[0] = (0, 0)
        self.device._bg_staged_identity[0] = ("uid:unit0", self.device._serials[0])
        self.device._unit_key = lambda unit: "uid:replacement"
        self.sensors[0] = False

        preview_result = self.preview(
            "load", [dict(ace=0, slot=0, serial="uid:replacement")]
        )

        self.assertFalse(preview_result["ticket"])

    def test_conflicting_staged_and_failed_source_rejected(self):
        self.make_recovery()
        self.device._head_source[0] = {"ace_index": 0, "slot": 0, "load_failed": True}
        self.device._bg_staged[0] = (1, 0)
        self.assertFalse(self.preview("load", [self.row(0, 0)])["ticket"])

    def test_conflicting_head_source_and_staged_block_unload_and_direct_plan(self):
        self.device._head_source[0] = {"ace_index": 0, "slot": 0}
        self.device._bg_staged[0] = (1, 0)
        self.sensors[0] = True

        unload = self.preview("unload", [self.row(0, 0)])
        eject = self.preview("eject", [self.row(0, 0)])

        self.assertFalse(unload["ticket"])
        self.assertIn("conflicts", unload["slots"][0]["detail"])
        self.assertFalse(eject["ticket"])
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.runtime.head_park_plan(0, 0, 0, 0)

    def test_conflict_on_one_head_does_not_block_another_head(self):
        self.device._head_source[0] = {"ace_index": 0, "slot": 0}
        self.device._bg_staged[0] = (1, 0)
        self.device._head_source[1] = {"ace_index": 2, "slot": 1}
        self.sensors[0] = True
        self.sensors[1] = True

        preview_result = self.preview("unload", [self.row(2, 1)])
        plan, length = self.runtime.head_park_plan(1, 2, 1, 0)

        self.assertTrue(preview_result["ticket"])
        self.assertEqual((plan.ace, plan.slot, length), (2, 1, 0))

    def test_matching_head_source_and_staged_allow_same_route_unload(self):
        self.device._head_source[0] = {"ace_index": 0, "slot": 0}
        self.device._bg_staged[0] = (0, 0)
        self.sensors[0] = True

        preview_result = self.preview("unload", [self.row(0, 0)])
        plan, length = self.runtime.head_park_plan(0, 0, 0, 0)

        self.assertTrue(preview_result["ticket"])
        self.assertEqual((plan.ace, plan.slot, length), (0, 0, 1234))

    def test_failed_source_ignores_old_loaded_park_anchor(self):
        self.device._gate_status_per_ace = {0: [1] * 4}
        self.make_recovery()
        self.sensors[0] = True
        self.device._head_source[0] = {"ace_index": 0, "slot": 0, "load_failed": True}
        selection = replace(
            self.runtime.head_attempt(0, 0),
            route="encoder_unload",
            anchor=(0, 0),
            flow_start_encoder=100,
        )
        self.runtime._loaded_park[0] = selection
        plan, length = self.runtime.head_park_plan(0, 0, 0, 0)
        self.assertEqual((plan.route, length), ("head_unload", 1234))

    def test_unknown_source_never_native_exits_under_head_recovery(self):
        self.make_recovery()
        self.assertFalse(self.preview("eject", [self.row(0, 0)])["ticket"])

    def test_inlet_either_requires_real_boolean_and_stationary_fresh_sample(self):
        def response(present, state="ready", stamp=10.0):
            return {
                "code": 0,
                "result": dict(
                    index=0,
                    state=state,
                    present=present,
                    encoder=10,
                    motor=30,
                    stamp=[stamp] * 4,
                ),
            }

        for value in (True, False):
            self.assertEqual(self.runtime._sample(response(value), 0, None), (10, 30))
        self.assertEqual(
            self.runtime._fresh_park_sample(
                self.runtime.head_attempt(0, 0), 9, present=None
            ),
            (10, 30),
        )
        for value in (None, 0, 1, "true"):
            with self.assertRaises(ValueError):
                self.runtime._sample(response(value), 0, None)
        with self.assertRaises(ValueError):
            self.runtime._sample(response(True, "moving"), 0, None)
        with self.assertRaises(ValueError):
            self.runtime._sample(response(True, stamp=0), 0, None)

    def test_reconnected_success_clears_only_head_claims(self):
        task = self.make_recovery()
        native_task = batch_runtime.Task(
            "native", "b", "eject", task.selection, state="recovery", token="native"
        )
        self.runtime.tasks[native_task.id] = native_task
        self.device._serials[0] = object()
        attempt = self.runtime.head_attempt(0, 0)
        self.device._last_load_ok = True
        self.sensors[0] = True
        self.device._head_source[0] = {"ace_index": 0, "slot": 0}
        self.runtime.record_load_park(0, None, attempt)
        self.assertEqual((task.state, native_task.state), ("failed", "recovery"))

    def test_reconnected_during_operation_cannot_clear(self):
        task = self.make_recovery()
        attempt = self.runtime.head_attempt(0, 0)
        self.device._serials[0] = object()
        self.device._last_load_ok = True
        self.sensors[0] = True
        self.device._head_source[0] = {"ace_index": 0, "slot": 0}
        self.runtime.record_load_park(0, None, attempt)
        self.assertEqual(task.state, "recovery")

    def test_same_uid_retry_completes_and_settles_old_without_erasing_source(self):
        task = self.make_recovery()
        self.device._head_source[0] = {"ace_index": 0, "slot": 0, "load_failed": True}
        self.device._serials[0] = object()
        batch = self.start(self.preview("load", [self.row(0, 0)]))
        self.runtime.tick(10)

        def succeed(_):
            attempt = self.runtime.head_attempt(0, 0)
            self.device._last_load_ok = True
            self.sensors[0] = True
            self.device._head_source[0]["load_failed"] = False
            self.runtime.record_load_park(0, None, attempt)

        self.device.gcode.run_script_from_command.side_effect = succeed
        self.reactor.callbacks.pop(0)(10)
        self.assertEqual(task.state, "failed")
        self.assertEqual(self.runtime.tasks[batch["tasks"][0]].state, "complete")
        self.assertEqual(self.device._head_source[0]["ace_index"], 0)

    def test_wrong_uid_and_native_claim_are_never_cleared(self):
        task = self.make_recovery(uid="uid:old")
        selection = batch_runtime.Selection(
            0, 0, "uid:unit0", "usb0", self.device._serials[0], "head_unload"
        )
        native_task = batch_runtime.Task(
            "native", "b", "eject", selection, state="recovery", token="token"
        )
        self.runtime.tasks[native_task.id] = native_task
        self.runtime.clear_head_recovery(0, 0, 0, "uid:unit0")
        self.assertEqual(task.state, "recovery")
        self.assertEqual(native_task.state, "recovery")

    def test_unload_changed_connection_does_not_settle(self):
        task = self.make_recovery("unload", "head_unload")
        selection = self.runtime.head_attempt(0, 0)
        self.device._serials[0] = object()
        self.device._last_unload_ok = True
        self.runtime.record_head_unload(0, selection)
        self.assertEqual(task.state, "recovery")

    def test_unload_success_clears_only_matching_head_phase(self):
        task = self.make_recovery("eject", "head_unload")
        selection = self.runtime.head_attempt(0, 0)
        self.device._last_unload_ok = True
        self.runtime.record_head_unload(0, selection)
        self.assertEqual(task.state, "failed")

    def test_old_preview_ticket_cannot_start_after_reconnect(self):
        preview_result = self.preview("load", [self.row(0, 0)])
        self.device._serials[0] = object()
        with self.assertRaises(ValueError):
            self.start(preview_result)
        self.assertEqual(self.runtime.tasks, {})

    def test_real_manual_load_refusal_maps_rejected(self):
        batch = self.start(self.preview("load", [self.row(0, 0)]))
        self.runtime.tick(10)
        machine = types.SimpleNamespace(
            printer=types.SimpleNamespace(
                lookup_object=lambda *args: types.SimpleNamespace(
                    get_status=lambda: {"main_state": "MANUAL_LOAD"}
                )
            ),
            _material_batch=self.runtime,
            _disp=lambda unit_number: unit_number,
            _t=lambda *args, **kwargs: "manual load",
            _ace_error=lambda command, msg, **kwargs: RuntimeError(msg),
        )
        self.device.gcode.run_script_from_command.side_effect = (
            lambda _: ace.MultiAce._refuse_during_manual_load(
                machine, GcodeRequest(), 0
            )
        )
        self.reactor.callbacks.pop(0)(10)
        self.assertEqual(self.runtime.tasks[batch["tasks"][0]].state, "rejected")

    def test_real_empty_gate_refusal_maps_rejected(self):
        batch = self.start(self.preview("load", [self.row(0, 0)]))
        self.runtime.tick(10)
        machine = types.SimpleNamespace(
            _material_batch=self.runtime,
            _ace_mode="multi",
            _active_device_index=0,
            _head_source={0: None},
            _bg_staged={},
            _gate_status_per_ace={0: [ace.GATE_EMPTY, 1, 1, 1]},
            gate_status=[1] * 4,
            _ace_devices=["usb0"],
            _swap_in_progress=False,
            head_uses_ace=lambda head: True,
            _offline_head_route=lambda head: None,
            _calibration_route_occupied=lambda: None,
            _wait_bg_op=lambda *args: None,
            _ensure_ace_available=lambda unit_index: True,
            _head_is_loaded=lambda head: False,
            _disp=lambda unit_number: unit_number,
            _t=lambda *args, **kwargs: "target empty",
            _ace_error=lambda command, msg, **kwargs: RuntimeError(msg),
            log_always=lambda *args: None,
            printer=types.SimpleNamespace(lookup_object=lambda *args: None),
        )
        machine._refuse_during_manual_load = (
            lambda command, head: ace.MultiAce._refuse_during_manual_load(
                machine, command, head
            )
        )
        self.device.gcode.run_script_from_command.side_effect = (
            lambda _: ace.MultiAce._cmd_ACE_LOAD_HEAD_body(machine, GcodeRequest())
        )
        self.reactor.callbacks.pop(0)(10)
        task = self.runtime.tasks[batch["tasks"][0]]
        self.assertEqual((task.state, task.detail), ("rejected", "target empty"))

    def command_machine(self):
        machine = types.SimpleNamespace(
            _material_batch=self.runtime,
            _ace_mode="multi",
            _active_device_index=0,
            _head_source=self.device._head_source,
            _bg_staged=self.device._bg_staged,
            _gate_status_per_ace={0: [1] * 4},
            gate_status=[1] * 4,
            _ace_devices=["usb0", "usb1"],
            _swap_in_progress=False,
            head_uses_ace=lambda head: True,
            _offline_head_route=lambda head: None,
            _calibration_route_occupied=lambda: None,
            _wait_bg_op=lambda *args: None,
            _ensure_ace_available=lambda unit: True,
            _is_actively_printing=lambda: False,
            _head_is_loaded=lambda head: False,
            _disp=lambda number: number,
            _t=lambda *args, **kwargs: "message",
            _ace_error=lambda command, message, **kwargs: RuntimeError(message),
            _mmu_missing_stop=lambda *args: (_ for _ in ()).throw(
                RuntimeError("switch failed")
            ),
            _finish_interrupted_retract=lambda *args: None,
            log_always=lambda *args: None,
            printer=types.SimpleNamespace(lookup_object=lambda *args: None),
        )
        machine._refuse_during_manual_load = (
            lambda command, head: ace.MultiAce._refuse_during_manual_load(
                machine, command, head
            )
        )
        return machine

    def test_real_load_ensure_and_first_switch_failure_are_rejected(self):
        for failure in ("ensure", "first_switch"):
            with self.subTest(failure=failure):
                self.setUp()
                machine = self.command_machine()
                if failure == "ensure":
                    machine._ensure_ace_available = lambda unit: False
                else:
                    machine._active_device_index = 1
                    machine._switch_ace_for_head_target = lambda unit: False
                batch = self.start(self.preview("load", [self.row(0, 0)]))
                self.runtime.tick(10)
                self.device.gcode.run_script_from_command.side_effect = (
                    lambda _: ace.MultiAce._cmd_ACE_LOAD_HEAD_body(
                        machine, GcodeRequest()
                    )
                )

                self.reactor.callbacks.pop(0)(10)

                self.assertEqual(
                    self.runtime.tasks[batch["tasks"][0]].state, "rejected"
                )

    def test_real_second_switch_failure_after_head_change_stays_recovery(self):
        machine = self.command_machine()
        machine._active_device_index = 1
        machine._switch_ace_for_head_target = Mock(side_effect=[True, False])
        machine.toolhead = types.SimpleNamespace(
            get_extruder=lambda: types.SimpleNamespace(get_name=lambda: "extruder1"),
            wait_moves=lambda: None,
        )
        machine.gcode = types.SimpleNamespace(run_script_from_command=Mock())
        batch = self.start(self.preview("load", [self.row(0, 0)]))
        self.runtime.tick(10)
        self.device.gcode.run_script_from_command.side_effect = (
            lambda _: ace.MultiAce._cmd_ACE_LOAD_HEAD_body(machine, GcodeRequest())
        )

        self.reactor.callbacks.pop(0)(10)

        self.assertEqual(self.runtime.tasks[batch["tasks"][0]].state, "recovery")
        machine.gcode.run_script_from_command.assert_called_once_with("T0 A0")

    def test_explicit_missing_target_gate_ignores_other_unit_flat_empty(self):
        machine = self.command_machine()
        machine._gate_status_per_ace = {}
        machine.gate_status = [ace.GATE_EMPTY] * 4
        machine.toolhead = types.SimpleNamespace(
            get_extruder=Mock(side_effect=RuntimeError("reached downstream selection"))
        )
        batch = self.start(self.preview("load", [self.row(0, 0)]))
        self.runtime.tick(10)
        self.device.gcode.run_script_from_command.side_effect = (
            lambda _: ace.MultiAce._cmd_ACE_LOAD_HEAD_body(machine, GcodeRequest())
        )

        self.reactor.callbacks.pop(0)(10)

        task = self.runtime.tasks[batch["tasks"][0]]
        self.assertEqual(
            (task.state, task.detail), ("recovery", "reached downstream selection")
        )
        machine.toolhead.get_extruder.assert_called_once()

    def test_implicit_missing_gate_keeps_existing_flat_gate_behavior(self):
        class ImplicitTarget(GcodeRequest):
            def get(self, key, default=None):
                if key in ("ACE", "SLOT"):
                    return None
                return super().get(key, default)

        machine = self.command_machine()
        machine._gate_status_per_ace = {}
        machine.gate_status = [ace.GATE_EMPTY] * 4
        machine.toolhead = types.SimpleNamespace(get_extruder=Mock())

        ace.MultiAce._cmd_ACE_LOAD_HEAD_body(machine, ImplicitTarget())

        self.assertIs(machine._last_load_ok, False)
        machine.toolhead.get_extruder.assert_not_called()

    def test_real_unload_first_switch_failure_is_rejected(self):
        self.device._head_source[0] = {"ace_index": 0, "slot": 0}
        self.sensors[0] = True
        machine = self.command_machine()
        machine._active_device_index = 1
        machine._switch_ace_for_head_target = lambda unit: False
        machine._manual_op_in_running_print = lambda *args: False
        machine._head_is_loaded = lambda head: True
        batch = self.start(self.preview("unload", [self.row(0, 0)]))
        self.runtime.tick(10)
        self.device.gcode.run_script_from_command.side_effect = (
            lambda _: ace.MultiAce._cmd_ACE_UNLOAD_HEAD_body(machine, GcodeRequest())
        )

        self.reactor.callbacks.pop(0)(10)

        task = self.runtime.tasks[batch["tasks"][0]]
        self.assertEqual((task.state, task.detail), ("rejected", "switch failed"))

    def test_post_dispatch_error_remains_recovery(self):
        batch = self.start(self.preview("load", [self.row(0, 0)]))
        self.runtime.tick(10)
        self.device.gcode.run_script_from_command.side_effect = RuntimeError(
            "motion failed"
        )
        self.reactor.callbacks.pop(0)(10)
        self.assertEqual(self.runtime.tasks[batch["tasks"][0]].state, "recovery")


if __name__ == "__main__":
    unittest.main()
