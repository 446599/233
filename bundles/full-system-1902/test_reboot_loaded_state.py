"""Offline regression tests for reboot loaded filament status recovery."""
import ast
import logging
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from compose_1923 import SOURCE


FEED_SOURCE = SOURCE / 'klipper/extras/filament_feed_ace.py'
ACE_SOURCE = SOURCE / 'klipper/extras/ace.py'


def _load_feed_namespace():
    tree = ast.parse(FEED_SOURCE.read_text())
    consts = {}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Constant)):
            name = node.targets[0].id
            if name.startswith('FEED_'):
                consts[name] = node.value.value
    cls_feed_port = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'FeedPort')
    cls_feed = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'FilamentFeed')
    methods_keep = {
        '_check_init_state_timer_handler',
        'reconcile_late_ace_init',
        '_set_channel_state',
    }
    mini_feed = ast.ClassDef(
        name='FilamentFeed',
        bases=[],
        keywords=[],
        decorator_list=[],
        body=[m for m in cls_feed.body if isinstance(m, ast.FunctionDef) and m.name in methods_keep],
    )
    mod = ast.fix_missing_locations(ast.Module(body=[cls_feed_port, mini_feed], type_ignores=[]))
    ns = {
        'logging': logging,
        'FEED_CHANNEL_NUMS': 2,
        'FEED_CHANNEL_1': 0,
        'FEED_CHANNEL_2': 1,
        'FEED_INIT_GATE_WAIT': 30.0,
        'FEED_INIT_GATE_RETRY': 1.0,
        'FEED_PORT_ADC_VAL_MODULE_EXIST': 0.9,
        'FEED_MIN_TIME': 0.1,
        'FEED_DEFAULT_CONFIG': {'auto_mode': [True, True], 'load_finish': [False, False]},
        'FEED_STA_NONE': 'none',
        'FEED_STA_INITED': 'inited',
        'FEED_STA_WAIT_INSERT': 'wait_insert',
        'FEED_STA_PRELOAD_PREPARE': 'preload_prepare',
        'FEED_STA_PRELOAD_FINISH': 'preload_finish',
        'FEED_STA_LOAD_PREPARE': 'load_prepare',
        'FEED_STA_LOAD_FINISH': 'load_finish',
        'FEED_STA_UNLOAD_FINISH': 'unload_finish',
        'FEED_STA_TEST': 'test',
    }
    ns.update({k: v for k, v in consts.items() if v is not None and k not in ns})
    exec(compile(mod, str(FEED_SOURCE), 'exec'), ns)
    return ns


def _load_ace_methods(names):
    tree = ast.parse(ACE_SOURCE.read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'MultiAce')
    body = [m for m in cls.body if isinstance(m, ast.FunctionDef) and m.name in names]
    mini = ast.ClassDef(name='MultiAce', bases=[], keywords=[], decorator_list=[], body=body)
    mod = ast.fix_missing_locations(ast.Module(body=[mini], type_ignores=[]))
    ns = {
        'logging': logging,
        'time': SimpleNamespace(monotonic=lambda: 100.0),
        'GATE_UNKNOWN': -1,
        'GATE_EMPTY': 0,
        'GATE_AVAILABLE': 1,
        'HEAL_MAX_FAILS': 3,
    }
    exec(compile(mod, str(ACE_SOURCE), 'exec'), ns)
    return ns


class _FakePin:
    def setup_adc_sample(self, *args):
        pass

    def setup_adc_callback(self, *args):
        pass


class _FakeLight:
    def __init__(self):
        self.states = []

    def get_mcu(self):
        return SimpleNamespace(estimated_print_time=lambda t: t)

    def set_light_state(self, print_time, state, *args):
        self.states.append((print_time, state))


class _FakeReactor:
    NEVER = 'never'

    def __init__(self):
        self.now = 100.0
        self.unregistered = []

    def monotonic(self):
        return self.now

    def unregister_timer(self, timer):
        self.unregistered.append(timer)


