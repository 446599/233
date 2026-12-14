// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "ui_observer_guard.h"
#include "subject_managed_panel.h"

#include <string>

namespace helix {

class PrinterState;

// The fan overlay offers the model fan of the mounted tool and the bed
// auxiliary fan. A loaded filament or the last extruder is not a mount.
struct U1FanReading {
    std::string object;
    std::string caption;
    std::string speed;
};

template <class Tool, class Fans>
U1FanReading u1_fan_reading(const Tool* tool, const Fans& fans, bool compact) {
    U1FanReading out;
    if (!tool) {
        out.object = "fan_generic cavity_fan";
        out.caption = compact ? "辅助扇" : "热床辅助风扇";
    } else {
        const auto number = std::to_string(tool->index + 1);
        out.object = tool->fan_name.value_or("");
        out.caption = compact ? number + "号扇" : number + " 号喷头 · 模型风扇";
    }
    out.speed = "—";
    for (const auto& fan : fans) {
        if (!out.object.empty() && fan.object_name == out.object && fan.is_controllable &&
            fan.speed_known && fan.speed_percent >= 0 && fan.speed_percent <= 100) {
            out.speed = !compact && fan.speed_percent == 0
                          ? "关" : std::to_string(fan.speed_percent) + "%";
            break;
        }
    }
    return out;
}

// Each screen owns its subjects and subscriptions. The home screen can be
// rebuilt without leaving the control screen bound to freed state.
class U1FanReadout {
  public:
    void init(SubjectManager& subjects, bool compact);
    void watch(PrinterState& printer);
    void stop();

  private:
    void rebind();
    void refresh();

    PrinterState* printer_ = nullptr;
    bool compact_ = false;
    lv_subject_t caption_{};
    lv_subject_t speed_{};
    char caption_buffer_[80]{};
    char speed_buffer_[12]{};
    SubjectLifetime speed_lifetime_;
    ObserverGuard mounted_, topology_, discovery_, reported_;
};

} // namespace helix
