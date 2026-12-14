// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "hv/json.hpp"
#include <cmath>
#include <optional>
#include <string>

namespace helix::ui {

// U1 2.2 exposes the same calibration object under the legacy name as well.
// A preference, valid tables and a completed run are three distinct facts.
struct U1PhaseStatus {
    using Json = nlohmann::json;
    std::string state, error;
    std::optional<bool> valid, automatic;
    bool idle = false;

    static std::string text(const Json& row, const char* name) {
        auto it = row.find(name);
        return it != row.end() && it->is_string() ? it->get<std::string>() : "";
    }
    static std::optional<bool> flag(const Json& row, const char* name) {
        auto it = row.find(name);
        if (it != row.end() && it->is_boolean())
            return it->get<bool>();
        return std::nullopt;
    }
    static std::string reason(const std::string& raw) {
        auto detail = Json::parse(raw, nullptr, false);
        auto message = text(detail, "msg");
        if (message.empty())
            message = raw;
        auto code = text(detail, "coded");
        if (message.find("accelerometer is unavailable") != std::string::npos)
            message = "加速度传感器不可用";
        if (message.find("requires IDLE") != std::string::npos)
            message = "请等待设备回到待机状态";
        if (!code.empty())
            message = code + "  " + message;
        // Limit the length of firmware diagnostics without cutting a UTF-8 character.
        if (message.size() > 240) {
            size_t n = 240;
            while (n && (static_cast<unsigned char>(message[n]) & 0xc0) == 0x80)
                --n;
            message.resize(n);
            message += "…";
        }
        return message;
    }
    static U1PhaseStatus read(const Json& values) {
        const Json empty = Json::object();
        auto row = [&](const char* key) -> const Json& {
            auto it = values.find(key);
            return it != values.end() && it->is_object() ? *it : empty;
        };
        U1PhaseStatus result;
        const auto& phase = row("stepper_resonance_calibrate");
        result.state = text(phase, "state");
        result.valid = flag(phase, "calibration_valid");
        result.automatic = flag(phase, "auto_enable");
        if (result.state == "failed")
            result.error = reason(text(phase, "error"));
        const auto& motion = row("motion_report");
        auto stopped = [&](const char* name) {
            auto it = motion.find(name);
            return it != motion.end() && it->is_number() && std::abs(it->get<double>()) < 0.0001;
        };
        const auto& manager = row("machine_state_manager");
        auto action = manager.find("action_code");
        const auto timeout = text(row("idle_timeout"), "state");
        result.idle = (timeout == "Idle" || timeout == "Ready") &&
                      action != manager.end() && (*action == 0 || *action == "IDLE") &&
                      flag(row("pause_resume"), "is_paused") == false &&
                      stopped("live_velocity") && stopped("live_extruder_velocity");
        return result;
    }
    bool running() const { return state == "homing" || state == "calibrating"; }
    bool can_start() const {
        return idle && (state == "idle" || state == "completed" || state == "failed");
    }
    bool can_change(bool enable) const {
        return can_start() && valid == true && automatic == !enable;
    }
    std::string summary() const {
        std::string data = !valid ? "未知" : *valid ? "有效" : "未校准";
        std::string pref = !automatic ? "未知" : *automatic ? "开启" : "关闭";
        return "校准数据  " + data + "     自动启用  " + pref;
    }
    std::string description() const {
        if (state == "homing")
            return "正在回零并准备打印头，请勿触碰设备。";
        if (state == "calibrating")
            return "正在测量 X / Y 轴共振，离开页面不会停止校准。";
        if (state == "failed")
            return error.empty() ? "校准失败，请检查设备。" : "校准失败  " + error;
        if (state != "idle" && state != "completed")
            return "未收到有效的校准状态。";
        if (!valid)
            return "当前固件未提供校准数据的有效状态。";
        if (!*valid)
            return state == "completed" ? "测量已结束，未读到有效的双轴校准数据。"
                                        : "请先完成 X / Y 轴校准，成功后自动保存并启用。";
        if (!automatic)
            return "已保存双轴数据，未收到自动启用状态。";
        return *automatic ? "已有双轴校准数据，回零后自动启用补偿。"
                          : "已保存双轴数据，自动补偿已关闭。";
    }
};
} // namespace helix::ui
