"""The independent profile needs compact controls but no legacy batch routes."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

BUNDLES = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'compact', BUNDLES / 'full-system-1902/prepare_screen_1913.py')
compact = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(compact)


class CompactControlTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in compact.COMPACT_FILES:
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        self.status = self.root / 'src/ui/print/ui_panel_print_status.cpp'
        self.status.write_text('lcd_layout_for_tree_ = helix::ui::uses_compact_print_controls();\n'
                               'get_compact_print_tune_overlay().show();\n')

    def test_plugin_restores_real_controller_and_xml_without_legacy_eject(self):
        compact.restore_compact_controls(self.root)
        for name in compact.COMPACT_FILES:
            self.assertEqual((self.root / name).read_bytes(),
                             (compact.HERE / 'screen_compact' / name).read_bytes())
        self.assertEqual(len(compact.COMPACT_XML), 5)

    def test_unexpected_files_and_incompatible_routes_are_rejected(self):
        header = self.root / 'include/ui_print_tune_compact.h'
        header.write_text('different controller')
        with self.assertRaisesRegex(ValueError, 'unexpected compact source'):
            compact.restore_compact_controls(self.root)
        self.assertEqual(header.read_text(), 'different controller')
        self.status.write_text('')
        with self.assertRaisesRegex(ValueError, 'print layout'):
            compact.restore_compact_controls(self.root)

    def test_legacy_profile_still_requires_its_native_eject(self):
        overview = self.root / 'src/ui/filament/u1_filament_overview.cpp'
        overview.parent.mkdir()
        overview.write_text('void U1FilamentOverview::on_action_eject() {\n}\n')
        with self.assertRaisesRegex(ValueError, 'native eject'):
            compact.prepare(self.root)
        overview.write_text('void U1FilamentOverview::on_action_eject() {\n'
                            '    preview_batch("eject");\n}\n')
        compact.prepare(self.root)
        self.assertTrue((self.root / 'include/ui_print_tune_compact.h').exists())
