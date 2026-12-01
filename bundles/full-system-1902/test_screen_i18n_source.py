"""Checks for the 233 screen locale patch against a staged screen source tree.

Set SCREEN_TREE to the source tree after applying screen_i18n_zh_en.patch. These
checks intentionally do not replace running the actual LVGL simulator.
"""
import os
import re
import string
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


class ScreenLocaleContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        screen = os.environ.get("SCREEN_TREE")
        if not screen:
            raise unittest.SkipTest("SCREEN_TREE not provided")
        cls.root = Path(screen)
        cls.translations = ET.parse(cls.root / "ui_xml/translations/zh.xml").getroot()
        entries = list(cls.translations)
        cls.zh = {entry.get("tag"): entry.get("zh") for entry in entries}
        if len(entries) != len(cls.zh):
            raise AssertionError("duplicate Chinese translation tags")

    def test_physical_endpoints_remain_distinct(self):
        expected = {
            "Unload head": "从喷头退出",
            "Exit ACE": "退出 ACE",
            "Unload filament from the current toolhead and leave it in the ACE for reuse.":
                "退出当前喷头中的耗材，保留在 ACE 内待用。",
            "Eject filament beyond the ACE inlet so the spool can be removed. If this slot still feeds a toolhead, the toolhead will first be heated and unloaded.":
                "退出到 ACE 入口外，可直接取下料卷。若此槽仍连接喷头，将先加热并退出喷头。",
            "Confirm this slot feeds the current toolhead. This only saves the source; it does not move filament or heat.":
                "确认这就是当前喷头的供料槽。只保存来源，不进退料或加热。",
        }
        for english, chinese in expected.items():
            with self.subTest(english=english):
                self.assertEqual(self.zh.get(english), chinese)

    def test_added_translation_placeholders_match(self):
        patch = Path(__file__).with_name("screen_i18n_zh_en.patch").read_text()
        additions = [line[1:] for line in patch.splitlines()
                     if line.startswith('+  <translation tag=')]
        self.assertGreater(len(additions), 100)
        def fields(text):
            return [name for _, name, _, _ in string.Formatter().parse(text) if name is not None]
        printf = re.compile(r"%(?:\d+\$)?[dsf]")
        for line in additions:
            entry = ET.fromstring(line)
            english, chinese = entry.get("tag"), entry.get("zh")
            with self.subTest(english=english):
                self.assertEqual(fields(english), fields(chinese))
                self.assertEqual(printf.findall(english), printf.findall(chinese))
                self.assertEqual(self.zh.get(english), chinese)

    def test_static_screen_labels_use_language_neutral_keys(self):
        han = re.compile(r"[\u4e00-\u9fff]")
        attributes = {"text", "label", "description", "title", "message", "button_text"}
        for path in (self.root / "ui_xml").rglob("*.xml"):
            if "translations" in path.parts or path.name == "wizard_language_chooser.xml":
                continue
            root = ET.parse(path).getroot()
            for element in root.iter():
                for name, value in element.attrib.items():
                    if name in attributes:
                        with self.subTest(path=path.name, value=value):
                            self.assertFalse(han.search(value), f"untranslated {name}: {value}")

    def test_settings_tiles_forward_translation_tags(self):
        tile = ET.parse(self.root / "ui_xml/u1_settings_tile.xml").getroot()
        props = {prop.get("name") for prop in tile.findall("./api/prop")}
        self.assertTrue({"label_tag", "description_tag"}.issubset(props))
        labels = {node.get("name"): node for node in tile.iter() if node.get("name")}
        self.assertEqual(labels["label"].get("translation_tag"), "$label_tag")
        self.assertEqual(labels["description"].get("translation_tag"), "$description_tag")

    def test_custom_filament_ui_has_no_hard_coded_chinese_literals(self):
        files = ("src/ui/filament/u1_filament_overview.cpp",
                 "src/ui/filament/ui_material_workspace.cpp",
                 "src/ui/filament/ui_head_inventory.cpp",
                 "src/ui/filament/ui_path_calibration.cpp")
        literal = re.compile(r'"(?:\\.|[^"\\])*[\u4e00-\u9fff](?:\\.|[^"\\])*"')
        for relative in files:
            with self.subTest(path=relative):
                self.assertNotRegex((self.root / relative).read_text(), literal)

    def test_home_filament_refresh_when_language_changes(self):
        for relative in ("src/ui/home/u1_home_overview.cpp", "src/ui/filament/u1_filament_overview.cpp"):
            code = (self.root / relative).read_text()
            self.assertIn("LV_EVENT_TRANSLATION_LANGUAGE_CHANGED", code)
            self.assertIn("lv_obj_remove_event_cb_with_user_data", code)
            self.assertNotRegex(code, r'lv_tr\("[^"\n]*[\u4e00-\u9fff]')


if __name__ == "__main__":
    unittest.main()
