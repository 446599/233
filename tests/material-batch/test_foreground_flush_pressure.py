"""Physical E bookkeeping for the inline swap and the stock first-use prime."""
import importlib
import sys
import types
import unittest
from unittest.mock import patch

from test_first_use_prime import Request
from test_recovery_admission import ace

with patch.dict(sys.modules, {'batchprod.pulse_counter': types.ModuleType('pulse_counter')}):
    feed = importlib.import_module('batchprod.filament_feed_ace')


class ForegroundPressureTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.
        self.temp = self.target = 215.
        self.xyz = [42., 322., 15.]
        self.move = types.SimpleNamespace(extrude_factor=1.)
        self.heater = types.SimpleNamespace(
            can_extrude=True, min_extrude_temp=170.,
            get_temp=lambda _: (self.temp, self.target))
        self.ext = types.SimpleNamespace(extruder_index=1, last_position=112.5, printing_e_pos=0.,
                                         get_heater=lambda: self.heater)
        self.tool = types.SimpleNamespace(get_extruder=lambda: self.ext,
                                          get_position=lambda: self.xyz,
                                          get_status=lambda _: {'homed_axes': 'xyz'})
        self.exclusion = types.SimpleNamespace(excluded_objects=[],
                                               get_status=lambda: {'in_excluded_region': False})
        self.vsd = types.SimpleNamespace(is_cmd_from_sd=lambda: True, current_file=object())
        self.printer = types.SimpleNamespace(lookup_object={
            'gcode_move': self.move, 'extruder1': self.ext, 'exclude_object': self.exclusion,
            'virtual_sdcard': self.vsd, 'print_stats': types.SimpleNamespace(state='printing')}.get)
        self.m = object.__new__(ace.MultiAce)
        self.m.printer = self.printer
        self.m.toolhead = self.tool
        self.m.reactor = types.SimpleNamespace(monotonic=lambda: self.now)
        self.m._unit_key = lambda _: 'uid:unit'
        self.m._serials = {2: object()}
        self.m._connected_per_ace = {2: True}
        self.m._head_sensor_present = lambda _: True
        self.m._flow_calib_deferred = {}
        self.f = object.__new__(feed.FilamentFeed)
        self.f.toolhead = self.tool
        self.f.printer = self.printer
        self.f.ace = self.m
        self.req = Request(ACE_FIRST_USE_NET=0)

    def flushed(self, retract=0., advance=41., upswing=0.):
        start = self.f._begin_flush_measurement(1, 2, 3, upswing, tuple(self.xyz[:2]))
        self.ext.last_position += advance - retract
        self.ext.printing_e_pos = min(0., self.ext.printing_e_pos + advance) - retract
        self.target = 0.  # Both paths ultimately turn the heater off.
        self.now += 12.
        return self.f._finish_flush_measurement(start, 41.)

    def tail(self, proof, req=None):
        return self.m._first_use_tail_retract(req or self.req, 1, 2, 3, proof, self.move)

    def test_original_hot_flush_and_relative_travel_recover_the_stock_pressure(self):
        for retract in (0., 0.5, 0.8, 1.5):
            with self.subTest(retract=retract):
                self.target = 215.
                proof = self.flushed(retract)
                self.assertAlmostEqual(proof.retract, retract)
                self.assertIsNone(self.tail(proof))  # M109 has not restored heat.
                self.target = 215.
                tail = self.tail(proof)
                self.assertAlmostEqual(tail, 0.5 - retract)
                # Orca: E-1.5 before travel, then E1.5 immediately before object.
                self.assertAlmostEqual(retract + tail + 1.5 - 1.5, 0.5)

    def test_stale_unmeasured_turbulent_or_incomplete_flush_keeps_stock(self):
        self.assertIsNone(self.flushed(upswing=4000.))
        self.target = 215.
        self.assertIsNone(self.flushed(advance=20.))
        # Stops 1 mm early, a net displacement that looks exactly like a
        # valid full purge followed by a 1 mm retract. The print E retains
        # its own peak at zero, showing no such retract actually occurred.
        self.target = 215.
        self.assertIsNone(self.flushed(advance=40.))
        self.target = 215.
        proof = self.flushed()
        self.target = 215.
        self.now += 36.
        self.assertIsNone(self.tail(proof))

    def test_no_extra_advance_away_from_chute_or_after_unexpected_motion(self):
        proof = self.flushed(0.8)
        self.target = 215.
        self.xyz[1] = 250.  # ACE_LEAN_FLUSH independently parks here.
        self.assertIsNone(self.tail(proof))
        self.xyz[1] = 322.
        self.ext.last_position += 0.4
        self.assertIsNone(self.tail(proof))
        self.ext.last_position = proof.end_e
        self.tool.get_status = lambda _: {'homed_axes': 'xy'}
        self.assertIsNone(self.tail(proof))

    def test_configuration_reconnect_or_macro_disagreement_preserves_stock(self):
        proof = self.flushed()
        self.target = 215.
        self.assertIsNone(self.tail(proof, Request()))
        self.assertIsNone(self.tail(proof, Request(ACE_FIRST_USE_NET=1.5)))
        self.assertIsNone(self.tail(proof._replace(route=(1, 3, 3))))
        self.exclusion.excluded_objects = ['part']
        self.assertIsNone(self.tail(proof))
        self.exclusion.excluded_objects = []
        self.m._flow_calib_deferred = {1: 'T=1'}
        self.assertIsNone(self.tail(proof, Request(INITIAL=1, ACE_FIRST_USE_NET=0)))
        self.move.extrude_factor = 1.1
        self.assertIsNone(self.tail(proof))
        self.move.extrude_factor = 1.
        self.m._serials[2] = object()
        self.assertIsNone(self.tail(proof))

    def test_changed_flow_factor_or_unavailable_encoder_position_is_optional(self):
        start = self.f._begin_flush_measurement(1, 2, 3, 0., tuple(self.xyz[:2]))
        self.move.extrude_factor = 0.93
        self.assertIsNone(self.f._finish_flush_measurement(start, 41.))
        self.assertIsNone(self.f._begin_flush_measurement(1, 2, 3, 0., tuple(self.xyz[:2])))
        self.move.extrude_factor = 1.
        del self.ext.last_position
        self.assertIsNone(self.f._begin_flush_measurement(1, 2, 3, 0., tuple(self.xyz[:2])))

    def test_optional_telemetry_exception_does_not_fail_a_working_load(self):
        start = self.f._begin_flush_measurement(1, 2, 3, 0., tuple(self.xyz[:2]))
        self.tool.get_extruder = lambda: (_ for _ in ()).throw(RuntimeError('disconnected observer'))
        self.assertIsNone(self.f._finish_flush_measurement(start, 41.))
        self.assertIsNone(self.f._begin_flush_measurement(1, 2, 3, 0., tuple(self.xyz[:2])))


if __name__ == '__main__':
    unittest.main()
