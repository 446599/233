#!/usr/bin/env python3
"""Stage the independent material and calibration UI into a separate 233 Screen build tree."""
import argparse
import subprocess
from pathlib import Path


HERE = Path(__file__).parent
RELATIVE = 'src/ui/filament/u1_filament_overview.cpp'


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError('233 Screen source differs at ' + old.splitlines()[0])
    return source.replace(old, new, 1)


def replace_optional_once(source, old, new):
    count = source.count(old)
    if count > 1:
        raise ValueError('233 Screen source has duplicate hook: ' + old.splitlines()[0])
    return source.replace(old, new, 1) if count == 1 else source


# Pinned HelixScreen presentation files only. No platform overlays or provider
# code are staged. Refuse a changed anchor rather than producing a partial page.
BASE_VIEWS = ('ui_xml/advanced_panel.xml', 'ui_xml/calibration_pid_panel.xml',
         'ui_xml/settings_panel.xml', 'src/ui/settings/ui_firmware_settings.cpp')


VIEWS = (*BASE_VIEWS, 'ui_xml/print_tune_panel.xml', 'ui_xml/components/tune_pa_row.xml',
         'include/u1_home_overview.h', 'include/ui_panel_controls.h',
         'src/ui/controls/ui_panel_controls.cpp', 'ui_xml/components/u1_controls_overview.xml',
         'ui_xml/fan_control_overlay.xml', 'ui_xml/settings_language_time_overlay.xml',
         'src/ui/settings/ui_panel_settings.cpp', 'ui_xml/settings_help_overlay.xml', 'include/ui_u1_factory_calibration.h',
         'src/ui/calibration/ui_u1_factory_calibration.cpp', 'ui_xml/u1_factory_calibration.xml', 'src/ui/home/u1_home_overview.cpp', 'ui_xml/components/u1_home_overview.xml',
         'lib/lvgl/src/indev/lv_indev.c',
         'lib/lvgl/src/widgets/slider/lv_slider.c',
         'src/application/display_manager.cpp',
         'src/system/input_settings_manager.cpp',
         'src/ui/controls/ui_fan_control_overlay.cpp',
         'src/ui/filament/ui_material_workspace.cpp',
         'ui_xml/material_workspace.xml',
         'src/ui/controls/ui_fan_dial.cpp',
         'include/moonraker_discovery_sequence.h', 'src/api/moonraker_client.cpp',
         'src/api/moonraker_discovery_sequence.cpp',
         'src/ui/calibration/ui_stepper_resonance_cal_modal.cpp',)


