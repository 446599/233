"""Exercise behavior at the upstream and 233 integration boundaries."""
import ast
import logging
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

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
