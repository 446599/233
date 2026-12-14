"""Native U1 material screen, using the pinned view and the actual C++ helpers."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from stage import RELATIVE, stage

PIN = '4edbd50feb36e47d072b5cd4e516b9792b8b4ea9:02-屏幕层/233-screen/'


def pinned(name):
    return subprocess.check_output(['git', 'show', PIN + name], cwd=HERE)


class NativeHubTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        src = self.root / RELATIVE
        src.parent.mkdir(parents=True)
        src.write_bytes(pinned(RELATIVE))
        stage(self.root, self.root / 'hub.cpp')
        self.staged = (self.root / 'hub.cpp').read_text()

    def test_real_setup_reaches_original_cards_and_observers(self):
        body = self.staged.split('void U1FilamentOverview::setup(', 1)[1].split(
            'void U1FilamentOverview::observe()', 1)[0]
        self.assertEqual(body.count('hub_ = plugin_inventory::setup(host_);'), 1)
        self.assertNotIn('return;', body.split('plugin_inventory::setup(host_);')[1].split(
            'mode_bar_ = make_box')[0])
        for marker in ('"按 ACE"', '"按喷头"', 'u1_filament_card_pencil', 'card.fill',
                       'build_edit_page();', 'build_color_page();', 'layout_hub();', 'observe();'):
            self.assertIn(marker, body)
        self.assertIn('plugin_inventory::native_action', body)
        self.assertNotIn('self->on_action_eject()', body)
        self.assertIn('u1_filament::inventory_view(info,', self.staged)
        self.assertIn('make_soft_button(hub_,"多选"', body)
        self.assertNotIn('make_soft_button(edit_menu_', body)
        self.assertNotIn('open_tool(hub_,6', self.staged)
        layout = self.staged.split('void U1FilamentOverview::layout_hub()',1)[1].split(
            'void U1FilamentOverview::style_card_like',1)[0]
        self.assertIn('row_x + row_w - multi_w, toolbar_y',layout)
        self.assertIn('row_w - mode_w - multi_w - 2 * kCardGap',layout)
        self.assertIn('lv_obj_set_hidden(multi, external_only_)',layout)
        for method, end in [('build_color_page', 'cancel_color_layout_timer')]:
            def section(source):
                return source.split('void U1FilamentOverview::'+method+'(', 1)[1].split(
                    'void U1FilamentOverview::'+end+'(', 1)[0]
            self.assertEqual(section(self.staged), section(pinned(RELATIVE).decode()))

    def test_inline_multi_keeps_native_cards_and_isolates_actions(self):
        text = self.staged
        toggle = text.split('panel.preview_item=make_soft_button', 1)[1].split('},this);', 1)[0]
        self.assertIn('p.picking=!p.picking;', toggle)
        self.assertIn('self->apply_hub_data();', toggle)
        for forbidden in ('open_tool', 'show_page', 'paint(', 'show_hub(', 'select_group('):
            self.assertNotIn(forbidden, toggle)
        self.assertNotIn('panel.calibration_view || panel.mode || panel.picking', text)
        self.assertNotIn('preview_color', text)
        self.assertIn('if (p.hub && p.mode==0)', text)
        tap = text.split('void U1FilamentOverview::select_card(', 1)[1].split('selected_card_ = index;',1)[0]
        self.assertIn('panel.preview.toggle(port,t.slot,t.key)', tap)
        self.assertIn('apply_hub_data();', tap)
        self.assertTrue(tap.strip().endswith('return;\n    }'))
        pencil = text.split('void U1FilamentOverview::show_edit_menu(',1)[1].split('open_edit();',1)[0]
        self.assertIn('if (plugin_inventory::controller(hub_)->picking) return;',pencil)
        footer = text.split('const char* action_names[]',1)[1].split('const auto* card=self->selected_slot()',1)[0]
        self.assertIn('if (panel.picking)', footer)
        self.assertIn('plugin_inventory::picked_action(self->hub_,idx)', footer)
        self.assertIn('{"进料", "从喷头退出", "退出 ACE", "烘干"}',text)
        self.assertNotIn('清本页',text)
        self.assertNotIn('reviewing',text)
        self.assertIn('available=choices.available();',text)
        self.assertIn('panel->batch.current().at("body")!=body',text)
        self.assertIn('++panel->view_generation;',text)
        self.assertIn('if (active->batch.running()) check_batch(active);',text)
        self.assertIn('if (panel.batch.running()) return;',text)
        self.assertIn('if (panel.batch.running()) available.fill(false);',text)
        self.assertIn('active->picking!=picked || active->view_generation!=generation', text)
        self.assertTrue(footer.strip().endswith('return;\n                    }'))
        self.assertIn('if (p->picking) return;',text)
        self.assertIn('lv_color_hex(0xe02028)',text)
        self.assertIn('multi ? red : kPrimary()',text)
        self.assertIn('multi?"check":"pencil"',text)
        self.assertIn('sync_preview(active->preview,data);',text)

    def test_manual_ace_label_uses_verified_web_record(self):
        text = self.staged.split('void U1FilamentOverview::save_edit()')[1].split(
            'bool U1FilamentOverview::head_can_unload')[0]
        branch = text.split('if (const auto bay=multiace::bay_of(target))')[1].split(
            'if (updated->material == slot->material')[0]
        self.assertIn('plugin_inventory::sync_label', branch)
        self.assertNotIn('lv_tick_elaps(panel.last_update)', branch)
        self.assertIn('live.identity()==t.identity()',self.staged)
        self.assertIn('check.at("color")==body["color"]',self.staged)
        self.assertIn('return;', branch)
        self.assertNotIn('commit_slot_edit', branch)
        self.assertIn('7126/api/slot-override', self.staged)
        self.assertNotIn('slot-override/sync', self.staged)
        self.assertIn('同步网页', self.staged)
        self.assertEqual(self.staged.count('HTTP_POST'), 2)

    def test_measurement_suggests_mapped_head_only_when_selecting_route(self):
        self.assertIn('if (!route_locked) suggest_route_head(panel);', self.staged)
        method = self.staged.split('void suggest_route_head(',1)[1].split(
            'void calibration_page(',1)[0]
        self.assertIn('unit.value("upstream_index",-1)', method)
        self.assertIn('multiace::bay_global(ace,panel.selected_slot)', method)
        self.assertIn('panel.selected_head=slot->mapped_tool', method)
        self.assertIn('panel.selected_head=panel.selected_slot', method)
        self.assertIn('if (!panel.suggest_head) return;', method)

    def test_measurement_result_keeps_save_scope_and_action_on_one_row(self):
        page = self.staged.split('void calibration_page(', 1)[1].split('// Persistent 480x320', 1)[0]
        self.assertLess(page.index('if (halted && !moving)'), page.index('else if (has_result)'))
        result = page.split('else if (has_result)', 1)[1].split('} else if (state == "feed_paused"', 1)[0]
        self.assertIn('calibration_route_button(save_row,', result)
        self.assertIn('action_button(save_row,', result)
        self.assertIn('calibration_body(panel, "apply", {{"scope", panel.selected_scope}})', result)
        self.assertIn('if (state == "complete")', result)
        self.assertEqual(result.count('calibration_body(panel, "verify_start")'), 1)
        self.assertLess(result.index('calibration_body(panel, "reset")'), result.index('calibration_apply'))
        self.assertLess(result.index('calibration_body(panel, "reset")'), result.index('feedback();'))
        modal = self.staged.split('else if (action == "apply")', 1)[1].split('else if (action == "cancel")', 1)[0]
        self.assertIn('payload->body.value("scope", "") == "ace"', modal)
        self.assertIn('保存到整台 ACE', modal)
        self.assertIn('仅保存到当前槽位', modal)

    def test_verification_jogs_do_not_offer_cancel_twice(self):
        page = self.staged.split('void calibration_page(', 1)[1].split('// Persistent 480x320', 1)[0]
        self.assertIn('adjusting ? "cancel" : verify ? "verify_pause" : "stop"', page)
        moving = page.split('if (moving) {', 1)[1].split('return;', 1)[0]
        self.assertLess(moving.index('if (!adjusting)'), moving.index('calibration_body(panel, "cancel")'))
        self.assertIn('{"feed_jogging", {"进料微调中"', page)

    def test_color_identity_empty_slot_and_route_with_real_cpp(self):
        native = (HERE / 'native_hub.inc').read_text()
        view = (HERE / 'readonly_panel.inc').read_text()
        cpp = r"""