def stage_views(tree):
    home=tree / 'src/ui/home/u1_home_overview.cpp'
    home.write_text(replace_once(home.read_text(), 'void U1HomeOverview::setup(lv_obj_t* root) {',
        """namespace plugin_inventory { void watch_home(lv_obj_t* root); }
void U1HomeOverview::setup(lv_obj_t* root) {
    plugin_inventory::watch_home(root);"""))
    xml=tree / 'ui_xml/components/u1_home_overview.xml'
    xml.write_text(xml.read_text().replace('tool_switcher_seg_', 'u1_lane_'))
    home.write_text(replace_once(home.read_text(), '    subjects_initialized_ = true;', """
    static lv_subject_t color[4]{}, present[4]{}, colors[4]{};
    static char empty[4][8]{};
    for (int i=0;i<4;++i) {
        char id[32];
        std::snprintf(id,sizeof(id),"u1_lane_%d_color",i);
        UI_MANAGED_SUBJECT_COLOR(color[i],lv_color_hex(0),id,subjects_);
        std::snprintf(id,sizeof(id),"u1_lane_%d_has_color",i);
        UI_MANAGED_SUBJECT_INT(present[i],0,id,subjects_);
        std::snprintf(id,sizeof(id),"u1_lane_%d_colors",i);
        UI_MANAGED_SUBJECT_STRING_N(colors[i],empty[i],8,"",id,subjects_);
    }
    subjects_initialized_ = true;"""))
    paths = [tree / name for name in BASE_VIEWS]
    advanced, pid, settings, controller = [path.read_text() for path in paths]
    advanced = replace_once(advanced, '        <!-- Bed Leveling (hidden if screws_tilt_adjust not configured) -->',
        '''        <u1_settings_tile name="row_bed_mesh_view" label="热床网格" icon="grid_large" description="查看高度与平整度" height="#u1_advanced_tile_height" label_lines="2">
          <bind_flag_if_eq subject="printer_has_bed_mesh" flag="hidden" ref_value="0"/>
          <event_cb trigger="clicked" callback="on_calibration_bed_mesh"/>
        </u1_settings_tile>''')
    advanced = replace_once(advanced, 'label="热床调平" icon="grid_large" description="探测网格或调节螺钉"',
                            'label="螺钉调平" icon="grid_large" description="测量四角调整量"')
    advanced = replace_once(advanced, 'label="加热器校准" icon="heater" description="调整温控响应参数"',
                            'label="喷头 PID" icon="heater" description="校准喷头温控"')
    guide = tree / 'ui_xml/settings_help_overlay.xml'
    help_text = replace_once(guide.read_text(), '耗材：选择 ACE 和槽位，查看在用来源。',
                             '点槽位右上角编辑，点「多选」预览。')
    help_text = replace_once(help_text, '进退料：按当前槽位页面的提示操作。',
                             '料路进退与验证请打开设置中的「长度测量」。')
    guide.write_text(replace_once(help_text, '校准：从设置的「校准与诊断」进入。',
                                  '热床、喷头与振动校准请进入「校准中心」。'))
    # Two-column cards have room for eight full-width characters at 480 px.
    for original, short in (
        ('运行已配置的打印宏', '运行打印宏'),
        ('查看输出与发送指令', '查看与发送指令'),
        ('按步骤清洁堵塞喷嘴', '清理堵塞喷嘴'),
        ('任务详情与打印统计', '任务与打印统计'),
        ('管理等待中的打印任务', '管理待打印任务'),
        ('提醒、错误与设备事件', '提醒与设备事件'),
        ('查看已连接的 Spoolman', '查看 Spoolman'),
        ('重新启动打印机或屏幕', '重启打印机或屏幕'),
        ('设置可选的打印准备项', '设置打印准备项'),
        ('启用喷嘴清洁等功能', '启用喷嘴清洁等'),
        ('张紧同步带与复测原点', '张紧皮带测原点'),
        ('对齐并验证各头停靠位', '校验喷头停靠位'),
        ('精度测试与探针设置', '精度与探针设置'),
    ):
        advanced = replace_once(advanced, 'description="' + original + '"', 'description="' + short + '"')
    settings = replace_once(settings, 'description="工具头、滤芯与 U 盘"', 'description="喷头、滤芯与U盘"')
    # Place the existing U1 motor tile beside input shaping, keeping its capability gate.
    start = advanced.index('        <!-- Vertical Artifact Compensation')
    end = advanced.index('        <!-- Belt Tension', start)
    motor = replace_once(advanced[start:end], 'description="减少细密的垂直纹路"',
                         'description="减少垂直细纹"')
    anchor = '        <!-- Pressure Advance (only firmwares that can measure it; helix::pacal decides) -->'
    advanced = replace_once(advanced[:start] + advanced[end:], anchor, motor + anchor)
    settings = replace_once(settings, 'label="校准与诊断" icon="sine_wave" description="振动测试与调平"',
                            'label="校准中心" icon="sine_wave" description="热床、喷头与振动"')
    anchor = '    <lv_obj name="settings_row_network_display"'
    settings = replace_once(settings, anchor, '''    <lv_obj name="settings_row_route" width="100%" height="#u1_menu_tile_height" flex_flow="row" style_pad_all="0" style_pad_gap="#u1_card_gap" style_bg_opa="0" style_border_width="0" scrollable="false">
      <u1_settings_tile name="row_route_length" width="0" label="长度测量" icon="tune" description="ACE 料路与往返验证" callback="on_route_length_clicked"/>
    </lv_obj>
''' + anchor)
    menu = tree / 'src/ui/settings/ui_panel_settings.cpp'
    anchor = '        {"on_native_calibration_clicked",'
    source = replace_once(menu.read_text(), '''    lv_subject_copy_string(&settings_status_display_subject_,
                           display(status_int_subject("settings_brightness", 0),
                                   status_int_subject("settings_display_sleep", 0),
                                   status_int_subject("settings_has_dimming", 0) != 0)
                               .c_str());''', '''    const int brightness = status_int_subject("settings_brightness", 0);
    const int seconds = status_int_subject("settings_display_sleep", 0);
    const bool dimming = status_int_subject("settings_has_dimming", 0) != 0;
    auto summary = display(brightness, seconds, dimming);
    if (dimming && seconds > 0 && helix::ui::locale_current_language() == "zh")
        summary = std::to_string(brightness) + "% · " + std::to_string(seconds / 60) + "分休眠";
    lv_subject_copy_string(&settings_status_display_subject_, summary.c_str());''')
    menu.write_text('#include "locale_formats.h"\nnamespace helix::plugin_inventory { void open_measurement(); }\n' +
                    replace_once(source, anchor,
                        '        {"on_route_length_clicked", [](lv_event_t*) { helix::plugin_inventory::open_measurement(); }},\n' + anchor))
    # The U1 profile does not allow bed PID calibration. Use a note in place
    # of the selector, leaving all controller and printer limits intact.
    start = '                <ui_button name="btn_heater_bed"'
    if pid.count(start) != 1:
        raise ValueError('unexpected U1 bed PID selector')
    left = pid.index(start)
    right = pid.index('</ui_button>', left) + len('</ui_button>')
    if 'callback="on_pid_heater_bed"' not in pid[left:right]:
        raise ValueError('unexpected U1 bed PID handler')
    pid = pid[:left] + '''                <text_small width="0" flex_grow="1" text="本机不支持热床 PID" long_mode="wrap" style_text_align="center" style_text_color="#text_muted"/>''' + pid[right:]
    # Only change the read failure path. An unsuccessful refresh keeps the
    # last list available for inspection but never enables Apply.
    controller = replace_once(controller, '''        if (!error.empty()) {
            lv_subject_set_int(&ready_, 0);
            lv_subject_copy_string(&status_, error.c_str());
            return;
        }''', '''        if (!error.empty()) {
            lv_subject_set_int(&ready_, 0);
            const bool service_error = error.find("PAXX") != std::string::npos ||
                error.find("PAxx") != std::string::npos || error.find("502") != std::string::npos;
            const std::string reason = service_error ? "设置服务暂不可用" : "读取设备设置失败";
            const std::string note = settings_.empty() ? " · 点右上角刷新重试" : " · 缓存只读，请刷新";
            lv_subject_copy_string(&status_, (reason + note).c_str());
            return;
        }''')
    for path, value in zip(paths, (advanced, pid, settings, controller)):
        path.write_text(value)
    # In the 480px profile the default 33% puts the time zone list against
    # the right edge. Keep the same alignment for all three selectors.
    clock = tree / 'ui_xml/settings_language_time_overlay.xml'
    text = clock.read_text()
    for name in ('row_language', 'row_timezone', 'row_time_format'):
        tag = f'<setting_dropdown_row name="{name}"'
        text = replace_once(text, tag, tag + ' dropdown_width="61%"')
    clock.write_text(text)
    for patch in ('u1_resonance.patch', 'compact_views.patch', 'fan_readout.patch', 'u1_controls.patch',
                  'u1_discovery.patch', 'u1_motor_entry.patch'):
        subprocess.run(['git', 'apply', '--no-index', str((HERE / patch).resolve())],
                       cwd=tree, check=True)
    (tree / 'include/u1_phase_status.h').write_bytes((HERE / 'u1_phase_status.h').read_bytes())
    (tree / 'include/u1_fan_readout.h').write_bytes((HERE / 'u1_fan_readout.h').read_bytes())


