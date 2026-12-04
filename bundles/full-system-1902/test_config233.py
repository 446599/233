import asyncio
import configparser
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from config233.init_233_config import initialize
from config233.stage import SOURCE
from test_multiace_settings_api import _HAS_FASTAPI, web_main

ROOT = Path(__file__).resolve().parents[2]
PROVIDER = ROOT / 'providers/multiACE-1.94'


def settings(path):
    config = configparser.ConfigParser(interpolation=None)
    config.read(path)
    return config


class SettingsMigration(unittest.TestCase):
    def test_first_boot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root, SOURCE / '233.ini')
            cfg = settings(root / '233.ini')
            self.assertEqual(dict(cfg['components']), dict(ace='multiace', gui='helixscreen', upgrade='none'))
            self.assertFalse(cfg.getboolean('remote_access', 'ssh'))

    def test_malformed_legacy_stays_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = root/'extended2.cfg'
            legacy.write_text('invalid legacy header')
            initialize(root, SOURCE / '233.ini')
            self.assertFalse(settings(root/'233.ini').getboolean('remote_access', 'ssh'))
            self.assertEqual(legacy.read_text(), 'invalid legacy header')

    def test_migration_then_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = root / 'extended2.cfg'
            legacy.write_text('[components]\nace: none\ngui: snapmaker\nupgrade: stable\n'
                              '[camera]\nusb: paxx12\n[spoolman]\nhost: http://my-spools:7912\n')
            old = legacy.read_bytes()
            initialize(root, SOURCE / '233.ini')
            cfg = settings(root / '233.ini')
            self.assertEqual(dict(cfg['components']), dict(ace='none', gui='snapmaker', upgrade='none'))
            self.assertEqual(cfg['camera']['usb'], 'paxx12')
            self.assertEqual(cfg['spoolman']['host'], 'http://my-spools:7912')
            self.assertEqual(legacy.read_bytes(), old)
            target = root / '233.ini'
            target.write_text('[components]\nace: multiace\n')
            initialize(root, SOURCE / '233.ini')
            self.assertEqual(target.read_text(), '[components]\nace: multiace\n')

    def test_provider_config_migration_preserves_opt_out_and_distances(self):
        template = PROVIDER / 'config/extended/ace.cfg'
        self.assertIn('auto_bowden_length: true', template.read_text().splitlines())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for old, expected in [('', 'true'), ('auto_bowden_length: false\n', 'false')]:
                (root/'old.cfg').write_text('[ace]\n' + old + 'swap_retract_length: 1350\n')
                subprocess.run([sys.executable, str(PROVIDER/'tools/merge_ace_cfg.py'), str(root/'old.cfg'),
                                str(template), str(root/'new.cfg')], check=True, capture_output=True)
                lines = (root/'new.cfg').read_text().splitlines()
                self.assertIn('auto_bowden_length: ' + expected, lines)
                self.assertIn('swap_retract_length: 1350', lines)


@unittest.skipUnless(_HAS_FASTAPI, 'requires provider dependencies')
class WebSlotPersistence(unittest.TestCase):
    def test_web_screen_merge_then_failed_clear(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(web_main._slot_overrides, clear=True), \
             patch.object(web_main, 'OVERRIDE_FILE', str(Path(tmp)/'slots.json')), \
             patch.object(web_main, '_overrides_mtime', 0):
            request = web_main.SlotOverride
            asyncio.run(web_main.set_slot_override(request(ace=2, slot=1, material='PLA', brand='A', color='#FFAABB')))
            asyncio.run(web_main.sync_slot_override(request(ace=2, slot=1, color='#0000FF')))
            disk = json.loads(Path(web_main.OVERRIDE_FILE).read_text())
            row = disk['2_1']
            self.assertEqual((row['material'], row['color'], row['brand']), ('PLA', '#0000FF', 'A'))
            web_main._slot_overrides.clear()
            with patch.object(web_main, '_overrides_mtime', 0), patch.object(web_main, '_save_overrides_to_disk', return_value=False):
                with self.assertRaises(web_main.HTTPException) as exc:
                    asyncio.run(web_main.delete_slot_override(2, 1))
                self.assertEqual(exc.exception.status_code, 500)
            self.assertEqual(web_main._slot_overrides, disk)
            self.assertEqual(json.loads(Path(web_main.OVERRIDE_FILE).read_text()), disk)
            asyncio.run(web_main.delete_slot_override(2, 1))
            self.assertEqual(json.loads(Path(web_main.OVERRIDE_FILE).read_text()), {})