def _make_feed(ns, heads, load_finish, ace=None, startup_stay=False):
    FeedPort = ns['FeedPort']
    FilamentFeed = ns['FilamentFeed']

    printer = SimpleNamespace(
        lookup_object=lambda name, default=None: SimpleNamespace(setup_pin=lambda *a: _FakePin()),
        events=[],
        saved_configs=[],
    )
    printer.send_event = lambda *args: printer.events.append(args)
    printer.update_snapmaker_config_file = lambda path, cfg, default: (
        printer.saved_configs.append((path, dict(cfg))) or True
    )

    ff = FilamentFeed.__new__(FilamentFeed)
    ff.printer = printer
    ff.reactor = _FakeReactor()
    ff.ace = ace
    ff.filament_ch = list(heads)
    ff.config_path = '/tmp/fake_filament_feed.json'
    ff.config = {'auto_mode': [True, True], 'load_finish': list(load_finish)}
    ff.channel_state = ['inited', 'inited']
    ff.channel_action_state = ['none', 'none']
    ff.module_exist = [False, False]
    ff._last_print_time = 0.0
    ff._init_state_deadline = None
    ff._init_state_done = [False, False]
    ff._init_state_waited = [False, False]
    ff._init_waiting_late_gate = [False, False]
    ff.light = [_FakeLight(), _FakeLight()]
    ff.filament_detect = SimpleNamespace(is_startup_stay=lambda: startup_stay)
    ff._check_init_state_timer = object()
    ff._port = [FeedPort(printer, ff.reactor, 'PA0', 0.18, heads[0]),
                 FeedPort(printer, ff.reactor, 'PA1', 0.18, heads[1])]
    for port in ff._port:
        port._port_adc_value = 0.0
        port.add_ace(ace)
    return ff


def _make_ace(gate_status_per_ace=None, head_source=None, active_idx=0, mode='multi'):
    ace = SimpleNamespace(
        EXTRUDER_MAP={0: ('left', 1), 1: ('left', 0), 2: ('right', 0), 3: ('right', 1)},
        VARS_ACE_HEAD_SOURCE='ace__head_source',
        _ace_mode=mode,
        _active_device_index=active_idx,
        _gate_status_per_ace=gate_status_per_ace if gate_status_per_ace is not None else {},
        _head_source=head_source if head_source is not None else {0: None, 1: None, 2: None, 3: None},
        gate_status=[-1, -1, -1, -1],
        head_uses_ace=lambda h: True,
        head_ace_for=lambda h: h,
    )
    ace._ace_slot_for_head = lambda h: (
        int(ace._head_source[h]['slot'])
        if ace._head_source.get(h) and isinstance(ace._head_source[h].get('slot'), int)
        else h
    )
    if active_idx in ace._gate_status_per_ace:
        ace.gate_status = ace._gate_status_per_ace[active_idx]
    return ace


class RebootLoadedStateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.feed_ns = _load_feed_namespace()
        cls.ace_ns = _load_ace_methods([
            '_reconcile_filament_feed_init',
            '_restore_head_source',
            '_make_heartbeat_tick_for',
        ])

    def test_gate_arrives_within_30s_restores_load_finish(self):
        ace = _make_ace(
            gate_status_per_ace={0: [-1, -1, -1, -1]},
            head_source={0: {'ace_index': 0, 'slot': 0}, 1: None, 2: None, 3: None},
        )
        ff = _make_feed(self.feed_ns, [1, 0], [False, True], ace=ace)

        res1 = ff._check_init_state_timer_handler(100.0)
        self.assertEqual(res1, 101.0)
        self.assertEqual(ff.channel_state, ['inited', 'inited'])
        self.assertEqual(ff._init_waiting_late_gate, [False, False])

        # ACE reports within 30s (at t=112.0s)
        ace._gate_status_per_ace[0][:] = [1, 0, 0, 0]
        res2 = ff._check_init_state_timer_handler(112.0)
        self.assertEqual(res2, ff.reactor.NEVER)
        self.assertEqual(ff.channel_state, ['wait_insert', 'load_finish'])
        self.assertEqual(ff._init_state_done, [True, True])
        self.assertEqual(ff._init_waiting_late_gate, [False, False])

    def test_gate_arrives_after_30s_timeout_reconciles_to_load_finish(self):
        # Exact repro of simulate_init.py: slot 0 unknown at boot, slot 1 known=1,
        # both have persisted load_finish=True.
        ace = _make_ace(
            gate_status_per_ace={
                0: [-1, -1, -1, -1],
                1: [1, 1, 1, 1],
            },
            head_source={
                0: {'ace_index': 0, 'slot': 0},
                1: {'ace_index': 1, 'slot': 1},
                2: None,
                3: None,
            },
        )
        ff = _make_feed(self.feed_ns, [0, 1], [True, True], ace=ace)

        self.assertEqual(ff._check_init_state_timer_handler(100.0), 101.0)
        self.assertEqual(ff.channel_state, ['inited', 'load_finish'])
        self.assertEqual(ff._init_state_done, [False, True])

        # Hit 30s timeout while ACE 0 gate is still unknown:
        # temporary wait_insert, timer unregisters, _init_waiting_late_gate armed.
        res_timeout = ff._check_init_state_timer_handler(130.0)
        self.assertEqual(res_timeout, ff.reactor.NEVER)
        self.assertEqual(ff.channel_state, ['wait_insert', 'load_finish'])
        self.assertEqual(ff._init_waiting_late_gate, [True, False])
        self.assertEqual(ff._init_state_done, [False, True])
        self.assertEqual(ff.config['load_finish'], [True, True])

        # ACE 0 connects after 30s and reports gate == 1
        ace._gate_status_per_ace[0][:] = [1, 0, 0, 0]
        ff.reconcile_late_ace_init(ace_idx=0)
        self.assertEqual(ff.channel_state, ['load_finish', 'load_finish'])
        self.assertEqual(ff._init_waiting_late_gate, [False, False])
        self.assertEqual(ff._init_state_done, [True, True])
        self.assertIn(('filament_feed:port', 0, True), ff.printer.events)

    def test_gate_arrives_after_30s_with_gate_zero_stays_wait_insert(self):
        ace = _make_ace(
            gate_status_per_ace={0: [-1, -1, -1, -1]},
            head_source={0: {'ace_index': 0, 'slot': 0}, 1: None, 2: None, 3: None},
        )
        ff = _make_feed(self.feed_ns, [0, 1], [True, False], ace=ace)

        ff._check_init_state_timer_handler(100.0)
        ff._check_init_state_timer_handler(130.0)
        self.assertEqual(ff._init_waiting_late_gate, [True, True])

        ace._gate_status_per_ace[0][:] = [0, 0, 0, 0]
        ff.reconcile_late_ace_init(ace_idx=0)
        self.assertEqual(ff.channel_state, ['wait_insert', 'wait_insert'])
        self.assertEqual(ff._init_waiting_late_gate, [False, False])
        self.assertEqual(ff._init_state_done, [True, True])

    def test_gate_arrives_after_30s_load_finish_false_gate_one_goes_preload_finish(self):
        ace = _make_ace(
            gate_status_per_ace={0: [-1, -1, -1, -1]},
            head_source={0: None, 1: None, 2: None, 3: None},
        )
        ff = _make_feed(self.feed_ns, [0, 1], [False, False], ace=ace)

        ff._check_init_state_timer_handler(100.0)
        ff._check_init_state_timer_handler(130.0)
        self.assertEqual(ff.channel_state, ['wait_insert', 'wait_insert'])

        ace._gate_status_per_ace[0][:] = [1, 0, 0, 0]
        ff.reconcile_late_ace_init(ace_idx=0)
        self.assertEqual(ff.channel_state, ['preload_finish', 'wait_insert'])
        self.assertEqual(ff._init_waiting_late_gate, [False, False])
        self.assertEqual(ff._init_state_done, [True, True])

    def test_post_boot_user_op_is_not_clobbered_by_late_reconcile(self):
        ace = _make_ace(
            gate_status_per_ace={0: [-1, -1, -1, -1]},
            head_source={0: {'ace_index': 0, 'slot': 0}, 1: {'ace_index': 0, 'slot': 1}, 2: None, 3: None},
        )
        ff = _make_feed(self.feed_ns, [0, 1], [True, True], ace=ace)

        ff._check_init_state_timer_handler(100.0)
        ff._check_init_state_timer_handler(130.0)
        self.assertEqual(ff._init_waiting_late_gate, [True, True])

        # Channel 0: user ran an operation that finished in unload_finish (non-init state).
        ff._set_channel_state(0, 'unload_finish', True)
        # Channel 1: user ran remove_filament / cancel that ended back in wait_insert.
        ff._set_channel_state(1, 'wait_insert', True)
        self.assertEqual(ff._init_waiting_late_gate, [False, False])
        self.assertEqual(ff._init_state_done, [True, True])

        # Late ACE gate arrives with gate == 1; neither channel may revert.
        ace._gate_status_per_ace[0][:] = [1, 1, 0, 0]
        ff.reconcile_late_ace_init(ace_idx=0)
        self.assertEqual(ff.channel_state, ['unload_finish', 'wait_insert'])

        # Even if a caller mutated channel_state directly without _set_channel_state,
        # reconcile_late_ace_init refuses to overwrite non-init states.
        ff._init_waiting_late_gate[0] = True
        ff.channel_state[0] = 'load_heating'
        ff.reconcile_late_ace_init(ace_idx=0)
        self.assertEqual(ff.channel_state[0], 'load_heating')
        self.assertFalse(ff._init_waiting_late_gate[0])

    def test_missing_per_ace_entry_does_not_read_other_aces_empty_gate(self):
        # ACE 0 is active and empty, ACE 1 has not connected yet (missing from _gate_status_per_ace).
        # Head 0 was loaded from ACE 1 slot 0: gate_known() must stay False until ACE 1 reports.
        ace = _make_ace(
            gate_status_per_ace={0: [0, 0, 0, 0]},
            head_source={0: {'ace_index': 1, 'slot': 0}, 1: None, 2: None, 3: None},
            active_idx=0,
        )
        ff = _make_feed(self.feed_ns, [0, 1], [True, False], ace=ace)
        self.assertFalse(ff._port[0].gate_known())
        self.assertTrue(ff._port[1].gate_known())

        ff._check_init_state_timer_handler(100.0)
        ff._check_init_state_timer_handler(130.0)
        self.assertEqual(ff.channel_state, ['wait_insert', 'wait_insert'])
        self.assertEqual(ff._init_waiting_late_gate, [True, False])

        ace._gate_status_per_ace[1] = [1, 0, 0, 0]
        ff.reconcile_late_ace_init(ace_idx=1)
        self.assertEqual(ff.channel_state, ['load_finish', 'wait_insert'])

    def test_multi_ace_heartbeat_gate_update_reconciles_both_left_and_right(self):
        Ace = self.ace_ns['MultiAce']
        ace = Ace.__new__(Ace)
        ace.EXTRUDER_MAP = {0: ('left', 1), 1: ('left', 0), 2: ('right', 0), 3: ('right', 1)}
        ace.VARS_ACE_HEAD_SOURCE = 'ace__head_source'
        ace._ace_mode = 'multi'
        ace._active_device_index = 0
        ace._gate_status_per_ace = {
            0: [-1, -1, -1, -1],
            1: [-1, -1, -1, -1],
            2: [-1, -1, -1, -1],
            3: [-1, -1, -1, -1],
        }
        ace.gate_status = ace._gate_status_per_ace[0]
        ace._head_source = {
            0: {'ace_index': 0, 'slot': 0},
            1: {'ace_index': 1, 'slot': 1},
            2: {'ace_index': 2, 'slot': 2},
            3: {'ace_index': 3, 'slot': 3},
        }
        ace.head_uses_ace = lambda h: True
        ace.head_ace_for = lambda h: h
        ace._ace_slot_for_head = lambda h: int(ace._head_source[h]['slot'])

        ff_left = _make_feed(self.feed_ns, [1, 0], [True, True], ace=ace)
        ff_right = _make_feed(self.feed_ns, [2, 3], [True, True], ace=ace)

        for ff in (ff_left, ff_right):
            ff._check_init_state_timer_handler(100.0)
            ff._check_init_state_timer_handler(130.0)
        self.assertEqual(ff_left.channel_state, ['wait_insert', 'wait_insert'])
        self.assertEqual(ff_right.channel_state, ['wait_insert', 'wait_insert'])

        # Wire minimal ace attributes used by heartbeat callback
        ace.printer = SimpleNamespace(
            lookup_object=lambda name, default=None: {
                'filament_feed left': ff_left,
                'filament_feed right': ff_right,
            }.get(name, default)
        )
        ace.reactor = SimpleNamespace(monotonic=lambda: 140.0, register_async_callback=lambda cb: None)
        ace._serial_failed_per_ace = {}
        ace._serials = {i: SimpleNamespace(is_open=True) for i in range(4)}
        ace._held_units = set()
        ace._last_rx_ts = {}
        ace._refresh_slot_overrides_if_changed = lambda: None
        ace._info_per_ace = {}
        ace._make_default_info = lambda idx: {'slots': [{} for _ in range(4)]}
        ace._host_tag_ingest = lambda idx, res: None
        ace._merge_v2_filament_info = lambda idx, res: None
        ace._strip_native_tag_names = lambda idx, res: None
        ace._gen1_vet_firmware_ids = lambda idx, res: None
        ace._pair_dedupe_firmware_ids = lambda idx, res: None
        ace._v1_tag_bind_from_status = lambda idx, res: None
        ace._gen1_tunnel_status_tick = lambda idx, res: None
        ace._fill_identity_from_bound_spool = lambda idx, res: None
        ace._split_type_subtype = lambda t: (t, '', '')
        ace._is_empty_status = lambda st: st == 'empty'
        ace._swap_in_progress = False
        ace._is_actively_printing = lambda: False
        ace._display_head_for_slot = lambda idx, i, is_active: None
        ace._get_heads_for_ace_slot = lambda idx, i: []
        ace._override_for = lambda idx, i: None
        ace.rgb2hex = lambda *c: '000000'
        ace._t = lambda key, **kw: key
        ace._raw = lambda v: v
        ace._gen1_gate_gen = {}
        ace._gate_flip_ts = {}
        ace._host_tag_contested = set()
        ace._spool_miss_forget = lambda idx, i: None
        ace._clear_sources_on_slot_empty = lambda idx, i, **kwargs: None
        ace._empty_slot_releases_spool = lambda idx, i: False
        ace._note_motion_end = lambda idx, res: None
        ace._note_follow_lost = lambda idx, res: None
        ace._lane_report_tick = lambda idx, res: None
        ace._cap = lambda idx, c: False
        ace._spoollink_active = lambda: False
        ace._identity_mode = lambda: 'multiace'

        slots_ready = [{'status': 'ready', 'type': 'PLA', 'color': [0, 0, 0], 'brand': 'Generic', 'rfid': 0}
                       for _ in range(4)]
        for ace_idx in range(4):
            sent_cb = []
            ace.send_request_to = lambda i, req, cb, _out=sent_cb: _out.append(cb)
            tick = ace._make_heartbeat_tick_for(ace_idx)
            tick(140.0)
            self.assertEqual(len(sent_cb), 1)
            sent_cb[0](ace, {'result': {'slots': [dict(s) for s in slots_ready]}})

        self.assertEqual(ff_left.channel_state, ['load_finish', 'load_finish'])
        self.assertEqual(ff_right.channel_state, ['load_finish', 'load_finish'])
        self.assertEqual(ff_left._init_waiting_late_gate, [False, False])
        self.assertEqual(ff_right._init_waiting_late_gate, [False, False])

    def test_restore_head_source_reconciles_waiting_feed_channels(self):
        Ace = self.ace_ns['MultiAce']
        ace = Ace.__new__(Ace)
        ace.EXTRUDER_MAP = {0: ('left', 1), 1: ('left', 0), 2: ('right', 0), 3: ('right', 1)}
        ace.VARS_ACE_HEAD_SOURCE = 'ace__head_source'
        ace.VARS_UNIT_KEYS = 'ace__unit_keys'
        ace._ace_mode = 'multi'
        ace._active_device_index = 0
        ace._gate_status_per_ace = {1: [1, 1, 1, 1]}
        ace.gate_status = [0, 0, 0, 0]
        ace._head_source = {0: None, 1: None, 2: None, 3: None}
        ace.head_uses_ace = lambda h: True
        ace.head_ace_for = lambda h: h
        ace._ace_slot_for_head = lambda h: (
            int(ace._head_source[h]['slot'])
            if ace._head_source.get(h) and isinstance(ace._head_source[h].get('slot'), int)
            else h
        )
        ace.save_variables = SimpleNamespace(allVariables={
            'ace__head_source': {'0': {'ace_index': 1, 'slot': 0}}
        })

        ff = _make_feed(self.feed_ns, [0, 1], [True, False], ace=ace)
        ff._init_waiting_late_gate[0] = True
        ff.module_exist[0] = True
        ff.channel_state[0] = 'wait_insert'
        ace.printer = SimpleNamespace(
            lookup_object=lambda name, default=None: ff if name == 'filament_feed left' else default
        )

        ace._restore_head_source()
        self.assertEqual(ace._head_source[0], {'ace_index': 1, 'slot': 0})
        self.assertEqual(ff.channel_state[0], 'load_finish')
        self.assertFalse(ff._init_waiting_late_gate[0])

    def test_feed_act_load_persists_load_finish_with_save_true(self):
        tree = ast.parse(FEED_SOURCE.read_text())
        do_feed = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_do_feed')
        load_finish_calls = [
            ast.unparse(n) for n in ast.walk(do_feed)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == '_set_channel_state'
            and len(n.args) >= 2
            and isinstance(n.args[1], ast.Name)
            and n.args[1].id == 'FEED_STA_LOAD_FINISH'
        ]
        self.assertTrue(load_finish_calls)
        for call_src in load_finish_calls:
            self.assertIn('True', call_src, f'Expected save=True in {call_src}')


if __name__ == '__main__':
    unittest.main()
