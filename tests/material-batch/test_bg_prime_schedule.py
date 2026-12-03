import bisect
import importlib.util
from contextlib import nullcontext
import math
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


EXTRAS = Path(__file__).resolve().parents[2] / "providers/multiACE-1.94/klipper/extras"
package = types.ModuleType("bg_prime_test")
package.__path__ = [str(EXTRAS)]
package.force_move = types.ModuleType("force_move")
spec = importlib.util.spec_from_file_location(
    "bg_prime_test.ace_bg_swap", EXTRAS / "ace_bg_swap.py"
)
bg = importlib.util.module_from_spec(spec)
serial = types.ModuleType("serial")
serial.SerialException = OSError
with patch.dict(sys.modules, {package.__name__: package, "serial": serial,
                              "chelper": types.ModuleType("chelper")}):
    spec.loader.exec_module(bg)
    provider = importlib.import_module("bg_prime_test.ace")


class Clock:
    def __init__(self):
        self.now = 0.
        self.on_pause = lambda t: None

    def monotonic(self):
        return self.now

    def pause(self, until):
        self.now = until
        self.on_pause(until)


class Toolhead:
    def __init__(self, clock, buffer):
        self.clock = clock
        self.buffer = buffer
        self.active = object()
        self.mcu = types.SimpleNamespace(estimated_print_time=lambda t: t)

    @property
    def print_time(self):
        return self.clock.now + self.buffer(self.clock.now)

    @property
    def step_gen_time(self):
        return self.print_time + .02

    def get_extruder(self):
        return self.active


class PrimeRun:
    def __init__(self, buffer, printing=True):
        self.clock = Clock()
        self.toolhead = Toolhead(self.clock, buffer)
        self.ext = object()
        self.check_prime = Mock()
        self.moves = []
        engine = self.engine = object.__new__(bg.AceBgSwap)
        engine.reactor = self.clock
        engine._last_end = {}
        engine._busy = {3}
        engine._deferred = []
        engine._say = Mock()
        engine.printer = types.SimpleNamespace(lookup_object=lambda key: self.toolhead,
                                               is_shutdown=lambda: False)
        engine._pick_pending = set()
        engine._abort_requested = set()
        engine._dh = lambda head: head + 1
        engine.state = {3: 'LD_PRIME'}
        engine._print_active = lambda: printing
        engine._dock_coil_sample = Mock()
        engine.queue_move = self.queue

    def queue(self, ext, distance, speed, accel):
        assert ext is self.ext
        now = self.clock.now
        horizon = self.toolhead.step_gen_time
        start = self.engine._schedule_start(self.toolhead, "extruder3")
        peak = min(speed, math.sqrt(abs(distance) * accel))
        end = start + abs(distance) / peak + peak / accel
        self.engine._last_end["extruder3"] = end
        self.moves.append((now, distance, speed, horizon, start, end))
        return start, end, False

    def run(self, target=120., speed=4., legacy=False):
        if legacy:
            # Prior schedule: one 5 mm command, polling until 350 ms before
            # its end, then generate the next move after the global horizon.
            queued = 0.
            while queued < target - 1e-6:
                if self.moves:
                    self.engine._wait_lead(self.toolhead, self.moves[-1][-1])
                distance = min(bg.BG_LOAD_PRIME_CHUNK, target - queued)
                self.queue(self.ext, distance, speed, bg.CHOREO_ACCEL)
                queued += distance
        else:
            for _ in self.engine._prime_moves(self.toolhead, self.ext, 3, target, speed, {}, self.check_prime):
                pass
        return self.moves[-1][-1] if self.moves else 0.


class LoadRun(PrimeRun):
    """Exercise the production load phases with deterministic wire and sensor IO."""
    def __init__(self):
        super().__init__(lambda now: 3.)
        engine = self.engine
        self.print_active = True
        self.ace = types.SimpleNamespace(
            _bg_staged={}, _bg_dock_coil={}, _bg_prime_deficit={},
            _serials={0: object()}, _connected_per_ace={0: True},
            _strict_staged_route=lambda unit: False, _is_empty_status=lambda st: False,
            _material_batch=Mock(), get_load_length=lambda unit, slot: 1800.,
            seat_overshoot_length=0, load_retry=0, book_spool_use=Mock())
        self.ace._material_batch.capture_load_park.return_value = None
        self.heater = types.SimpleNamespace(can_extrude=True, get_temp=lambda t: (210., 210.))
        engine._print_active = lambda: self.print_active
        engine.prime_extra = 0.
        engine.grip_length, engine.grip_speed = 12., 4.
        for name in ("_slot_status", "_say", "_heat_claim", "_set_heat", "_mark_staged",
                     "_dwell_fan", "_bg_dec_log", "_fa_on", "_fa_cache_clear",
                     "_release_heat", "_load_bookkeeping", "_gpio_diag", "_relax_buffer"):
            setattr(engine, name, Mock())
        engine._ace_send = Mock(return_value={"code": 0})
        engine._ace_feed_to_gears = Mock(return_value=("ok", (None, 0, None, None)))
        engine._cap = lambda *args: False
        engine._dock_coil_read = Mock(side_effect=OSError("no coil"))

    def load(self):
        self.engine._load_core(3, self.ace, self.toolhead, self.ext, self.heater,
                               None, 0, 3, 210., 1.2, purge=47.)


