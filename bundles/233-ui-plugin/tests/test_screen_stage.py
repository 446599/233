import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('screen_stage', ROOT / 'screen/stage.py')
stage_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage_module)


class ScreenStageTests(unittest.TestCase):
    def test_panel_uses_supported_temperature_and_distinguishes_pending_reads(self):
        panel = (ROOT / 'screen/readonly_panel.inc').read_text()
        self.assertIn('std::array<int,4>{40,45,55,65}', panel)
        self.assertIn('fmt::format("{}°C",p.temp)', panel)
        self.assertNotIn('℃', panel)
        self.assertIn('read_calibration ? "unavailable" : "waiting"', panel)
        self.assertIn('正在读取校准状态', panel)
        self.assertIn('校准接口暂不可用', panel)

    def test_dryer_switch_preserves_mode_and_rechecks_identity(self):
        panel = (ROOT / 'screen/readonly_panel.inc').read_text()
        switch = panel.split('if (id>=2 && id<=5) {',1)[1].split('} else if (id==13',1)[0]
        self.assertNotIn('p.mode=', switch)
        for line in ('++p.view_generation', 'p.selected_jack=jack', 'poll(panel)', 'p.route=Json::object()'):
            self.assertIn(line, switch)
        self.assertIn('panel->commands[2]!=body', panel)
        self.assertIn('lv_obj_has_state(panel->buttons[13],LV_STATE_DISABLED)', panel)
        self.assertIn('请到设置处理上次料路测量', panel)
        self.assertIn('p.minutes=std::clamp', panel)
        self.assertIn('p.temp=std::clamp', panel)

    def test_cancelled_guard_has_explicit_manual_recovery_before_early_return(self):
        panel = (ROOT / 'screen/readonly_panel.inc').read_text()
        recovery = panel.split('if (state=="cancelled" &&', 1)[1].split('if (halted && !moving)', 1)[0]
        self.assertIn('manual_park_reset', recovery)
        self.assertIn('calibration_body(panel,"reset",{{"manually_parked",true}})', recovery)
        self.assertIn('已退回，清除', panel)
        self.assertIn('c["toolhead_sensor"]==false', recovery)

    def test_narrow_eject_label_keeps_full_confirmation(self):
        panel = (ROOT / 'screen/readonly_panel.inc').read_text()
        self.assertIn('button(13,en?"Eject":"退出 ACE"', panel)
        self.assertIn('en ? "Fully eject from ACE?" : "完全退出 ACE？"', panel)

    def test_dashboard_reuses_cards_and_restores_calibration_scroll(self):
        panel = (ROOT / 'screen/readonly_panel.inc').read_text()
        self.assertIn('if (!p.dashboard) init_dashboard(p, weak)', panel)
        self.assertIn('lv_obj_get_scroll_y(root)', panel)
        self.assertIn('lv_obj_scroll_to_y(root,std::max(0,scroll),LV_ANIM_OFF)', panel)
        self.assertIn('if (halted && !moving)', panel)
        self.assertLess(panel.index('en ? "Stop" : "停止当前动作"'),panel.index('auto* route_row'))

    def test_stages_plugin_calibration_into_screen_without_provider_sources(self):
        source = '''#include "u1_filament_overview.h"
U1FilamentOverview::U1FilamentOverview() = default;
void U1FilamentOverview::setup(lv_obj_t* host) {
    auto make_page = [&]() {
        return host;
    };
    (void)make_page;
}
void U1FilamentOverview::show_hub() {
    refresh();
}
'''
        with tempfile.TemporaryDirectory() as temp:
            tree = Path(temp) / 'source'
            (tree / stage_module.RELATIVE).parent.mkdir(parents=True)
            (tree / stage_module.RELATIVE).write_text(source)
            output = Path(temp) / 'staged.cpp'
            stage_module.stage(tree, output)
            staged = output.read_text()
        self.assertIn('namespace plugin_inventory', staged)
        self.assertIn('http://127.0.0.1:7138/v1/calibration/action', staged)
        self.assertIn('verify_start', staged)
        self.assertIn('plugin_inventory::setup(host_)', staged)
        self.assertIn('plugin_inventory::show(hub_)', staged)
        self.assertNotIn('providers/multiACE', staged)


if __name__ == '__main__':
    unittest.main()
