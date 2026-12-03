"""A generated first-use prime can reuse the immediately preceding measured flush."""
import importlib.util
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from test_recovery_admission import ROOT, ace

spec = importlib.util.spec_from_file_location(
    'first_use_post_process', ROOT / 'providers/multiACE-1.94/tools/post_process_virtual_toolheads.py')
post = importlib.util.module_from_spec(spec)
spec.loader.exec_module(post)
from test_bg_prime_schedule import bg


class Request:
    def __init__(self, **params):
        self.params = {key: str(value) for key, value in params.items()}

    def get(self, key, default=None):
        return self.params.get(key, default)

    def get_int(self, key, default=None):
        return int(self.params[key]) if key in self.params else default

    def get_float(self, key, default=None, **limits):
        return float(self.params[key]) if key in self.params else default

    def get_command_parameters(self):
        return self.params


class FirstUseTests(unittest.TestCase):
    def setUp(self):
        self.m = object.__new__(ace.MultiAce)
        self.now = 100.
        self.target = self.actual = 215.
        self.m.reactor = SimpleNamespace(monotonic=lambda: self.now)
        self.heater = SimpleNamespace(get_temp=lambda now: (self.actual, self.target),
                                      can_extrude=True, min_extrude_temp=170)
        self.ext = SimpleNamespace(extruder_index=1, last_position=12., get_heater=lambda: self.heater)
        self.m.toolhead = SimpleNamespace(get_extruder=lambda: self.ext)
        self.vsd = SimpleNamespace(current_file=object(), file_position=30,
                                   is_cmd_from_sd=lambda: True, get_file_position=lambda: 98)
        objs = {'virtual_sdcard': self.vsd, 'extruder1': self.ext}
        self.m.printer = SimpleNamespace(lookup_object=objs.get)
        self.m._serials = {2: object()}
        self.m._connected_per_ace = {2: True}
        self.m._unit_key = lambda _: 'uid:test'
        self.m._head_source = {1: {'ace_index': 2, 'slot': 3}}
        self.m._head_sensor_present = lambda _: True
        self.m._object_exclusion_suspended = lambda _: nullcontext()
        self.m._take_bg_hold = Mock(return_value=0.)
        self.m._swap_kind_before = Mock(return_value=None)
        self.m._bg_wait_unpark = self.m._job_note_swap = Mock()
        self.m._flow_calib_deferred = {}
        self.m._flow_calibrate_replay = Mock()
        self.stock_extrude = self.m._orig_inner_preextrude = Mock()
        self.marked = Request(INDEX=1, FORCE=1, ACE_FIRST_USE=1)

        def stock_outer(gcmd):
            # Stock selects the mapped head, forwards raw params + its determined
            # temp/soft values, then records this INDEX as complete after return.
            params = {'TEMP': self.target, 'SOFT': 0, **gcmd.params}
            self.m._wrap_inner_preextrude(Request(**params))
            self.stock_finished.append(gcmd.get_int('INDEX'))
        self.stock_finished = []
        self.m._orig_preextrude = stock_outer

    def swap(self, initial=False, measured=True):
        def swap_body(gcmd):
            if measured:
                self.m._clean_swap_purge = self.m._measured_purge(1, 2, 3, retract=0.5)
        self.m._cmd_ACE_SWAP_HEAD_body = swap_body
        self.m.cmd_ACE_SWAP_HEAD(Request(HEAD=1, ACE=2, SLOT=3, INITIAL=int(initial), ACE_FIRST_USE_NET=0))
        self.vsd.file_position = self.vsd.get_file_position()

    def test_first_use_prime_completes_once_without_changing_motion_state(self):
        self.swap()
        self.m._wrap_preextrude(self.marked)
        self.stock_extrude.assert_not_called()
        self.assertEqual(self.stock_finished, [1])
        self.m._wrap_preextrude(self.marked)
        self.stock_extrude.assert_called_once()

    def test_stock_calibration_explicit_requests_and_old_files(self):
        for params in ({'FORCE': 1}, {}, {'FORCE': 1, 'TEMP': 215},
                       {'FORCE': 1, 'ACE_FIRST_USE': 1, 'LENGTH': 33}):
            with self.subTest(params=params):
                self.swap()
                self.stock_extrude.reset_mock()
                self.m._wrap_preextrude(Request(INDEX=1, **params))
                self.stock_extrude.assert_called_once()

    def test_first_use_without_swap_and_virtual_tool_keep_existing_dispatch(self):
        self.m._wrap_preextrude(self.marked)
        self.stock_extrude.assert_called_once()
        self.m._tool_primed_heads = set()
        self.m._virtual_tool_target = lambda _: {'head': 1}
        self.m.gcode = SimpleNamespace(run_script_from_command=Mock())
        self.m._disp = lambda idx: idx + 1
        self.m._wrap_preextrude(Request(INDEX=5, FORCE=1))
        self.m._wrap_preextrude(Request(INDEX=5, FORCE=1))
        self.m.gcode.run_script_from_command.assert_called_once_with(
            'SM_PRINT_PREEXTRUDE_FILAMENT INDEX=1 FORCE=1')

    def test_unknown_commands_between_tool_and_first_line_leave_legacy_retract(self):
        with tempfile.TemporaryDirectory() as directory:
            src, dst = (Path(directory) / name for name in ('src', 'dst'))
            for marker in ('CUSTOM_PRESSURE_MACRO', 'G10', 'M82'):
                src.write_text('M83\n; Change Tool 0 -> Tool 4\nT4\n'
                               'SM_PRINT_PREEXTRUDE_FILAMENT INDEX=4\n'
                               + marker + '\nG1 E1.5 F1800\nM400\nG1 X20 E.35\n')
                post.rewrite_to_file(src, dst)
                lines = dst.read_text().splitlines()
                self.assertIn('ACE_SWAP_HEAD HEAD=0 ACE=1 SLOT=0 ANTI_OOZE=1.5', lines)
                self.assertIn('SM_PRINT_PREEXTRUDE_FILAMENT INDEX=0 FORCE=1', lines)
                self.assertIn('M400', lines)
                self.assertIn('G1 X20 E.35', lines)

    def test_intervening_extrusion_after_pressure_confirmation_restores_stock_prime(self):
        self.swap()
        file_obj, offset, finished, proof = self.m._first_use_receipt
        self.m._first_use_receipt = (file_obj, offset, finished, proof._replace(end_e=20.))
        self.ext.last_position = 19.
        self.m._wrap_preextrude(self.marked)
        self.stock_extrude.assert_called_once()

    def test_missing_evidence_preserves_first_prime(self):
        self.swap(measured=False)
        self.m._wrap_preextrude(self.marked)
        self.stock_extrude.assert_called_once()

    def test_initial_load_same_temperature_only_and_calibration_still_runs(self):
        for temp, deferred, skipped in [(215, False, True), (225, False, False),
                                       (215, True, False)]:
            with self.subTest(temp=temp, deferred=deferred):
                self.stock_extrude.reset_mock()
                self.m._flow_calib_deferred = {1: 'INDEX=1'} if deferred else {}
                self.swap(initial=True)
                self.m._wrap_preextrude(Request(INDEX=1, FORCE=1, ACE_FIRST_USE=1, TEMP=temp))
                self.assertEqual(self.stock_extrude.call_count, int(not skipped))
        self.assertEqual(self.m._flow_calibrate_replay.call_count, 3)

    def test_other_head_source_connection_print_and_cold_paths_fall_back(self):
        variants = [
            lambda: setattr(self.ext, 'extruder_index', 0),
            lambda: self.m._head_source[1].update(slot=0),
            lambda: self.m._head_source[1].update(load_pending=True),
            lambda: self.m._head_source[1].update(route_uid='uid:other'),
            lambda: self.m._serials.update({2: object()}),
            lambda: self.m._connected_per_ace.update({2: False}),
            lambda: setattr(self.m, '_head_sensor_present', lambda _: False),
            lambda: setattr(self.vsd, 'file_position', 99),
            lambda: setattr(self.vsd, 'must_pause_work', True),
            lambda: setattr(self.vsd, 'current_file', object()),
            lambda: setattr(self.vsd, 'is_cmd_from_sd', lambda: False),
            lambda: setattr(self, 'target', 150),
            lambda: setattr(self, 'actual', 160),
            lambda: setattr(self, 'now', self.now + 3.),
        ]
        for fn in variants:
            with self.subTest(change=fn):
                self.setUp()
                self.swap()
                fn()
                self.m._wrap_preextrude(self.marked)
                self.stock_extrude.assert_called_once()

    def test_dock_flow_full_unsuspect_purge_on_same_route_only(self):
        engine = object.__new__(bg.AceBgSwap)
        self.m._dock_resistance = lambda *_: False
        self.m._bg_dock_coil = {}
        self.m._bg_load_unverified = {1}
        self.m.printer.lookup_object = lambda name, default=None: (
            SimpleNamespace(arrival_check=False) if name == 'ace_bg_swap' else
            self.ext if name == 'extruder1' else self.vsd)
        for length, dip, upswing, cut, valid in [
                (40, 2000, 100, False, True), (40, 20, 100, False, False),
                (38, 2000, 100, True, False), (40, 2000, 3100, False, False)]:
            with self.subTest(length=length, dip=dip, up=upswing):
                self.m._clean_swap_purge = None
                engine._dock_coil_report(self.m, {'start': 4000, 'min': 4000 - dip,
                                               'max': 4000 + upswing, 'n': 2},
                                     1, 2, 3, length, 40, 8, cut)
                self.m._arrival_check_skipped(1)
                self.assertEqual(self.m._clean_swap_purge is not None, valid)

    def test_pickup_cleaning_and_resume_share_one_chute_visit(self):
        m = self.m
        m._refuse_during_manual_load = m._wait_bg_op = Mock()
        m.swap_anti_ooze_retract = 0.5
        m.head_uses_ace = m._ensure_ace_available = lambda _: True
        m._ghost_heads = set()
        m._get_swap_temp = lambda _: 215
        self.ext.get_name = lambda: 'extruder1'
        m.gcode = SimpleNamespace(run_script_from_command=Mock())
        lookup = m.printer.lookup_object
        m.printer.lookup_object = lambda name, default=None: (
            SimpleNamespace(arrival_check=False) if name == 'ace_bg_swap' else lookup(name, default))
        m._dock_resistance = lambda *_: False
        for dock, cleaning, resume, expected in [
                (True, True, True, 'bg-arrival'), (True, True, False, 'bg-arrival'),
                (True, False, True, 'resume-wipe'), (True, False, False, None),
                (None, True, True, 'resume-wipe'), (False, True, True, None)]:
            with self.subTest(dock=dock, cleaning=cleaning, resume=resume):
                m._bg_load_unverified = {1} if dock is not None else set()
                m._bg_dock_coil = {1: dict(verdict='FLOW', primed=40., target=40.)} if dock else {}
                m._bg_pick_flow_check = Mock(return_value=None)
                m._discard_wipe = Mock()
                m._pickup_cleaning = cleaning
                m._resume_wipe_deadline = self.now + 5. if resume else 0.
                m._cmd_ACE_SWAP_HEAD_body(Request(HEAD=1, ACE=2, SLOT=3))
                if expected:
                    m._discard_wipe.assert_called_once_with(1, expected)
                else:
                    m._discard_wipe.assert_not_called()
                self.assertEqual(m._bg_pick_flow_check.call_count, int(dock is False))
                self.assertEqual(m._resume_wipe_deadline, 0.)

    def test_dock_proof_is_bound_to_its_observed_extruder_position(self):
        engine = object.__new__(bg.AceBgSwap)
        self.m._bg_dock_coil = {}
        self.m._bg_load_unverified = {1}
        self.m._dock_resistance = lambda *_: False
        lookup = self.m.printer.lookup_object
        self.m.printer.lookup_object = lambda name, default=None: (
            SimpleNamespace(arrival_check=False) if name == 'ace_bg_swap' else lookup(name, default))
        engine._dock_coil_report(self.m, dict(start=4000, min=2000, max=4010, n=3),
                                 1, 2, 3, 40, 40, 4, False, retract=0.5)
        self.m._cmd_ACE_SWAP_HEAD_body = lambda cmd: self.m._arrival_check_skipped(1)
        self.m.cmd_ACE_SWAP_HEAD(Request(HEAD=1, ACE=2, SLOT=3, ACE_FIRST_USE_NET=0))
        self.vsd.file_position = self.vsd.get_file_position()
        self.assertEqual(self.m._first_use_receipt[-1].end_e, self.ext.last_position)
        self.ext.last_position -= 2.
        self.m._wrap_preextrude(self.marked)
        self.stock_extrude.assert_called_once()

    def test_single_authored_prime_replaces_only_its_own_default(self):
        layout = {0: {'kind': 'pin', 'head': 0},
                  5: {'kind': 'ace', 'head': 1, 'ace': 1, 'slot': 1}}
        with tempfile.TemporaryDirectory() as directory:
            src, dst = (Path(directory) / f for f in ('in', 'out'))
            for target, force, intervening, expected in (
                    (5, 1, '; comment', 1), (0, 1, '', 2), (5, 0, '', 2),
                    (5, 1, 'G1 X2 E.2', 2)):
                with self.subTest(target=target, force=force, intervening=intervening):
                    src.write_text(f'M83\nT0\n; Change Tool 0 -> Tool 5\nT5\n{intervening}\n'
                                   f'SM_PRINT_PREEXTRUDE_FILAMENT INDEX={target} FORCE={force} '
                                   'TEMP=231 LENGTH=37\nG1 X5 E.125\n')
                    post.rewrite_head_mode_to_file(src, dst, layout)
                    cmds = [s for s in dst.read_text().splitlines()
                            if s.startswith('SM_PRINT_PREEXTRUDE')]
                    self.assertEqual(len(cmds), expected)
                    self.assertEqual(cmds[-1], 'SM_PRINT_PREEXTRUDE_FILAMENT INDEX=%d FORCE=%d '
                                     'TEMP=231 LENGTH=37' % (layout[target]['head'], force))

    def test_authored_prime_retains_format_and_its_selected_index(self):
        layout = {0: {'kind': 'pin', 'head': 0},
                  5: {'kind': 'ace', 'head': 1, 'ace': 1, 'slot': 1}}
        with tempfile.TemporaryDirectory() as directory:
            src, dst = (Path(directory) / f for f in ('in', 'out'))
            src.write_text('M83\nT0\n; Change Tool 0 -> Tool 5\nT5\n; custom purge\n'
                           '  sm_print_preextrude_filament FORCE=1 Length=37 index=5 ; INDEX=5\n')
            post.rewrite_head_mode_to_file(src, dst, layout)
            primes = [s for s in dst.read_text().splitlines()
                      if s.lstrip().upper().startswith('SM_PRINT_PREEXTRUDE')]
            self.assertEqual(primes, ['  sm_print_preextrude_filament FORCE=1 Length=37 INDEX=1 ; INDEX=5'])

    def test_stock_wait_after_dispatch_and_older_purge(self):
        for tail, wait, idle, skipped in [(24.4, 2.4, 0., True), (24.4, 5., 0., True),
                                           (24.4, 5., 3., False), (120., 0., 0., False)]:
            with self.subTest(tail=tail, wait=wait, idle=idle):
                self.setUp()
                # The completion handler runs after cleanup, XYZ restoration
                # and anti-ooze. The coil proof keeps the earlier purge time.
                stock = self.m._orig_preextrude
                def drain_planner(gcmd):
                    self.now += wait
                    return stock(gcmd)
                self.m._orig_preextrude = drain_planner
                def swap_body(gcmd):
                    self.m._clean_swap_purge = self.m._measured_purge(1, 2, 3, retract=0.5)
                    self.now += tail
                self.m._cmd_ACE_SWAP_HEAD_body = swap_body
                self.m.cmd_ACE_SWAP_HEAD(Request(HEAD=1, ACE=2, SLOT=3, ACE_FIRST_USE_NET=0))
                self.vsd.file_position = self.vsd.get_file_position()
                self.now += idle
                self.m._wrap_preextrude(self.marked)
                self.assertEqual(self.stock_extrude.call_count, int(not skipped))

    def test_start_block_keeps_authored_prime_after_loaded_head(self):
        with tempfile.TemporaryDirectory() as directory:
            src, dst = (Path(directory) / name for name in ('src', 'dst'))
            custom = 'SM_PRINT_PREEXTRUDE_FILAMENT INDEX=1 FORCE=1 TEMP=232 LENGTH=37'
            for heads in (None, {1}):
                for authored in (False, True):
                    src.write_text('M83\nT1\n; multiACE start tool: HEAD=1 ACE=1 SLOT=2\n'
                                   + (custom if authored else
                                      'SM_PRINT_PREEXTRUDE_FILAMENT INDEX=1') +
                                   '\n; 画起始线\n; Change Tool 0 -> Tool 1\nT1\nG1 X10 E1\n')
                    post.inject_auto_load_to_file(src, dst, only_heads=heads)
                    body = [line for line in dst.read_text().splitlines()
                            if line.startswith(('ACE_SWAP_HEAD', 'SM_PRINT_PREEXTRUDE'))]
                    self.assertTrue(any(line.startswith('ACE_SWAP_HEAD HEAD=1 ACE=1 SLOT=2 INITIAL=1')
                                        for line in body))
                    if authored:
                        self.assertEqual(body, ['ACE_SWAP_HEAD HEAD=1 ACE=1 SLOT=2 INITIAL=1', custom])
                    else:
                        self.assertIn('ACE_FIRST_USE=1', body[-1])

    def test_round_trip_travel_is_not_swap_pressure_credit(self):
        with tempfile.TemporaryDirectory() as directory:
            src, dst = (Path(directory) / name for name in ('src', 'dst'))
            # These E and XY moves occur after the two commands in the real
            # 16-slot print (lines 2891–2920). XY printing starts after repayment.
            travel = ('G90\nM104 S215 T0\nG1 E-1.5 F1800\nG1 Z1.9 F30000\n'
                      'G1 X108.398 Y121.398\nG1 Z1.4\nG1 E1.5 F1800\n'
                      'G1 F2734\nG1 X97.602 Y121.398 E.35812\n')
            for raw, expected in [(travel, 0.), (travel.replace('G1 E-1.5 F1800\n', ''), 1.5)]:
                src.write_text('M83\n; Change Tool 0 -> Tool 4\nT4\n'
                               'SM_PRINT_PREEXTRUDE_FILAMENT INDEX=4\n' + raw)
                net_refills = {}
                post._scan_post_t_unretracts(src, net_refills)
                self.assertEqual(net_refills[2], expected)
                post.rewrite_to_file(src, dst)
                text = dst.read_text()
                self.assertIn('ANTI_OOZE=1.5 ACE_FIRST_USE_NET=%s' %
                              post._fmt_anti_ooze(expected), text)
                self.assertIn(raw, text)
            src.write_text('M82\n; Change Tool 0 -> Tool 4\nT4\n'+travel)
            net_refills = {}
            post._scan_post_t_unretracts(src, net_refills)
            self.assertEqual(net_refills, {})
            post.rewrite_to_file(src, dst)
            self.assertIn('ANTI_OOZE=1.5\n', dst.read_text())
            self.assertNotIn('ACE_FIRST_USE_NET=', dst.read_text())

    def test_unknown_or_unpaid_retraction_and_soft_prime_use_stock(self):
        for actual, slicer_net, soft, skip in [
                (None, 0., 0, False), (1.5, 0., 0, False),
                (.5, 0., 0, True), (1.5, 1.5, 0, True),
                (.5, 1.5, 0, False), (.5, 0., 1, False)]:
            with self.subTest(actual=actual, credit=slicer_net, soft=soft):
                self.setUp()
                def body(gcmd):
                    self.m._clean_swap_purge = self.m._measured_purge(1, 2, 3, retract=actual)
                self.m._cmd_ACE_SWAP_HEAD_body = body
                self.m.cmd_ACE_SWAP_HEAD(Request(HEAD=1, ACE=2, SLOT=3, ACE_FIRST_USE_NET=slicer_net))
                self.vsd.file_position = self.vsd.get_file_position()
                self.m._orig_preextrude = lambda cmd: self.m._wrap_inner_preextrude(
                    Request(TEMP=self.target, SOFT=soft, **cmd.params))
                self.m._wrap_preextrude(self.marked)
                self.assertEqual(self.stock_extrude.call_count, int(not skip))

    def test_original_inner_error_propagates_and_cannot_authorize_next_prime(self):
        self.swap(measured=False)
        self.stock_extrude.side_effect = RuntimeError('heater error')
        with self.assertRaisesRegex(RuntimeError, 'heater error'):
            self.m._wrap_preextrude(self.marked)
        self.assertIsNone(self.m._stock_prime_in_flight)
        self.assertEqual(self.stock_finished, [])

    def test_real_postprocessor_marks_only_generated_prime(self):
        with tempfile.TemporaryDirectory() as directory:
            src, dst = (Path(directory) / name for name in ('src', 'dst'))
            src.write_text('M83\nT0\n; Change Tool 0 -> Tool 5\nT5\n'
                           'SM_PRINT_PREEXTRUDE_FILAMENT INDEX=5\n'
                           'SM_PRINT_PREEXTRUDE_FILAMENT INDEX=5 FORCE=1 TEMP=231 LENGTH=37\n'
                           'G1 E1.5\nG1 X5 E.125\n')
            for name in ('multi', 'head'):
                if name == 'head':
                    assignment = {0: {'kind': 'pin', 'head': 0},
                                  5: {'kind': 'ace', 'head': 1, 'ace': 1, 'slot': 1}}
                    post.rewrite_head_mode_to_file(src, dst, assignment)
                else:
                    post.rewrite_to_file(src, dst)
                lines = dst.read_text().splitlines()
                optional = lines.index('SM_PRINT_PREEXTRUDE_FILAMENT INDEX=1 FORCE=1 ACE_FIRST_USE=1')
                self.assertTrue(lines[optional-1].startswith('ACE_SWAP_HEAD HEAD=1 ACE=1 SLOT=1 '))
                self.assertIn('SM_PRINT_PREEXTRUDE_FILAMENT INDEX=1 FORCE=1 TEMP=231 LENGTH=37', lines)
                self.assertIn('G1 E1.5', lines)


if __name__ == '__main__':
    unittest.main()