def stage(tree, dest):
    source = (tree / RELATIVE).read_text()
    if 'void U1FilamentOverview::layout_hub()' in source:
        # Keep construction, observers, card sizing, native lane resolution and the
        # color picker intact. Only replace the action/secondary page hooks.
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / RELATIVE
            path.parent.mkdir(parents=True)
            path.write_text(source)
            subprocess.run(['git','apply','--no-index',str((HERE / 'native_hub.patch').resolve())],
                           cwd=tmp,check=True)
            source = path.read_text()
        source = replace_once(source,
            'if (card.connected && !card.empty && slot->color_rgb != kAmsDefaultSlotColor)',
            'if (card.connected && (!card.empty || route.ace < 0) && '
            '(slot->color_rgb != kAmsDefaultSlotColor || !slot->color_name.empty()))')
        source = replace_once(source,
            'unit->serial_number != edit_serial_ || selection >= edit_materials_.size()) {',
            """unit->serial_number != edit_serial_ || selection >= edit_materials_.size() ||
        (target >= 0 && target < 4 &&
         (info.path_held(target) || !backend->lane_records_ready() ||
          (info.head_focused_inventory && backend->head_source_slot(target, info) != target) ||
          material_workspace::head_physical_source(backend, target).has_value()))) {""")
        if 'hub_ = make_page();' in source:
            raise ValueError('ambiguous native hub construction')
    else:
        source = replace_once(source, 'void U1FilamentOverview::show_hub() {',
                              'void U1FilamentOverview::show_hub() {\n    plugin_inventory::show(hub_);')
    source = replace_once(source, '#include "u1_filament_overview.h"', '''#include "u1_filament_overview.h"
#include "core/http_executor.h"
#include "core/static_panel_registry.h"
#include "overlay_base.h"
#include "ui_panel_common.h"
#include "config.h"
#include <functional>
#include "hv/requests.h"
#include "locale_formats.h"
#include "ui_modal.h"
#include <algorithm>
#include <map>
#include <vector>''')
    source = replace_once(source, 'U1FilamentOverview::U1FilamentOverview() = default;',
                          (HERE / 'readonly_panel.inc').read_text() + (HERE / 'native_hub.inc').read_text() +
                          '\nU1FilamentOverview::U1FilamentOverview() = default;')
    source = replace_once(source, '    auto make_page = [&]() {',
                          '    hub_ = plugin_inventory::setup(host_);\n    auto make_page = [&]() {')
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(source)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_tree', type=Path)
    parser.add_argument('output', type=Path, help='output .cpp in a separate build tree')
    parser.add_argument('--with-views', action='store_true',
                        help='stage U1 settings and calibration views in the private build tree')
    args = parser.parse_args()
    if args.with_views:
        stage_views(args.source_tree)
    stage(args.source_tree, args.output)
