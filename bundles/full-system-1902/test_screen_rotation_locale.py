import importlib.util
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree

SCRIPT = Path(__file__).with_name('patch_screen_rotation_locale.py')
spec = importlib.util.spec_from_file_location('screen_rotation_locale', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ScreenRotationLocaleTest(unittest.TestCase):
    def test_adds_both_labels_without_replacing_existing_translations(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'ui_xml/translations/zh.xml'
            path.parent.mkdir(parents=True)
            path.write_text('<translations languages="zh">\n  <translation tag="Tune" zh="调节"/>\n</translations>\n')
            module.patch(tmp)
            first = path.read_text()
            values = {e.get('tag'): e.get('zh') for e in ElementTree.fromstring(first).iter('translation')}
            self.assertEqual(values['Tune'], '调节')
            self.assertEqual(values['Rotate empty slots: On'], '空槽旋转：开')
            self.assertEqual(values['Rotate empty slots: Off'], '空槽旋转：关')
            module.patch(tmp)
            self.assertEqual(path.read_text(), first)

    def test_rejects_conflicting_existing_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'ui_xml/translations/zh.xml'
            path.parent.mkdir(parents=True)
            path.write_text('<translations languages="zh"><translation tag="Rotate empty slots: On" zh="wrong"/></translations>')
            with self.assertRaises(ValueError):
                module.patch(tmp)


if __name__ == '__main__':
    unittest.main()