#include <array>
#include <memory>
#include <algorithm>
#include <vector>
#include <cassert>
#include <json.hpp>
#include <optional>
#include <string>
using Json = nlohmann::json;
struct Config {
    Json data=Json::object();
    bool ok=true;
    static Config* get_instance(){static Config cfg; return &cfg;}
    std::string df() const {return "/printer/";}
    template<class T> T get(std::string path,T def){return data.contains(path)?data[path]:def;}
    template<class T> void set(std::string path,T value){data[path]=value;}
    bool save(){return ok;}
};
void ui_notification_info(const char*,const char*) {}
struct Card {
    bool connected=true,has_color=false,has_weight=false,current=false;
    bool source_unknown=false,editable=true,empty=false;
    int ace=2;
    uint32_t color_rgb=0;
    std::string type="未识别";
};
"""
        cpp += view[view.index('struct SlotPreview {'):view.index('// Older screen adapters')]
        cpp += view[view.index('void sync_preview('):view.index('struct Panel {')]
        cpp += view[view.index('const Json& item_at('):view.index('void set_caption(')]
        cpp += native[native.index('struct Target {'):native.index('Target target(')]
        cpp += native[native.index('std::string label_path('):native.index('void open_tool(')]
        for name in ('base.h', 'format.h', 'format-inl.h'):
            (self.root/name).write_bytes(pinned('lib/spdlog/include/spdlog/fmt/bundled/'+name))
        (self.root/'post.inc').write_text(view[view.index('void post_action('):view.index('void style_control(')])
        (self.root/'picked.inc').write_text(native[native.index('struct PickedTargets {'):native.index('void native_action(')])
        cpp += (HERE/'tests/picked_actions.cpp').read_text()
        cpp += r"""
