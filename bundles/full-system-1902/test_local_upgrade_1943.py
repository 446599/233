"""Local U1 upgrade decisions and first-boot defaults. No device writes."""
import configparser
import shutil
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from compose_1923 import allow_section_spacing, enable_advanced_at_install
from test_acceptance_1916 import snapshot
import device_service as service
from idle_checks import require_machine_idle


class LocalUpgrade(unittest.TestCase):
    def test_stopped_records_do_not_veto_local_update(self):
        state = snapshot()
        ace = state['ace']
        state['ace_native_guard'] = {'state': 'confirmed'}
        ace['native_exit_tasks'] = [{'state': 'recovery'}]
        ace['material_batch_tasks'] = [{'state': 'awaiting_parking'}]
        ace['location_hold'] = {'active': True}
        ace['material_motion_idle'] = False
        ace['upgrade_motion_idle'] = True
        ace['head_source']['1'] = {'ace_index': 1, 'slot': 1}
        ace['calibration'] = {'state': 'failed', 'tip_position_mm': 240}
        require_machine_idle(state, upgrade=True)

    def test_legacy_missing_optional_records_and_disconnected_spare(self):
        state = snapshot()
        state['ace'] = {'aces': [{'status': 'ready', 'slots': [{'status': 'empty'}]},
                                 {'connected': False, 'status': 'unknown'}]}
        require_machine_idle(state, upgrade=True)
        del state['ace']['aces']
        with self.assertRaises(ValueError):
            require_machine_idle(state, upgrade=True)

    def test_live_motion_heating_and_flash_ownership_still_block(self):
        for key, value in (
            ('native_exit_tasks', [{'state': 'stopping'}]),
            ('material_batch_tasks', [{'state': 'queued'}]),
            ('slot_action', {'state': 'running'}),
            ('feed_operations', [{'slot': 1}]),
            ('upgrade_motion_idle', False), ('material_motion_idle', False), ('tag_op', {'busy': True}),
            ('swap_in_progress', True), ('calibration', {'state': 'verifying_return'}),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                state = snapshot()
                state['ace'][key] = value
                require_machine_idle(state, upgrade=True)
        for idx, key, value in (
            (1, 'fw_hold', True), (0, 'status', 'busy'), (0, 'feed_assist', 0),
            (0, 'dryer_status', {'status': 'heating'}),
            (0, 'slots', [{'lane_mode': 'following'}]), (0, 'slots', [{'lane_mode': 'loading'}]),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                state = snapshot()
                state['ace']['aces'][idx][key] = value
                require_machine_idle(state, upgrade=True)
        for obj, key, value in (('print_stats', 'state', 'printing'), ('print_stats', 'state', 'paused'),
                                ('ace_native_guard', 'state', 'stopping'), ('heater_bed', 'target', 60), ('ace_bg_swap', 'busy', [0])):
            with self.subTest(obj=obj, value=value), self.assertRaises(ValueError):
                state = snapshot()
                state.setdefault(obj, {})[key] = value
                require_machine_idle(state, upgrade=True)

    def test_advanced_default_on_install_only(self):
        script = """if [ ! -f /oem/.printer_data ]; then
\t\tmkdir -p /oem/printer_data
\t\ttouch /oem/.printer_data
\t\tcp -rfH /home/lava/origin_printer_data/* /oem/printer_data/
\t\tsync
fi
"""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'oem').mkdir()
            (root / 'original').mkdir()
            (root / 'original/config').touch()
            run = enable_advanced_at_install(script).replace('/oem/', temp + '/oem/').replace(
                '/home/lava/origin_printer_data', temp + '/original').replace('\t\tsync', '\t\t:')
            subprocess.run(['sh', '-ec', run], check=True)
            marker = root / 'oem/printer_data/.fluidd'
            self.assertTrue(marker.is_file())
            marker.unlink()
            subprocess.run(['sh', '-ec', run], check=True)
            self.assertFalse(marker.exists())
            (root / 'oem/.printer_data').unlink()
            subprocess.run(['sh', '-ec', run], check=True)
            self.assertTrue(marker.is_file())

    def test_stock_selection_preserves_other_settings_without_advanced_services(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp, 'extended2.cfg')
            config.write_text('[components]\ngui: helixscreen\nother: retained\n')
            def set_gui(args, check):
                self.assertEqual(args[1], 'add')
                candidate = Path(args[2])
                self.assertNotEqual(candidate, config)
                candidate.write_text(candidate.read_text().replace('helixscreen', 'snapmaker'))
            with patch('subprocess.run', side_effect=set_gui), patch('subprocess.check_output', return_value='snapmaker\n'):
                service.save_factory_gui(config, 'extended-config.py')
            self.assertEqual(config.read_text(), '[components]\ngui: snapmaker\nother: retained\n')
            self.assertFalse((config.parent / '.fluidd').exists())
            with self.assertRaises(ValueError):
                service.select_factory_screen({'confirm': False})
            previous = config.read_bytes()
            with (patch('subprocess.run', side_effect=set_gui), patch('subprocess.check_output', return_value=''),
                  self.assertRaises(ValueError)):
                service.save_factory_gui(config, 'extended-config.py')
            self.assertEqual(config.read_bytes(), previous)

    def test_paxx_configuration_with_spacing_round_trips(self):
        repo = Path(__file__).resolve().parents[2]
        original = repo / 'overlays/firmware-extended/02-firmware-config/root/usr/local/bin/extended-config.py'
        text = '[components]\nmultiace: enabled\n\ngui: helixscreen\n[web]\nfrontend: fluidd\n'
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tool, config = root / 'extended-config.py', root / 'extended2.cfg'
            config.write_text(text)
            tool.write_text(original.read_text())
            tool.chmod(0o755)
            subprocess.run([tool, 'add', config, 'components', 'gui', 'snapmaker'], check=True, capture_output=True)
            with self.assertRaises(configparser.DuplicateOptionError):
                configparser.ConfigParser().read(config)
            config.write_text(text)
            tool.write_text(allow_section_spacing(original.read_text()))
            service.save_factory_gui(config, str(tool))
            self.assertEqual(config.read_text(), text.replace('gui: helixscreen', 'gui: snapmaker'))
            self.assertTrue((root / '.233-native-ui-initialized.json').is_file())

    def test_failed_package_validation_releases_temporary_space(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = root / 'store'
            store.mkdir()
            package = root / 'invalid.bin'
            package.write_bytes(b'fake' * 2500)
            (store / 'package.bin').write_bytes(b'previous valid copy')
            (store / 'package.tmp').write_bytes(b'incomplete')
            with (patch.object(service, 'STORE', store), patch.object(service, 'STATE', {'state': 'idle'}),
                  patch.object(service, 'PREPARED', {}), patch.object(service, 'scan_files', return_value=[{'path': str(package)}]),
                  patch.object(shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(0, 0, 128*1024**2+20000)),
                  patch.object(service, 'validate_u1', side_effect=ValueError('bad package')),
                  self.assertRaisesRegex(ValueError, 'bad package')):
                service.prepare({'target': 'u1', 'path': str(package)})
            self.assertFalse((store / 'package.tmp').exists())
            self.assertEqual((store / 'package.bin').read_bytes(), b'previous valid copy')
