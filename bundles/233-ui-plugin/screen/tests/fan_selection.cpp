// SPDX-License-Identifier: GPL-3.0-or-later
#include "fan_selection.h"
#include <array>
#include <cassert>
#include <optional>
#include <vector>

struct Tool {
    int index;
    std::optional<std::string> fan_name;
};

struct Fan {
    std::string object_name;
    int speed_percent;
    bool speed_known = true;
    bool is_controllable = true;
};

int main() {
    const std::array<Tool, 4> tools{{{0, "fan"}, {1, "fan_generic e1_fan"},
                                     {2, "fan_generic e2_fan"}, {3, "fan_generic e3_fan"}}};
    std::vector<Fan> fans{{"fan_generic exhaust_fan", 88}, {"fan_generic cavity_fan", 23}};
    for (const auto& tool : tools)
        fans.push_back({*tool.fan_name, 10 * (tool.index + 1)});

    const Tool* parked = nullptr;
    for (bool compact : {true, false}) {
        auto aux = u1_fan_reading(parked, fans, compact);
        assert(aux.speed == "23%" && aux.object == fans[1].object_name);
        for (const auto& tool : tools) {
            auto reading = u1_fan_reading(&tool, fans, compact);
            assert(reading.object == *tool.fan_name);
            assert(reading.caption.find(std::to_string(tool.index + 1)) != std::string::npos);
            assert(reading.speed == std::to_string((tool.index + 1) * 10) + "%");
        }
    }
    Tool unknown{1, std::nullopt};
    assert(u1_fan_reading(&unknown, fans, false).speed == "—");
    fans[3].speed_known = false;
    assert(u1_fan_reading(&tools[1], fans, true).speed == "—");
    fans[3].speed_known = true;
    fans[3].speed_percent = 0;
    assert(u1_fan_reading(&tools[1], fans, false).speed == "关");
    assert(u1_fan_reading(&tools[1], fans, true).speed == "0%");
    fans[3].speed_percent = 100;
    assert(u1_fan_reading(&tools[1], fans, false).speed == "100%");
    fans[3].is_controllable = false;
    assert(u1_fan_reading(&tools[1], fans, true).speed == "—");
    fans[1].speed_percent = 101;
    assert(u1_fan_reading(parked, fans, true).speed == "—");
    fans.clear();
    assert(u1_fan_reading(parked, fans, false).speed == "—");
    fans.push_back({"fan_generic e1_fan", 67});
    assert(u1_fan_reading(&tools[1], fans, true).speed == "67%");
    assert(u1_fan_reading(parked, fans, false).speed == "—");
}
