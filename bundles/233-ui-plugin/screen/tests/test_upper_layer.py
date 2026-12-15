"""Offline tests for the U1 screen. No live endpoint or provider needed."""
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
import xml.etree.ElementTree as ET

SCREEN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCREEN))
from delta import ALLOWED, GUI, build
from stage import VIEWS, stage_views

PIN = '4edbd50feb36e47d072b5cd4e516b9792b8b4ea9:02-屏幕层/233-screen/'


def pinned(name):
    return subprocess.check_output(['git', 'show', PIN + name], cwd=SCREEN)


class ViewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for path in VIEWS:
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(pinned(path))
        stage_views(self.root)

    def test_stock_lanes_and_park_confirmation(self):
        controller = (self.root/'src/ui/filament/ui_material_workspace.cpp').read_text()
        hub = (SCREEN/'native_hub.inc').read_text()
        stock = controller[controller.index('static bool stock_lane('):controller.index('void MaterialWorkspace::refresh()')]
        stock += hub[hub.index('void merge_stock_heads('):hub.index('void watch_home(')]
        park = controller[controller.index('    if (action == "park_head")'):controller.index('    if (action == "activate_head")')]
        (self.root/'stock.inc').write_text(stock)
        (self.root/'park.inc').write_text(park)
        (self.root/'json.hpp').write_bytes(pinned('lib/libhv/cpputil/json.hpp'))
        subprocess.run(['c++','-std=c++17','-I',str(self.root),str(SCREEN/'tests/stock_and_park.cpp'),
                        '-o','fixture'], cwd=self.root, check=True)
        subprocess.run([str(self.root/'fixture')], cwd=self.root, check=True)
        xml = ET.parse(self.root/'ui_xml/material_workspace.xml')
        park_row = xml.find('.//ui_button[@name="workspace_park_head"]')
        self.assertIn('not workspace_nozzle_active',park_row.find('bind_flag_if').get('cond'))
        self.assertEqual(park_row.find('event_cb').get('trigger'),'clicked')
        palette=xml.findall('.//lv_obj[@name="stock_colors"]//event_cb')
        self.assertEqual(len({item.get('user_data') for item in palette}),9)
        self.assertTrue(all(item.get('trigger')=='clicked' for item in palette))

    def test_cover_in_compact_fan_view(self):
        xml = ET.parse(self.root/'ui_xml/fan_control_overlay.xml')
        row = xml.find('.//lv_obj[@name="chamber_air_row"]')
        self.assertIsNotNone(xml.find('.//text_small[@name="cover_unavailable"]'))
        self.assertEqual([item.get('user_data') for item in row.findall('.//event_cb')],
                         ['recirculate','exhaust','off'])
        fans=(self.root/'src/ui/controls/ui_fan_control_overlay.cpp').read_text()
        self.assertIn('chamber_air_available = printer_state_.chamber_air().available();',fans)
        self.assertIn('lv_obj_set_hidden(hint, !compact || show)',fans)
        self.assertIn('if (!get_printer_state().chamber_air().available()',fans)
        self.assertIn('if (!printer_state_.chamber_air().available() || !api_',fans)

    def test_mesh_and_screws_are_distinct_and_capability_gated(self):
        view = ET.parse(self.root / VIEWS[0])
        for name, subject, action in (
                ('row_bed_mesh_view','printer_has_bed_mesh','on_calibration_bed_mesh'),
                ('container_bed_leveling','printer_has_screws_tilt','on_screws_tilt_row_clicked')):
            row = view.find(f".//*[@name='{name}']")
            self.assertEqual(row.find('bind_flag_if_eq').get('subject'),subject)
            self.assertEqual(row.find('.//event_cb').get('callback'),action)
        self.assertIn('校准中心', (self.root / VIEWS[2]).read_text())

    def test_measurement_entry(self):
        page = ET.parse(self.root / 'ui_xml/settings_panel.xml')
        tile = page.find(".//u1_settings_tile[@name='row_route_length']")
        self.assertEqual(tile.get('label'), '长度测量')
        help_page = (self.root / 'ui_xml/settings_help_overlay.xml').read_text()
        self.assertIn('「长度测量」',help_page)
        self.assertIn('「校准中心」',help_page)
        self.assertNotIn('校准与诊断',help_page)
        source = (self.root / 'src/ui/settings/ui_panel_settings.cpp').read_text()
        self.assertIn('{"'+tile.get('callback')+'", [](lv_event_t*) { helix::plugin_inventory::open_measurement(); }}', source)
        panel = (SCREEN / 'readonly_panel.inc').read_text()
        self.assertEqual(panel.count('calibration_view=true;'),1)
        self.assertNotIn('page_toggle(', panel)
        self.assertNotIn('进料指令', panel)
        self.assertNotIn('测量依据', panel)

    def test_time_zone_list_fits_without_changing_locale_or_time_format_bindings(self):
        path = 'ui_xml/settings_language_time_overlay.xml'
        view = ET.parse(self.root/path)
        rows = view.findall('.//setting_dropdown_row')
        self.assertEqual([row.get('name') for row in rows],
                         ['row_language', 'row_timezone', 'row_time_format'])
        self.assertTrue(all(row.get('dropdown_width') == '61%' for row in rows))
        self.assertEqual((self.root/path).read_bytes().replace(b' dropdown_width="61%"', b''), pinned(path))

    def test_fan_summary_is_read_only_and_scoped_to_each_screen(self):
        for owner in ('home', 'controls'):
            view = ET.parse(self.root / f'ui_xml/components/u1_{owner}_overview.xml')
            for key in ('caption', 'text'):
                self.assertIsNotNone(view.find(f".//*[@bind_text='u1_{owner}_fan_{key}']"))
        overlay = ET.parse(self.root / 'ui_xml/fan_control_overlay.xml')
        hint = overlay.find(".//*[@name='u1_parked_fan_hint']/bind_flag_if")
        self.assertEqual(hint.get('cond'), 'active_tool ge 0 or nav_buttons_enabled ne 1')
        source = (self.root/'src/ui/home/u1_home_overview.cpp').read_text()
        watch = source.split('void U1FanReadout::init(', 1)[1].split('U1HomeOverview::U1HomeOverview(', 1)[0]
        for call in ('get_active_tool_subject()', 'get_tools_version_subject()', 'get_fans_version_subject()',
                     'get_fan_speed_subject(reading.object, speed_lifetime_)', 'active_tool()'):
            self.assertIn(call, watch)
        for call in ('set_fan_speed(', 'gcode_script', 'get_fan_speed_subject()'):
            self.assertNotIn(call, watch)
        controls = (self.root/'src/ui/controls/ui_panel_controls.cpp').read_text()
        self.assertLess(controls.index('u1_fan_readout_.stop()'), controls.index('subjects_.deinit_all()'))
        self.assertLess(source.index('fan_readout_.stop()'), source.index('subjects_.deinit_all()'))

    def test_fan_selection_and_unknown_readings_in_native_cpp(self):
        header = (self.root/'include/u1_fan_readout.h').read_text()
        selection = header[header.index('struct U1FanReading'):header.index('class U1FanReadout')]
        (self.root/'fan_selection.h').write_text('#include <string>\n' + selection)
        subprocess.run(['c++', '-std=c++17', '-I', str(self.root), str(SCREEN/'tests/fan_selection.cpp'),
                        '-o', 'fan-test'], cwd=self.root, check=True)
        subprocess.run([str(self.root/'fan-test')], cwd=self.root, check=True)

    def test_advanced_lists_keep_their_own_scroll_and_capability_gates(self):
        page = ET.parse(self.root / 'ui_xml/advanced_panel.xml')
        tabs = page.findall("./view/lv_obj[@scrollable='true']")
        self.assertEqual(len(tabs), 3)
        for idx, groups in enumerate((('group_tools',), ('group_calibration',),
                                      ('group_power', 'more_recovery_actions', 'group_automation'))):
            matches = [t for t in tabs if t.find(
                f"bind_flag_if_not_eq[@subject='u1_more_category'][@flag='hidden'][@ref_value='{idx}']"
            ) is not None]
            self.assertEqual(len(matches), 1)
            tab = matches[0]
            self.assertEqual(tab.get('scroll_dir'), 'ver')
            for group in groups:
                self.assertIsNotNone(tab.find(f"./*[@name='{group}']"))
        self.assertIsNotNone(page.find(".//*[@name='group_power']/bind_flag_if_eq"
                                       "[@subject='platform_host_power_supported'][@ref_value='0']"))
        for group in ('group_power', 'group_calibration', 'group_tools'):
            self.assertIsNotNone(page.find(f".//*[@name='{group}']/bind_state_if_not_eq"
                                           "[@subject='nav_buttons_enabled'][@state='disabled']"))

    def test_pressure_advance_has_a_separate_row_and_full_steps(self):
        page = ET.parse(self.root / 'ui_xml/print_tune_panel.xml')
        scroll = page.find(".//*[@name='tune_advanced_scroll']")
        self.assertEqual(scroll.get('style_pad_right'), '#u1_card_pad_roomy')
        self.assertEqual(scroll.find("./ui_button[@name='btn_reset']").get('width'), '100%')
        pa = scroll.find("./lv_obj[@name='u1_pressure_card']/tune_pa_row")
        self.assertEqual(pa.get('minus_text'), '-0.001')
        self.assertEqual(pa.get('plus_text'), '+0.001')
        width = page.find(f"./consts/px[@name='{pa.get('step_width')[1:]}']")
        self.assertGreaterEqual(int(width.get('value')), 76)
        sub = ET.parse(self.root / 'ui_xml/components/tune_pa_row.xml')
        self.assertIsNotNone(sub.find(".//*[@bind_text='tune_pa_display']"))
        self.assertEqual(sub.find("./api/prop[@name='step_width']").get('default'), '#tune_pa_btn_w')
        self.assertIsNotNone(sub.find(".//*[@name='btn_pa_tuner']/bind_flag_if_eq"
                                      "[@subject='tune_pa_session_active'][@ref_value='0']"))
        for key, units in [('minus', '-1'), ('plus', '1')]:
            button = sub.find(f".//ui_button[@name='btn_pa_{key}_1']")
            self.assertEqual(button.get('width'), '$step_width')
            self.assertEqual(button.get('text'), f'${key}_text')
            self.assertEqual(button.find('event_cb').get('user_data'), units)

    def test_tuning_controls_keep_upstream_actions_and_bindings(self):
        def events(page):
            return [(widget.get('name'), tuple(sorted(cb.attrib.items())))
                    for widget in page.iter() for cb in widget.findall('event_cb')]
        for path in ('ui_xml/print_tune_panel.xml', 'ui_xml/components/tune_pa_row.xml'):
            before, after = ET.fromstring(pinned(path)), ET.parse(self.root / path).getroot()
            self.assertEqual(events(before), events(after))
            for attr in ('bind_text', 'bind_icon'):
                self.assertEqual([e.get(attr) for e in before.iter() if attr in e.attrib],
                                 [e.get(attr) for e in after.iter() if attr in e.attrib])
            self.assertEqual([e.attrib for e in before.iter() if e.tag.startswith('bind_state_')],
                             [e.attrib for e in after.iter() if e.tag.startswith('bind_state_')])

    def test_motor_entry_visible_and_actions_gated_separately_from_input_shaping(self):
        tiles = ET.parse(self.root / VIEWS[0]).findall('.//u1_settings_tile')
        names = [tile.get('name') for tile in tiles]
        self.assertEqual(names.count('row_stepper_resonance_cal'), 1)
        row = tiles[names.index('row_input_shaping') + 1]
        self.assertEqual(row.get('name'), 'row_stepper_resonance_cal')
        self.assertEqual(row.get('description'), '减少垂直细纹')
        self.assertIsNone(row.find(".//*[@flag='hidden']"))
        handler = (self.root/'src/ui/calibration/ui_stepper_resonance_cal_modal.cpp').read_text()
        self.assertIn('if (!procedure.present() || procedure.stock_u1)', handler)
        self.assertIn('get_u1_factory_calibration().open("noise")', handler)
        factory = (self.root/'src/ui/calibration/ui_u1_factory_calibration.cpp').read_text()
        self.assertIn('未收到电机共振校准状态', factory)
        self.assertIn('if (!eligible_ || motion_)', factory)
        self.assertIn('!phase_.state.empty()', factory)
        self.assertIn('return phase_.can_start()', factory)
        self.assertEqual(row.find('event_cb').get('callback'), 'on_stepper_resonance_cal_clicked')
        page = ET.parse(self.root / 'ui_xml/u1_factory_calibration.xml')
        for key in ('noise', 'auto_on', 'auto_off'):
            action = page.find(f".//*[@name='factory_{key}']")
            self.assertEqual(action.get('callback'), 'u1_factory_' + key)

    def test_motor_calibration_status_in_native_cpp(self):
        (self.root / 'hv').mkdir()
        (self.root / 'hv/json.hpp').write_bytes(pinned('lib/libhv/cpputil/json.hpp'))
        source = (self.root/'src/ui/calibration/ui_u1_factory_calibration.cpp').read_text()
        gate = source[source.index('bool U1FactoryCalibration::allowed('):
                      source.index('std::string U1FactoryCalibration::script(')]
        (self.root/'phase_gate.inc').write_text(gate)
        exe = self.root / 'phase_status'
        subprocess.run(['c++', '-std=c++17', '-I', self.root, '-I', self.root / 'include',
                        SCREEN / 'tests/phase_status.cpp', '-o', exe], check=True)
        subprocess.run([exe], check=True)

    def test_home_colors_are_independent_of_hidden_tool_widget(self):
        page = ET.parse(self.root / 'ui_xml/components/u1_home_overview.xml')
        cells = page.findall('.//u1_home_nozzle_cell')
        self.assertEqual(len(cells), 4)
        for i,cell in enumerate(cells):
            for field in ('color', 'colors', 'has_color'):
                self.assertEqual(cell.get(field+'_subject'), f'u1_lane_{i}_{field}')
        home=(self.root/'src/ui/home/u1_home_overview.cpp').read_text()
        self.assertIn('plugin_inventory::watch_home(root)',home)
        self.assertIn('u1_lane_%d_has_color',home)

    def test_no_bed_pid_callback_on_u1(self):
        pid = ET.parse(self.root / VIEWS[1])
        self.assertIsNone(pid.find(".//*[@callback='on_pid_heater_bed']"))
        self.assertIsNotNone(pid.find(".//*[@callback='on_pid_heater_extruder']"))

    def test_settings_apply_path_is_unchanged(self):
        after = (self.root / VIEWS[3]).read_text()
        before = pinned(VIEWS[3]).decode()
        marker = 'void FirmwareSettings::apply()'
        self.assertEqual(after[after.index(marker):], before[before.index(marker):])
        self.assertIn('缓存只读，请刷新', after)

    def test_legacy_dryer_read_does_not_add_any_write_endpoint(self):
        view = (SCREEN/'readonly_panel.inc').read_text()
        poll = view.split('void poll(Owner& panel) {')[1]
        self.assertNotIn('HTTP_POST',poll)
        self.assertIn('generation != active->view_generation',poll)
        self.assertIn('7125/printer/objects/query?ace=aces',poll)
        self.assertNotIn('7126/',view)
        self.assertNotIn('9091/',view)
        self.assertEqual(view.count('HTTP_POST'),1)
        self.assertNotIn('../build.py',(SCREEN/'build.sh').read_text())

    def test_legacy_dryer_identity_and_phases_in_native_cpp(self):
        source = (SCREEN/'readonly_panel.inc').read_text()
        helpers = source[source.index('bool needs_dryer_detail('):source.index('void sync_preview(')]
        (self.root/'json.hpp').write_bytes(pinned('lib/libhv/cpputil/json.hpp'))
        main = r"""
int main() {
    Json row = {{"idx",2},{"unit_key","uid:a"},{"connected",true},{"unit_present",true},
                {"fw_hold",false},{"unit_removed",false},{"protocol","ace2k"},{"status","ready"},
                {"dryer_status",{{"state","idle"},{"status","stop"},{"target_temp",0}}}};
    Json hub = {{"jack","J1"},{"state","online"},
                {"unit",{{"key","uid:a"},{"upstream_index",2},{"has_dryer",true}}},
                {"dryer",{{"status","stop"},{"running",false},{"target_temp",0}}}};
    Json frame = {{"health","live"},{"hubs",Json::array({hub})}};
    auto result = [&](const Json& rows) {
        auto d=frame;
        add_dryer_detail(d,"J1",rows);
        return d["hubs"][0]["dryer"].value("phase","unknown");
    };
    assert(!needs_dryer_detail(frame,"J2"));
    assert(!needs_dryer_detail(frame,""));
    assert(result(Json::array({row}))=="idle");
    assert(result(Json::array({row,row}))=="unknown");
    for (auto k:{"unit_key","idx","connected","unit_present","unit_removed","fw_hold","status","dryer_status"}) {
        auto bad=row;
        bad.erase(k);
        assert(result(Json::array({bad}))=="unknown");
    }
    auto other=row;
    other["unit_key"]="uid:b";
    assert(result(Json::array({other,row}))=="unknown");
    other["idx"]=0;
    assert(result(Json::array({other,row}))=="idle");
    for(auto phase:{"cooldown","fault"}) {
        row["dryer_status"]["state"]=phase;
        assert(result(Json::array({row}))==phase);
    }
    row["dryer_status"]["state"]="idle";
    row["dryer_status"]["target_temp"]=45;
    assert(result(Json::array({row}))=="unknown");
    frame["hubs"][0]["dryer"]["phase"]="cooldown";
    assert(!needs_dryer_detail(frame,"J1"));
}
"""
        code = '#include "json.hpp"\n#include <cassert>\nusing Json=nlohmann::json;\n' + helpers + main
        (self.root/'check.cpp').write_text(code)
        subprocess.run(['c++','-std=c++17','check.cpp','-o','check'], cwd=self.root,check=True)
        subprocess.run([str(self.root/'check')], cwd=self.root,check=True)


class DeltaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def pack(self, name, values):
        path = self.root / name
        with tarfile.open(path,'w:gz') as f:
            for key, data in values.items():
                record = tarfile.TarInfo(key)
                record.mode = 0o755 if key == GUI else 0o644
                record.size = len(data)
                f.addfile(record,io.BytesIO(data))
        return path

    def test_only_screen_changes_are_carried(self):
        a = {name:b'old' for name in ALLOWED}
        b = {name:b'<component><view name="new"/></component>' for name in ALLOWED}
        b[GUI] = b'new'
        a['helixscreen/config/example'] = b['helixscreen/config/example'] = b'untouched'
        out = self.root/'delta.tar.gz'
        report = build(self.pack('old',a), self.pack('new',b), out)
        self.assertEqual(set(report['files']),ALLOWED)
        with tarfile.open(out) as files:
            self.assertEqual(set(files.getnames()),ALLOWED)

    def test_layout_only_delta_preserves_the_executable(self):
        path = 'helixscreen/ui_xml/print_tune_panel.xml'
        old = {GUI:b'binary', path:b'<component><view name="old"/></component>'}
        new = {GUI:b'binary', path:b'<component><view name="new"/></component>'}
        out = self.root / 'layout.tar.gz'
        report = build(self.pack('old', old), self.pack('new', new), out)
        self.assertEqual(list(report['files']), [path])
        self.assertEqual(report['unchanged'], 1)
        with tarfile.open(out) as tar:
            self.assertEqual(tar.getnames(), [path])
        for bad in (b'<broken>', b'<component/>', b'<component><view name="old"/></component>'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                build(self.pack('old', old), self.pack('bad', {GUI:b'binary', path:bad}),
                      self.root / 'bad.tar.gz')

    def test_changed_executable_does_not_bypass_component_checks(self):
        path = 'helixscreen/ui_xml/components/tune_pa_row.xml'
        old = {GUI:b'old', path:b'<component><view/></component>'}
        with self.assertRaisesRegex(ValueError, 'missing component view'):
            build(self.pack('old', old), self.pack('new', {GUI:b'new', path:b'<component/>'}),
                  self.root / 'mixed.tar.gz')

    def test_rejects_extra_service_config_or_plugin_and_deletions(self):
        for key in ('etc/init.d/service','helixscreen/config/example','helixscreen/moonraker-plugin/p.py'):
            for mode in ('added','changed','deleted'):
                a, b = {GUI:b'old'}, {GUI:b'new'}
                if mode!='added':
                    a[key]=b'old'
                if mode!='deleted':
                    b[key]=b'new'
                with self.subTest(key=key,mode=mode), self.assertRaises(ValueError):
                    build(self.pack('old',a), self.pack('new',b), self.root/'delta.tar.gz')
