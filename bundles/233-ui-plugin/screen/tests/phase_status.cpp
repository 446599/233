// SPDX-License-Identifier: GPL-3.0-or-later
#include "u1_phase_status.h"
#include <cassert>

struct U1FactoryCalibration {
    bool read_busy_=false, eligible_=false, motion_=false, parked_=false;
    bool reference_=false, positioned_=false, verified_=false;
    int machine_=-1, step_=0;
    std::string kind_="noise", homed_;
    std::optional<bool> pending_auto_;
    std::optional<double> xpos_, starting_x_, candidate_;
    helix::ui::U1PhaseStatus phase_;
    bool allowed(const std::string& key) const;
};
#include "phase_gate.inc"

int main() {
    using Status = helix::ui::U1PhaseStatus;
    auto snapshot = Status::Json::parse(R"({
        "stepper_resonance_calibrate":{"state":"idle","error":"","auto_enable":true,"calibration_valid":false},
        "machine_state_manager":{"main_state":0,"action_code":0},
        "pause_resume":{"is_paused":false},"idle_timeout":{"state":"Idle"},
        "motion_report":{"live_velocity":0.0,"live_extruder_velocity":0.0}
    })");
    auto read = [&] { return Status::read(snapshot); };
    auto& phase = snapshot["stepper_resonance_calibrate"];
    assert(read().can_start() && !read().can_change(false));
    assert(read().summary().find("未校准") != std::string::npos);
    for (auto step : {"homing", "calibrating"}) {
        phase["state"] = step;
        assert(read().running() && !read().can_start());
    }
    phase["state"] = "completed";
    assert(read().description().find("未读到有效") != std::string::npos);
    phase["calibration_valid"] = true;
    assert(read().can_change(false) && !read().can_change(true));
    phase["auto_enable"] = false;
    assert(read().can_change(true) && !read().can_change(false));
    snapshot["motion_report"]["live_velocity"] = 1;
    assert(!read().can_start() && !read().can_change(true));
    snapshot["motion_report"]["live_velocity"] = 0;
    snapshot["pause_resume"]["is_paused"] = true;
    assert(!read().can_start());
    snapshot["pause_resume"]["is_paused"] = false;
    snapshot["machine_state_manager"]["action_code"] = 1;
    assert(!read().can_start());
    snapshot["machine_state_manager"]["action_code"] = 0;
    phase["state"] = "failed";
    phase["error"] = R"({"coded":"0003-0522-0006-0020","msg":"Phase calibration accelerometer is unavailable"})";
    assert(read().description().find("0003-0522-0006-0020  加速度传感器不可用") != std::string::npos);
    phase = {{"state", "idle"}};
    assert(read().can_start() && !read().valid && !read().can_change(false));
    phase["calibration_valid"] = "false";
    phase["auto_enable"] = 1;
    assert(!read().valid && !read().automatic);
    U1FactoryCalibration page;
    assert(page.allowed("refresh") && !page.allowed("noise"));
    page.machine_=0;
    page.eligible_=true;
    assert(!page.allowed("noise") && !page.allowed("auto_on"));
    page.phase_=read();
    assert(page.allowed("noise"));
    page.motion_=true;
    assert(!page.allowed("noise"));
    page.motion_=false;
    page.eligible_=false;
    assert(!page.allowed("noise"));
    page.eligible_=true;
    page.machine_=14;
    assert(!page.allowed("noise"));
    page.machine_=0;
    phase = nullptr;
    page.phase_=read();
    assert(!page.allowed("noise") && !page.allowed("auto_off"));
    assert(!read().can_start());
    assert(!Status::read({}).can_start());
}