int main() {
    Json slot={{"slot",0},{"state","ready"},{"material",""},{"color",nullptr},
               {"eject_locked",false},{"loaded_heads",Json::array()}};
    Json box={{"jack","J1"},{"state","online"},{"slots",Json::array({slot})},
              {"unit",{{"key","unit-one"},{"upstream_index",2},{"has_dryer",true}}}};
    Json head={{"head",0},{"state","empty"},{"ace_driven",true}};
    Json d={{"health","live"},{"print_state","standby"},{"operation",{{"active",nullptr}}},
            {"calibration",{{"state","idle"}}},{"hubs",Json::array({box})},{"heads",Json::array({head})}};
    test_actions(d);
    auto read=[&]{return resolve(d,2,0,0,false);};
    const auto t=read();
    SlotPreview picked;
    assert(pick_port(t)==0 && pick_port(Target{})==-1);
    picked.toggle(pick_port(t),t.slot,t.key);
    picked.toggle(1,2,"other");
    assert(picked.count()==2 && picked.selected(0,0) && picked.selected(1,2));
    picked.toggle(1,2,"other");
    assert(picked.count()==1 && !picked.selected(1,2));
    picked.toggle(0,3,t.key);
    sync_preview(picked,d);
    assert(picked.count()==1 && picked.selected(0,0));
    auto changed=d;
    changed["hubs"][0]["unit"]["upstream_index"]=3;
    sync_preview(picked,changed);
    assert(picked.count()==1 && pick_port(resolve(changed,3,0,0,false))==0);
    changed["hubs"][0]["unit"]["key"]="replacement";
    sync_preview(picked,changed);
    assert(!picked.count());
    picked.toggle(0,0,t.key);
    changed=d;
    changed["hubs"][0]["slots"][0]["state"]="empty";
    sync_preview(picked,changed);
    assert(!picked.count() && pick_port(resolve(changed,2,0,0,false))==-1);
    picked.toggle(0,0,t.key);
    sync_preview(picked,Json());
    assert(!picked.count());
    for (int i=0;i<4;++i) for (int j=0;j<4;++j) picked.toggle(i,j,"box");
    assert(picked.count()==16 && picked.list(3)=="1 2 3 4");
    picked.toggle(0,2,"new");
    assert(picked.count()==13 && picked.list(0)=="3");
    assert(t.enabled[0] && t.ace==2 && t.jack=="J1" && !t.loaded);
    assert(resolve(d,0,0,0,false).key.empty());
    assert(command_current(d,t.body("load")));
    d["calibration"]["state"]="feed_paused";
    assert(!read().enabled[0] && !command_current(d,t.body("load")));
    d["calibration"]["state"]="idle";
    d["hubs"][0]["unit"]["key"]="other";
    assert(!command_current(d,t.body("load")));
    d["hubs"][0]=box;
    d["hubs"].push_back(box);
    assert(read().key.empty());
    d["hubs"].erase(1);
    Card lane; lane.type="PLA";lane.has_color=true;lane.color_rgb=0xae5b3fu;
    decorate(lane,t);
    assert(lane.has_color && lane.color_rgb==0xae5b3fu);
    auto draw=[&]{Card c;decorate(c,read());return c;};
    assert(!draw().has_color);
    for (const auto css:{"#ffffff","#000000","#808080","#307Fe2"}) {
        d["hubs"][0]["slots"][0]["color"]=css;
        auto c=draw();
        assert(c.has_color && c.color_rgb==*parse_swatch(css));
    }
    assert(!parse_swatch("black") && !parse_swatch("#12__56") && !parse_swatch("#abcdef01"));
    d["hubs"][0]=box;
    assert(save_label(t,"PETG",0xf55a74u));
    assert(draw().type=="PETG" && draw().color_rgb==0xf55a74u);
    d["web_labels"]["2_0"]={{"ace",2},{"slot",0},{"material","PLA"},{"color","#000000"}};
    assert(draw().type=="PLA" && draw().has_color && draw().color_rgb==0);
    d["web_labels"]["2_0"]["ace"]=1;
    assert(draw().type=="PETG" && draw().color_rgb==0xf55a74u);
    d.erase("web_labels");
    Config::get_instance()->ok=false;
    assert(!save_label(t,"PLA",0u));
    assert(draw().type=="PETG" && draw().color_rgb==0xf55a74u);
    Config::get_instance()->ok=true;
    d["hubs"][0]["unit"]["key"]="different";
    assert(!draw().has_color);
    d["hubs"][0]=box;
    d["hubs"][0]["slots"][0]["rfid"]={{"uid","new"}};
    assert(!draw().has_color);
    d["hubs"][0]=box;
    d["hubs"][0]["slots"][0]["state"]="unknown";
    clear_removed_labels(d);
    assert(!draw().has_color && draw().type=="未知");
    d["hubs"][0]=box;
    assert(draw().has_color);
    d["hubs"][0]["slots"][0]["state"]="empty";
    clear_removed_labels(d);
    assert(!draw().has_color && draw().type=="无耗材");
    d["hubs"][0]=box;
    assert(!draw().has_color);
}
"""
        (self.root / 'json.hpp').write_bytes(pinned('lib/libhv/cpputil/json.hpp'))
        (self.root / 'check.cpp').write_text(cpp)
        subprocess.run(['c++', '-std=c++17', '-I.', 'check.cpp', '-o', 'check'],
                       cwd=self.root, check=True)
        subprocess.run(['./check'], cwd=self.root, check=True)


if __name__ == '__main__':
    unittest.main()