class BgPrimeScheduleTests(unittest.TestCase):
    def test_buffered_schedule_preserves_travel_speed_horizon_and_abort_distance(self):
        for speed in (1., 4., 15.):
            with self.subTest(speed=speed):
                run = PrimeRun(lambda t: 4. if t < 12 else 2.7)
                run.run(97.1, speed)
                self.assertAlmostEqual(sum(move[1] for move in run.moves), 97.1)
                self.assertTrue(run.engine._dock_coil_sample.called)
                for i, (now, distance, actual_speed, horizon, start, end) in enumerate(run.moves):
                    self.assertEqual(actual_speed, speed)
                    self.assertGreater(distance, 0.)
                    self.assertGreaterEqual(start, horizon)
                    if i:
                        self.assertGreaterEqual(start, run.moves[i - 1][-1])
                    committed = sum(m[1] for m in run.moves[:i + 1] if m[-1] > now)
                    max_distance = bg.BG_LOAD_PRIME_CHUNK + min(
                        bg.BG_LOAD_PRIME_CHUNK, bg.BG_CHAIN_LEAD * speed)
                    self.assertLessEqual(committed, max_distance + 1e-6)
        old = PrimeRun(lambda t: 3.7).run(legacy=True)
        new = PrimeRun(lambda t: 3.7).run()
        self.assertLess(new, old * .8)

    def test_idle_or_shallow_planner_uses_original_schedule_and_remainder(self):
        for buffer, printing in ((4., False), (0., True), (.3, True)):
            with self.subTest(buffer=buffer, printing=printing):
                old = PrimeRun(lambda t: buffer, printing)
                new = PrimeRun(lambda t: buffer, printing)
                old.run(16.25, legacy=True)
                new.run(16.25)
                self.assertEqual(new.moves, old.moves)
        short = PrimeRun(lambda t: 3.)
        short.run(1.2)
        self.assertEqual([m[1] for m in short.moves], [1.2])

    def test_pick_abort_and_other_head_are_distinguished(self):
        run = PrimeRun(lambda t: 4.)
        run.clock.on_pause = lambda t: run.engine._pick_pending.add(3)
        run.run()
        self.assertLessEqual(sum(m[1] for m in run.moves), 6.400001)
        self.assertLessEqual(run.clock.now, .051)

        run = PrimeRun(lambda t: 4.)
        run.clock.on_pause = lambda t: run.engine._abort_requested.add(3)
        with self.assertRaisesRegex(RuntimeError, "ABORTED"):
            run.run()
        self.assertLessEqual(sum(m[1] for m in run.moves), 6.400001)

        run = PrimeRun(lambda t: 4.)
        run.engine._pick_pending.add(2)
        run.run(17.)
        self.assertAlmostEqual(sum(m[1] for m in run.moves), 17.)

    def test_real_print_buffer_trace_replay(self):
        # 2026-11-29 concurrent-klippy.log, 14:23:42.758–14:25:20.041.
        # Elapsed wall seconds and observed foreground print-time lead. A
        # sample is held until the next observation; this is an offline replay.
        trace = [(0., 2.26), (3.269, 2.14), (6.426, 2.06), (9.489, 2.23),
                 (12.751, 2.12), (15.861, 2.09), (18.969, 2.21), (22.178, 2.15),
                 (25.336, 2.83), (29.153, 3.85), (33.992, 5.51), (40.506, 2.37),
                 (43.884, 5.12), (49.994, 3.70), (54.725, 3.70), (59.459, 3.70),
                 (64.152, 3.74), (68.882, 3.74), (73.622, 3.73), (78.356, 3.73),
                 (83.105, 3.71), (87.799, 3.75), (92.538, 3.74), (97.283, 3.72)]
        times = [t for t, _ in trace]
        def recorded(now):
            return trace[bisect.bisect_right(times, now) - 1][1]
        self.assertAlmostEqual(PrimeRun(recorded).run(legacy=True), 102.503, places=2)
        self.assertAlmostEqual(PrimeRun(recorded).run(), 72.207, places=2)

    def test_real_load_completes_before_handoff_even_with_no_coil(self):
        run = LoadRun()
        run.load()
        self.assertEqual(run.ace._bg_dock_coil, {})
        self.assertEqual(run.ace._bg_prime_deficit, {})
        self.assertAlmostEqual(sum(m[1] for m in run.moves), 12. + 47. - 1.2)
        self.assertGreaterEqual(run.clock.now, run.moves[-1][-1] + bg.MOVE_SETTLE)
        run.engine._load_bookkeeping.assert_called_once()

    def test_cancel_cold_head_and_lost_session_stop_further_purge(self):
        for event in ('cancel', 'cold', 'disconnect', 'reconnect', 'pick'):
            with self.subTest(event=event):
                run = LoadRun()
                def interrupt(t):
                    if run.engine.phase(3) != 'LD_PRIME':
                        return
                    if event == 'cancel':
                        run.print_active = False
                    elif event == 'cold':
                        run.heater.can_extrude = False
                    elif event == 'disconnect':
                        run.ace._connected_per_ace[0] = False
                    elif event == 'reconnect':
                        run.ace._serials[0] = object()
                    else:
                        run.engine._pick_pending.add(3)
                run.clock.on_pause = interrupt
                if event in ('disconnect', 'reconnect'):
                    with self.assertRaisesRegex(RuntimeError, "feeding unit disconnected"):
                        run.load()
                    run.engine._load_bookkeeping.assert_not_called()
                else:
                    run.load()
                    self.assertAlmostEqual(run.ace._bg_prime_deficit[3], 47. - 6.4)
                self.assertLessEqual(sum(m[1] for m in run.moves if m[1] > 0.), 12. + 6.40001)
                self.assertGreaterEqual(run.clock.now, run.moves[-1][-1] + bg.MOVE_SETTLE)
                self.assertEqual(any(m[1] < 0 for m in run.moves), event == 'pick')

    def test_pause_with_hot_head_continues_and_cold_paused_head_stops(self):
        for hot in (True, False):
            run = LoadRun()
            state = {'state': 'printing'}
            stats = types.SimpleNamespace(get_status=lambda t: state)
            run.engine.printer.lookup_object = lambda key, *args: (
                stats if key == 'print_stats' else run.toolhead)
            run.engine._print_active = bg.AceBgSwap._print_active.__get__(run.engine)
            def pause(t):
                if run.engine.phase(3) == 'LD_PRIME':
                    state['state'] = 'paused'
                    run.heater.can_extrude = hot
            run.clock.on_pause = pause
            run.load()
            self.assertEqual(state['state'], 'paused')
            if hot:
                self.assertFalse(run.ace._bg_prime_deficit)
            else:
                self.assertAlmostEqual(run.ace._bg_prime_deficit[3], 47. - 6.4)

    def test_decoder_error_cannot_replay_press_or_release_pending_grip(self):
        run = LoadRun()
        run.ace.seat_overshoot_length = 30
        def fail_after_press(unit, slot, press):
            press()
            raise RuntimeError("lost decoder")
        run.ace._retract_with_decoder_span = fail_after_press
        with self.assertRaisesRegex(RuntimeError, 'lost decoder'):
            run.load()
        self.assertEqual(len(run.moves), 2)
        stops = [call.args[2]['method'] for call in run.engine._ace_send.call_args_list]
        self.assertEqual(stops.count('stop_feed_filament'), 1)

        run = LoadRun()
        run.clock.on_pause = lambda t: run.engine._abort_requested.add(3)
        with self.assertRaisesRegex(RuntimeError, 'ABORTED'):
            run.load()
        self.assertEqual(len(run.moves), 1)
        self.assertGreaterEqual(run.clock.now, run.moves[0][-1] + bg.MOVE_SETTLE)

    def test_step_generation_error_preserves_queue_end_and_restores_stepper(self):
        run = PrimeRun(lambda t: 3.)
        engine, stepper = run.engine, Mock()
        ext = types.SimpleNamespace(get_name=lambda: "extruder3",
                                    extruder_stepper=types.SimpleNamespace(stepper=stepper))
        engine.trapq, engine.stepper_kinematics = object(), object()
        engine._ensure_enabled, engine.trapq_append, engine.trapq_finalize_moves = Mock(), Mock(), Mock()
        run.toolhead.note_mcu_movequeue_activity = Mock()
        stepper.generate_steps.side_effect = OSError("lost MCU")
        with patch.object(bg.force_move, 'calc_move_time', return_value=(1., .01, 1., 4.), create=True):
            with self.assertRaisesRegex(bg._ParkedMotionError, "lost MCU"):
                bg.AceBgSwap.queue_move(engine, ext, 4., 4., 300.)
        end = engine._last_end["extruder3"]
        self.assertGreater(end, run.toolhead.print_time)
        run.toolhead.note_mcu_movequeue_activity.assert_called_once_with(end)
        stepper.set_trapq.assert_called_with(stepper.set_trapq.return_value)
        stepper.set_stepper_kinematics.assert_called_with(stepper.set_stepper_kinematics.return_value)

    def test_stock_tool_pick_waits_only_for_actual_queued_steps(self):
        for condition in ('settled', 'future', 'stale_busy_flag', 'frozen', 'shutdown'):
            with self.subTest(condition=condition):
                run = PrimeRun(lambda t: 20.)
                ctl = object.__new__(provider.MultiAce)
                ctl.printer = types.SimpleNamespace(lookup_object=lambda *args: run.engine)
                ctl.reactor, ctl._disp = run.clock, lambda head: head + 1
                ctl._orig_native_t = {3: Mock()}
                ctl._print_tool_pins = {}
                ctl._object_exclusion_suspended = lambda *args: nullcontext()
                req = types.SimpleNamespace(get_command_parameters=lambda: {}, error=RuntimeError)
                if condition != 'settled':
                    run.engine._last_end['extruder3'] = 11.
                if condition == 'stale_busy_flag':
                    run.engine._busy.clear()
                if condition == 'settled':
                    run.engine._busy.clear()
                if condition == 'frozen':
                    run.toolhead.mcu.estimated_print_time = lambda t: 0.
                if condition == 'shutdown':
                    run.engine.printer.is_shutdown = lambda: True
                if condition in ('frozen', 'shutdown', 'stale_busy_flag'):
                    # Stale busy flag: the late 11 s of motion is beyond
                    # the 8 s handoff budget on the first idle-head retry.
                    with self.assertRaisesRegex(RuntimeError, 'queued background extrusion'):
                        ctl._wrap_native_tool(req, 3)
                    ctl._orig_native_t[3].assert_not_called()
                    self.assertLess(run.clock.now, 16.2)
                    run.clock.now = 12.
                    run.toolhead.mcu.estimated_print_time = lambda t: t
                    run.engine.printer.is_shutdown = lambda: False
                    run.engine._busy.clear()
                    ctl._wrap_native_tool(req, 3)
                else:
                    ctl._wrap_native_tool(req, 3)
                    if condition == 'future':
                        self.assertGreaterEqual(run.clock.now, 11. + bg.MOVE_SETTLE)
                    else:
                        self.assertEqual(run.clock.now, 0.)
                ctl._orig_native_t[3].assert_called_once_with(req)

    def test_pick_during_stock_cold_pull_drains_only_the_picked_head(self):
        run = PrimeRun(lambda t: 2.1)
        run.engine.state[3] = 'PULL'
        distance, feedrate = bg.COLD_PULL_NORMAL[0]
        _, end, _ = run.queue(run.ext, distance, feedrate / 60., bg.CHOREO_ACCEL)
        ctl = object.__new__(provider.MultiAce)
        ctl.printer = types.SimpleNamespace(lookup_object=lambda *args: run.engine)
        ctl.reactor, ctl._disp = run.clock, lambda h: h + 1
        ctl._notify_bg_pick(1)
        self.assertEqual(run.clock.now, 0.)
        self.assertTrue(ctl._notify_bg_pick(3))
        self.assertGreaterEqual(run.clock.now, end + bg.MOVE_SETTLE)
        self.assertLess(run.clock.now, end + bg.MOVE_SETTLE + 0.06)

    def test_announced_pick_allows_final_cushion_until_actual_abort_or_pick(self):
        run = PrimeRun(lambda t: 2.)
        run.engine._pick_pending.add(3)
        run.engine._check_docked(run.toolhead, run.ext, 3, allow_announced_pick=True)
        run.engine._abort_requested.add(3)
        with self.assertRaisesRegex(RuntimeError, "ABORTED"):
            run.engine._check_docked(run.toolhead, run.ext, 3, allow_announced_pick=True)
        run.toolhead.active = run.ext
        with self.assertRaisesRegex(RuntimeError, "PICKED"):
            run.engine._check_docked(run.toolhead, run.ext, 3, allow_announced_pick=True)


if __name__ == "__main__":
    unittest.main()
