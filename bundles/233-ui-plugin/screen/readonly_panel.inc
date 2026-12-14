// SPDX-License-Identifier: GPL-3.0-or-later
// Included by the staged 233 Screen inventory, not by MultiACE.
namespace plugin_inventory {
using Json = nlohmann::json;
// Physical slot selection. No upstream indexes or commands survive a redraw.
struct SlotPreview {
    std::array<std::string,4> keys{};
    std::array<unsigned,4> masks{};
    void sync(int port, const std::string& key, unsigned ready) {
        if (key.empty() || key != keys[port]) masks[port] = 0;
        keys[port] = key;
        masks[port] &= ready;
    }
    void toggle(int port, int slot, const std::string& key) {
        if (port<0 || port>=4 || slot<0 || slot>=4 || key.empty()) return;
        if (keys[port]!=key) masks[port]=0;
        keys[port]=key;
        masks[port] ^= 1u << slot;
    }
    bool selected(int port, int slot) const { return masks[port] & (1u << slot); }
    int count() const {
        int n = 0;
        for (int j=0;j<4;++j) for (int i=0;i<4;++i) n += selected(j,i);
        return n;
    }
    std::string list(int port) const {
        std::string slots;
        for (int i=0;i<4;++i) if (selected(port,i)) {
            if (!slots.empty()) slots += " ";
            slots += std::to_string(i+1);
        }
        return slots.empty() ? "-" : slots;
    }
};

// Older screen adapters publish "stop" for idle, cooling and fault. The
// Moonraker read is only needed while the legacy dryer panel is visible.
// Never join by array position or use the extra response to change routing.
bool needs_dryer_detail(const Json& data, const std::string& jack) {
    if (jack.empty() || !data.is_object() || data.value("health","")!="live") return false;
    for (const auto& hub : data.value("hubs",Json::array())) {
        if (!hub.is_object() || hub.value("jack","")!=jack || hub.value("state","")!="online") continue;
        const auto unit=hub.value("unit",Json());
        const auto dry=hub.value("dryer",Json());
        return unit.is_object() && unit.value("has_dryer",false) && !unit.value("key","").empty()
            && dry.is_object() && !dry.contains("phase");
    }
    return false;
}

void add_dryer_detail(Json& data, const std::string& jack, const Json& rows) {
    if (!rows.is_array() || !needs_dryer_detail(data,jack)) return;
    for (auto& hub : data.at("hubs")) {
        if (hub.value("jack","")!=jack) continue;
        const auto& unit=hub.at("unit");
        const auto index=unit.value("upstream_index",-1);
        if (index<0) return;
        const auto key=unit.at("key").get<std::string>();
        const Json* matched=nullptr;
        for (const auto& row : rows) {
            if (!row.is_object()) return;
            const bool same_uid=row.value("unit_key","")==key;
            const bool same_index=row.value("idx",-1)==index;
            if (same_uid!=same_index) return;
            if (!same_uid) continue;
            if (matched) return;
            matched=&row;
        }
        if (!matched || matched->value("protocol","")!="ace2k" ||
            !matched->value("connected",false) || !matched->value("unit_present",false) ||
            matched->value("unit_removed",true) || matched->value("fw_hold",true)) return;
        const auto& row=*matched;
        const auto raw=row.value("dryer_status",Json());
        if (!raw.is_object()) return;
        auto dry=hub.at("dryer");
        const auto phase=raw.value("state","");
        const auto status=raw.value("status","");
        const auto zero=[](const Json& x) {
            return x.contains("target_temp") && x["target_temp"].is_number() && x["target_temp"]==0;
        };
        // Both responses must agree before showing the Start control.
        if (phase=="fault" || !raw.value("fault","").empty()) dry["phase"]="fault";
        else if (phase=="cooldown") dry["phase"]="cooldown";
        else if ((phase=="starting" || phase=="heating") && status=="drying")
            dry["phase"]=phase;
        else if (phase=="idle" && status=="stop" && row.value("status","")=="ready" &&
                 dry.value("status","")=="stop" && !dry.value("running",true) && zero(raw) && zero(dry))
            dry["phase"]="idle";
        else return;
        dry["running"]=dry["phase"]=="starting" || dry["phase"]=="heating";
        auto number=[](const Json& src,const char* field,double low,double high)->Json {
            const auto v=src.value(field,Json());
            return v.is_number() && v>=low && v<=high ? v : Json();
        };
        dry["target_temp"]=number(raw,"target_temp",0,150);
        dry["remain_time"]=number(raw,"remain_time",0,86400);
        dry["temp"]=number(row,"temp",-40,150);
        dry["humidity"]=number(row,row.contains("humidity_effective")?"humidity_effective":"humidity",0,100);
        hub["dryer"]=std::move(dry);
        return;
    }
}

// Keep the preview anchored to physical jacks when ACE indexes change.
void sync_preview(SlotPreview& preview, const Json& data) {
    for (int port=0; port<4; ++port) {
        if (!preview.masks[port]) continue;
        unsigned ready=0;
        std::string key;
        try {
            const auto& boxes=data.at("hubs");
            const auto& box=boxes.at(port);
            const auto& unit=box.at("unit");
            const auto jack="J"+std::to_string(port+1);
            if (data.at("health")=="live" && box.at("state")=="online" && box.at("jack")==jack) {
                key=unit.at("key").get<std::string>();
                const auto& rows=box.at("slots");
                for (int i=0;i<4 && i<static_cast<int>(rows.size());++i) {
                    const auto& row=rows.at(i);
                    if (row.is_object() && row.value("slot",-1)==i && row.value("state","")=="ready")
                        ready|=1u<<i;
                }
            }
        } catch (const Json::exception&) { ready=0; }
        preview.sync(port,key,ready);
    }
}

// A reply with HTTP 202 is only a receipt. A subsequent material frame
// must confirm BOTH that exact operation and the requested physical result.
struct SlotBatch {
    std::vector<Json> steps;
    size_t next=0;
    Json receipt;
    uint32_t sent=0;
    bool running() const { return next<steps.size(); }
    const Json& current() const { return steps.at(next); }
};

enum class BatchResult { Waiting, Done, Stop };

bool receipt_matches(const Json& step,const Json& op) {
    try {
        const auto& cmd=step.at("body");
        const auto& target=op.at("target");
        if (!op.at("id").is_number_integer() || !op.at("started_at").is_number()) return false;
        for (auto field:{"jack","slot","action"})
            if (target.at(field)!=cmd.at(field)) return false;
        if (cmd.at("action")=="eject")
            return target.at("unit_key")==cmd.at("unit_key") &&
                   target.at("upstream_index")==step.at("ace") && target.at("heads")==step.at("loaded");
        return target.at("head")==cmd.at("head");
    } catch (const Json::exception&) { return false; }
}

BatchResult batch_result(const SlotBatch& batch,const Json& frame,uint32_t elapsed) {
    if (!batch.running() || elapsed>315000) return BatchResult::Stop;
    try {
        const auto& step=batch.current();
        const auto& cmd=step.at("body");
        const auto& receipt=batch.receipt;
        const auto& status=frame.at("operation");
        const bool busy=!status.at("active").is_null();
        const auto& op=status.at(busy?"active":"last");
        if (frame.at("health")!="live" || !receipt_matches(step,op) ||
            op.at("id")!=receipt.at("id") || op.at("started_at")!=receipt.at("started_at"))
            return BatchResult::Stop;
        const auto& box=frame.at("hubs").at(step.at("port").get<int>());
        if (box.at("state")!="online" || box.at("jack")!=cmd.at("jack") ||
            box.at("unit").at("key")!=cmd.at("unit_key") ||
            box.at("unit").at("upstream_index")!=step.at("ace")) return BatchResult::Stop;
        if (busy) return BatchResult::Waiting;
        if (op.at("ok")!=true) return BatchResult::Stop;
        const auto& row=box.at("slots").at(cmd.at("slot").get<int>());
        if (row.at("slot")!=cmd.at("slot")) return BatchResult::Stop;
        const bool clear=row.at("loaded_heads")==Json::array();
        if (cmd.at("action")=="eject") {
            if (op.at("state")!="inlet_empty" || op.at("outcome")!="inlet_empty")
                return BatchResult::Stop;
            for (const auto& h:step.at("loaded"))
                if (frame.at("heads").at(h.get<int>()).at("presence")!=false)
                    return BatchResult::Waiting;
            return clear && row.at("state")=="empty" ? BatchResult::Done : BatchResult::Waiting;
        }
        if (op.at("state")!="submitted") return BatchResult::Stop;
        const int head=cmd.at("head").get<int>();
        const auto& h=frame.at("heads").at(head);
        if (h.at("head")!=head || h.at("ace_driven")!=true) return BatchResult::Stop;
        const Json source={{"jack",cmd.at("jack")},{"slot",cmd.at("slot")}};
        if (!h.at("source").is_null() && h.at("source")!=source) return BatchResult::Stop;
        if (row.at("state")!="ready") return BatchResult::Waiting;
        if (cmd.at("action")=="load")
            return h.at("state")=="loaded" && h.at("presence")==true && h.at("source")==source &&
                   row.at("loaded_heads")==Json::array({head}) ? BatchResult::Done : BatchResult::Waiting;
        return h.at("state")=="empty" && h.at("presence")==false && h.at("source").is_null() &&
               clear ? BatchResult::Done : BatchResult::Waiting;
    } catch (const Json::exception&) { return BatchResult::Stop; }
}

struct Panel {
    SlotBatch batch;
    lv_obj_t* root;
    lv_obj_t* hub = nullptr;
    lv_obj_t* preview_item = nullptr;
    std::function<void()> refresh_home;
    std::string editing;
    lv_timer_t* timer = nullptr;
    Json snapshot;
    // mode 0 inventory, 1 head picker, 2 dryer, 3 source picker, 4 selected route
    int mode = 0;
    SlotPreview preview;
    bool picking = false;
    bool by_head = false, dashboard = false, confirm_load = false;
    bool dryer_layout = false;
    lv_obj_t *climate = nullptr, *temperature = nullptr, *duration = nullptr;
    int temp = 45, minutes = 60;
    Json route = Json::object();
    Json commands[4];
    lv_obj_t *buttons[16]{}, *labels[16]{}, *swatches[4]{}, *details[4]{}, *note = nullptr;
    bool pending = false;
    bool action_pending = false;
    std::string action_message;
    Json calibration = {{"health", "waiting"}};
    std::string calibration_message;
    bool calibration_view = false;
    std::string selected_jack = "J1";
    int selected_slot = 0;
    int selected_head = 0;
    std::string selected_scope = "slot";
    bool calibration_route_synced = false;
    bool suggest_head = true;
    int calibration_session_id = -1;
    std::string last_language, last_phase;
    uint32_t last_update = 0;
    unsigned view_generation = 0;
};
using Owner = std::shared_ptr<Panel>;

struct ActionPayload {
    std::weak_ptr<Panel> panel;
    Json body;
    bool calibration = false;
};

struct RoutePayload {
    std::weak_ptr<Panel> panel;
    int field = 0;
};

void paint(Panel& panel, std::weak_ptr<Panel> owner);

const char* phrase(const std::string& state, bool en) {
    struct Word { const char* key; const char* zh; const char* en; };
    static constexpr Word labels[] = {
        {"live", "MultiACE", "MultiACE"},
        {"waiting", "正在读取耗材状态", "Reading filament status"},
        {"unavailable", "状态暂不可用", "Status unavailable"},
        {"no_provider", "MultiACE 未启用", "MultiACE not enabled"},
        {"unsupported", "状态格式不受支持", "Unsupported status"},
        {"unknown", "未知", "Unknown"}, {"online", "在线", "Online"},
        {"offline", "离线", "Offline"}, {"not_detected", "未检测到", "No unit"},
        {"unconfigured", "未配置", "Unconfigured"}, {"ambiguous", "映射冲突", "Mapping conflict"},
        {"empty", "无料", "Empty"}, {"ready", "有料", "Present"},
        {"loading", "进料中", "Loading"}, {"unloading", "退料中", "Unloading"},
        {"error", "异常", "Error"}, {"feeding", "送料中", "Feeding"},
        {"assist", "辅助送料", "Feed assist"}, {"no_sensor", "无检测", "No sensor"},
        {"loaded", "已装料", "Loaded"}, {"source_unknown", "有料 · 来源未知", "Present · source unknown"},
        {"external", "外置供料", "External feed"}, {"load_failed", "进料失败", "Load failed"},
        {"eject_locked", "MultiACE 已锁定此槽退出", "Eject locked in MultiACE"},
        {"ejecting", "正在完全退出 ACE", "Fully ejecting from ACE"},
        {"eject_done", "ACE 入口确认无料", "ACE inlet confirmed empty"},
        {"eject_unconfirmed", "退出未确认；请检查耗材位置后再操作", "Eject unconfirmed; inspect the filament before retrying"},
        {"inlet_occupied", "退出未确认，入口仍有料", "Eject unconfirmed: filament at inlet"},
        {"head_not_clear", "退出未确认，喷头未确认无料", "Eject unconfirmed: check the toolhead"},
        {"unit_changed", "退出未确认，料盒身份发生变化", "Eject unconfirmed: ACE unit changed"},
    };
    for (const auto& entry : labels)
        if (state == entry.key) return en ? entry.en : entry.zh;
    return en ? "Unknown" : "未知";
}

lv_obj_t* line(lv_obj_t* parent, const std::string& value, const char* font = "font_small") {
    auto* label = lv_label_create(parent);
    lv_label_set_text(label, value.c_str());
    apply_font(label, font);
    lv_obj_set_style_text_color(label, kText(), LV_PART_MAIN);
    lv_obj_set_width(label, lv_pct(100));
    return label;
}

lv_obj_t* flex(lv_obj_t* parent, lv_flex_flow_t flow, int width, bool loaded = false) {
    auto* obj = lv_obj_create(parent);
    lv_obj_remove_style_all(obj);
    fill_obj(obj, loaded ? kLoadedCard() : kCard(), 6);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_width(obj, width);
    lv_obj_set_height(obj, LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(obj, flow);
    lv_obj_set_style_pad_all(obj, 5, LV_PART_MAIN);
    lv_obj_set_style_pad_gap(obj, 4, LV_PART_MAIN);
    return obj;
}

bool command_current(const Json& data,const Json& body);
void check_batch(Owner panel);
void stop_batch(Panel& p,const char* reason);
void clear_removed_labels(const Json& data);
void post_action(std::weak_ptr<Panel> weak, Json body, bool calibration = false, bool batch = false) {
    auto panel = weak.lock();
    if (!panel || panel->action_pending || !lv_obj_is_visible(panel->hub)) return;
    const bool en = ui::locale_current_language() == "en";
    if (!calibration && body.contains("slot") &&
        (lv_tick_elaps(panel->last_update)>5000 || !command_current(panel->snapshot,body) ||
         (panel->picking && (!batch || !panel->batch.running() || panel->batch.current().at("body")!=body)))) {
        if (batch) panel->batch={};
        panel->action_message = en ? "Check filament status again" : "请重新确认耗材状态";
        paint(*panel,panel);
        return;
    }
    // A modal can remain open through many polls. The old adapter checks
    // identity but cannot disambiguate "stop" from a cooling dryer.
    if (!calibration && body.value("action","")=="dry_start" &&
        (panel->calibration_view || panel->mode!=2 || !panel->dryer_layout || panel->commands[2]!=body ||
         lv_tick_elaps(panel->last_update)>5000 || !panel->dashboard ||
         lv_obj_has_state(panel->buttons[13],LV_STATE_DISABLED))) {
        panel->action_message = en ? "Check dryer status again" : "请重新确认烘干状态";
        paint(*panel, panel);
        return;
    }
    panel->action_pending = true;
    http::HttpExecutor::control().submit([weak, en, body = std::move(body), calibration, batch] {
        Json receipt;
        std::string message;
        try {
            auto req = std::make_shared<HttpRequest>();
            req->url = calibration
                ? "http://127.0.0.1:7138/v1/calibration/action"
                : "http://127.0.0.1:7138/v1/action";
            req->method = HTTP_POST;
            req->content_type = APPLICATION_JSON;
            req->body = body.dump();
            req->timeout = 10;
            const auto reply = requests::request(req);
            if (!reply)
                message = en ? "Request result unavailable" : "请求结果未知";
            else {
                auto parsed = Json::parse(reply->body);
                if (reply->status_code != 202)
                    message = parsed.value("error", en ? "Action failed" : "操作失败");
                else if (batch) receipt=std::move(parsed);
            }
        } catch (const std::exception& e) {
            message = e.what();
        }
        ui::queue_update([weak, message = std::move(message), calibration, batch, receipt=std::move(receipt)]() mutable {
            if (auto panel = weak.lock()) {
                panel->action_pending = false;
                if (batch) {
                    // Ignore the in-flight GET from before acceptance, even if it arrives last.
                    ++panel->view_generation;
                    if (panel->batch.running()) {
                        if (!message.empty() || !receipt.is_object() || !receipt.contains("ok") ||
                            receipt.at("ok")!=true || !receipt.contains("state") ||
                            receipt.at("state")!="accepted" || !receipt_matches(panel->batch.current(),receipt))
                            stop_batch(*panel,"请求失败或状态未知，停止后续操作");
                        else panel->batch.receipt=std::move(receipt);
                    }
                } else if (calibration) panel->calibration_message = std::move(message);
                else panel->action_message = std::move(message);
                paint(*panel, panel);
            }
        });
    });
}

void style_control(lv_obj_t* button, bool emphasis, bool disabled) {
    lv_obj_remove_style_all(button);
    outline_obj(button,emphasis && !disabled ? kPrimarySoft() : kElevated(),
                emphasis && !disabled ? kPrimary() : kBorder(),8,emphasis && !disabled ? 2 : 1);
    lv_obj_set_style_bg_color(button,kPrimarySoft(),LV_STATE_PRESSED);
    lv_obj_set_height(button,44);
    if (disabled) lv_obj_add_state(button,LV_STATE_DISABLED);
}

lv_obj_t* action_button(lv_obj_t* parent, const std::string& text,
                        std::weak_ptr<Panel> panel, Json body, bool disabled = false,
                        bool calibration = false) {
    auto* button = lv_button_create(parent);
    const auto action=body.value("action","");
    style_control(button,action=="stop" || action=="start" || action=="verify_pause",disabled);
    lv_obj_set_width(button, lv_pct(100));
    auto* label = lv_label_create(button);
    lv_label_set_text(label, text.c_str());
    apply_font(label, "font_small");
    lv_obj_set_style_text_color(label, disabled ? kMuted() : kText(), LV_PART_MAIN);
    lv_obj_center(label);
    auto* payload = new ActionPayload{std::move(panel), std::move(body), calibration};
    lv_obj_add_event_cb(button, [](lv_event_t* event) {
        auto* payload = static_cast<ActionPayload*>(lv_event_get_user_data(event));
        if (!payload) return;
        const auto action = payload->body.value("action", std::string{});
        if (payload->calibration) {
            const bool en = ui::locale_current_language() == "en";
            std::string title, detail, confirm;
            if (action == "start") {
                title = en ? "Start route calibration?" : "开始料路校准？";
                detail = en ? "Feed to head. Confirm printer idle and head empty."
                            : "将进料至喷头，请确认打印机空闲、喷头无料。";
                confirm = en ? "Start" : "开始";
            } else if (action == "verify_start" || action == "verify_saved") {
                title = en ? "Verify measured route?" : "验证测量结果？";
                detail = en ? "The selected route will feed, check the Y splitter and return to the ACE."
                            : "所选料路将执行进料、Y 分料器检查和回盒动作。";
                confirm = en ? "Verify" : "验证";
            } else if (action == "apply") {
                const bool whole = payload->body.value("scope", "") == "ace";
                title = whole ? (en ? "Save for this ACE?" : "保存到整台 ACE？")
                              : (en ? "Save for this slot?" : "仅保存到当前槽位？");
                detail = en ? "Writes lengths to MultiACE. Restart Klipper to apply."
                            : "将写入 MultiACE 配置，Klipper 重启后生效。";
                confirm = en ? "Save" : "保存";
            } else if (action == "cancel") {
                title = en ? "End calibration?" : "取消校准？";
                detail = en ? "Check the filament position. Cancelling does not confirm a return to ACE."
                            : "请先检查线头位置。取消校准不能确认已退回 ACE。";
                confirm = en ? "End" : "确认取消";
            } else if (action == "reset" && payload->body.value("manually_parked",false)) {
                title = en ? "Clear cancelled measurement?" : "清除已取消的测量？";
                detail = fmt::format(en ? "{} · Slot {} → Head {}. Confirm the tip is parked in ACE and the tube is clear. No motion or changes to saved lengths."
                                        : "{} · 槽 {} → 喷头 {}。请确认线头已回到 ACE 预装位，管内无残料。只清本次记录，不移动耗材，不改已保存长度。",
                                      payload->body.at("jack").get<std::string>(),payload->body.at("slot").get<int>()+1,
                                      payload->body.at("head").get<int>()+1);
                confirm = en ? "Parked, clear" : "已退回，清除";
            } else if (action == "home") {
                title = en ? "Return filament to ACE?" : "将耗材退回 ACE？";
                detail = en ? "This moves the selected calibration lane back to its ACE park point."
                            : "将驱动所选校准料路，把耗材退回 ACE 停放点。";
                confirm = en ? "Return" : "退回";
            }
            if (confirm.empty()) {
                post_action(payload->panel, payload->body, true);
                return;
            }
            if ((action=="start" || action=="verify_saved" || action=="verify_start" || action=="apply") &&
                payload->body.contains("jack")) {
                detail=fmt::format(en?"{} · Slot {} → Head {}\n{}":"{} · 槽 {} → 喷头 {}\n{}",
                    payload->body.at("jack").get<std::string>(),payload->body.at("slot").get<int>()+1,
                    payload->body.at("head").get<int>()+1,detail);
            }
            const auto weak = payload->panel;
            const auto body = payload->body;
            helix::ui::ConfirmOptions options;
            options.cancel_text = en ? "Cancel" : "取消";
            auto* dialog = helix::ui::modal_confirm(
                title.c_str(), detail.c_str(), ModalSeverity::Warning, confirm.c_str(),
                [weak, body] { post_action(weak, body, true); }, options);
            if (!dialog) {
                if (auto panel = weak.lock()) {
                    panel->calibration_message = en ? "Confirmation unavailable" : "无法打开确认框";
                    ui::queue_update([weak] {
                        if (auto active = weak.lock()) paint(*active, active);
                    });
                }
            }
            return;
        }
    }, LV_EVENT_CLICKED, payload);
    lv_obj_add_event_cb(button, [](lv_event_t* event) {
        delete static_cast<ActionPayload*>(lv_event_get_user_data(event));
    }, LV_EVENT_DELETE, payload);
    return button;
}

Json calibration_route(Panel& panel) {
    const auto& hubs = panel.calibration.value("hubs", Json::array());
    auto it = std::find_if(hubs.begin(), hubs.end(), [&](const Json& row) {
        return row.value("jack", std::string{}) == panel.selected_jack;
    });
    if (it == hubs.end() || it->value("state", std::string{}) != "online" || !it->contains("unit"))
        return Json::object();
    const auto unit = it->at("unit");
    if (!unit.is_object() || !unit.contains("key")) return Json::object();
    return Json{{"jack", panel.selected_jack}, {"unit_key", unit.at("key")},
                {"slot", panel.selected_slot}, {"head", panel.selected_head},
                {"scope", panel.selected_scope}};
}

Json calibration_body(Panel& panel, const std::string& action, Json extra = Json::object()) {
    Json body = {{"action", action}};
    const auto route = calibration_route(panel);
    for (auto it = route.begin(); it != route.end(); ++it) body[it.key()] = it.value();
    const auto c = panel.calibration.value("calibration", Json::object());
    if (c.is_object() && c.contains("session_id")) body["session_id"] = c.at("session_id");
    for (auto it = extra.begin(); it != extra.end(); ++it) body[it.key()] = it.value();
    return body;
}

lv_obj_t* calibration_route_button(lv_obj_t* parent, const std::string& text,
                                   std::weak_ptr<Panel> weak, int field, bool disabled) {
    auto* button = lv_button_create(parent);
    style_control(button,false,disabled);
    lv_obj_set_width(button, lv_pct(48));
    auto* label = lv_label_create(button);
    lv_label_set_text(label, text.c_str());
    apply_font(label, "font_small");
    lv_obj_set_style_text_color(label, disabled ? kMuted() : kText(), LV_PART_MAIN);
    lv_obj_center(label);
    auto* payload = new RoutePayload{std::move(weak), field};
    lv_obj_add_event_cb(button, [](lv_event_t* event) {
        auto* p = static_cast<RoutePayload*>(lv_event_get_user_data(event));
        if (!p) return;
        if (auto panel = p->panel.lock()) {
            const auto& hubs = panel->calibration.value("hubs", Json::array());
            if (p->field == 0) {
                std::vector<std::string> online;
                for (const auto& row : hubs)
                    if (row.value("state", std::string{}) == "online")
                        online.push_back(row.value("jack", std::string{}));
                if (!online.empty()) {
                    auto it = std::find(online.begin(), online.end(), panel->selected_jack);
                    panel->selected_jack = it == online.end() || ++it == online.end()
                        ? online.front() : *it;
                }
                panel->suggest_head = true;
            } else if (p->field == 1) {
                panel->selected_slot = (panel->selected_slot + 1) % 4;
                panel->suggest_head = true;
            } else if (p->field == 2) {
                panel->selected_head = (panel->selected_head + 1) % 4;
                panel->suggest_head = false;
            }
            else panel->selected_scope = panel->selected_scope == "ace" ? "slot" : "ace";
            paint(*panel, panel);
        }
    }, LV_EVENT_CLICKED, payload);
    lv_obj_add_event_cb(button, [](lv_event_t* event) {
        delete static_cast<RoutePayload*>(lv_event_get_user_data(event));
    }, LV_EVENT_DELETE, payload);
    return button;
}

// Use the same upstream index and bay mapping as the filament cards. A
// physical J number is not an ACE index. Never override an active session.
void suggest_route_head(Panel& panel) {
    if (!panel.suggest_head) return;
    const auto mode=panel.calibration.value("mode","");
    if (mode=="multi") {
        panel.selected_head=panel.selected_slot;
        panel.suggest_head=false;
        return;
    }
    if (mode!="head") return;
    for (const auto& box:panel.calibration.at("hubs")) {
        if (box.value("state","")!="online" || box.value("jack","")!=panel.selected_jack) continue;
        const auto unit=box.value("unit",Json());
        const int ace=unit.is_object()?unit.value("upstream_index",-1):-1;
        if (ace<0 || ace>=4 || panel.selected_slot<0 || panel.selected_slot>=4) return;
        auto* backend=AmsState::instance().get_backend();
        if (!backend) return;
        const auto info=backend->get_system_info();
        const auto* slot=info.get_slot_global(multiace::bay_global(ace,panel.selected_slot));
        if (slot && slot->mapped_tool>=0 && slot->mapped_tool<4) {
            panel.selected_head=slot->mapped_tool;
            panel.suggest_head=false;
        }
        return;
    }
}

void calibration_page(Panel& panel, std::weak_ptr<Panel> owner) {
    const bool en = ui::locale_current_language() == "en";
    auto c = panel.calibration.value("calibration", Json::object());
    if (!c.is_object()) c = Json::object();
    const auto state = c.value("state", std::string("idle"));
    const auto status = panel.calibration.value("health", std::string("unavailable"));
    const auto operation = panel.calibration.value("operation", Json::object());
    const auto active = operation.value("active", Json());
    const auto last = operation.value("last", Json());
    const bool busy = panel.action_pending || active.is_object();
    const bool adjusting = state == "verify_toolhead_adjusting" || state == "verify_splitter_adjusting";
    const bool moving = state == "feeding" || state == "retracting" || state == "returning"
        || state == "feed_jogging" || state == "homing" || state == "verifying_feed"
        || state == "verifying_splitter" || state == "verifying_return" || adjusting;
    const bool route_locked = state != "idle";
    if (moving && status == "live") {
        const bool verify = state.rfind("verif", 0) == 0;
        // During a verification jog there is only cancel, not a separate pause.
        const char* label = adjusting ? (en ? "Cancel verification" : "取消验证")
                          : verify ? (en ? "Pause verification" : "暂停验证")
                                   : (en ? "Stop" : "停止当前动作");
        action_button(panel.root, label, owner,
            calibration_body(panel, adjusting ? "cancel" : verify ? "verify_pause" : "stop"), busy, true);
    }
    // Keep action controls stationary even when a request reports a long error.
    auto feedback = [&] {
        if (!panel.calibration_message.empty()) line(panel.root, panel.calibration_message);
        if (c.contains("error") && c["error"].is_string() && c["error"]!="cancelled by user"
            && !c["error"].get<std::string>().empty())
            line(panel.root, c["error"].get<std::string>());
    };
    const auto guard=panel.calibration.value("guard",Json::object());
    const bool halted=guard.is_object() && guard.value("halted",false);
    if (status != "live") {
        feedback();
        if (status == "waiting")
            line(panel.root, en ? "Reading calibration status" : "正在读取校准状态");
        else
            line(panel.root, en ? "Calibration API unavailable" : "校准接口暂不可用");
        return;
    }

    if (!route_locked) suggest_route_head(panel);
    const auto route = calibration_route(panel);
    const auto j = panel.selected_jack;
    if (route_locked) {
        std::string jack="-";
        for (const auto& box : panel.calibration.value("hubs",Json::array())) {
            const auto unit=box.value("unit",Json());
            if (unit.is_object() && box.value("state","")=="online"
                && c.contains("ace") && c["ace"].is_number_integer()
                && unit.value("upstream_index",-1)==c["ace"].get<int>()) jack=box.value("jack","-");
        }
        auto number=[&](const char* k) {
            return c.contains(k) && c[k].is_number_integer() && c[k].get<int>()>=0 && c[k].get<int>()<4
                ? std::to_string(c[k].get<int>()+1) : std::string("-");
        };
        const auto sensor=c.value("toolhead_sensor",Json());
        std::string sensed=!sensor.is_boolean()?(en?"Unknown":"未知"):sensor.get<bool>()?
            (en?"Present":"有料"):(en?"Empty":"无料");
        line(panel.root,fmt::format(en?"{} · Slot {} → H{} · Sensor {}":"{} · 槽 {} → 喷头 {} · 传感器{}",
                                    jack,number("slot"),number("head"),sensed));
    } else {
        auto* route_row = flex(panel.root, LV_FLEX_FLOW_ROW_WRAP, lv_pct(100));
        calibration_route_button(route_row, fmt::format("{} · {}", en ? "ACE port" : "Hub 插口", j),
                                  owner, 0, route_locked || busy);
        calibration_route_button(route_row, fmt::format("{} {}", en ? "Slot" : "槽", panel.selected_slot + 1),
                                  owner, 1, route_locked || busy);
        calibration_route_button(route_row, fmt::format("{} {}", en ? "Head" : "喷头", panel.selected_head + 1),
                                  owner, 2, route_locked || busy);
        calibration_route_button(route_row, en
            ? (panel.selected_scope == "ace" ? "Save: ACE" : "Save: slot")
            : (panel.selected_scope == "ace" ? "保存范围：整台 ACE" : "保存范围：单槽"),
            owner, 3, busy || (route_locked && state != "complete" && state != "verified"));

    }
    const auto state_name = [&]() -> std::string {
        static const std::map<std::string, std::pair<const char*, const char*>> names = {
            {"idle", {"待机", "Idle"}}, {"prepared", {"已准备", "Prepared"}},
            {"feeding", {"进料至喷头", "Feeding to toolhead"}},
            {"feed_jogging", {"进料微调中", "Fine feeding"}},
            {"at_sensor", {"已到喷头传感器", "Toolhead sensor reached"}},
            {"retract_ready", {"等待标记 Y 位置", "Ready to mark Y"}},
            {"retracting", {"回撤中", "Retracting"}},
            {"swap_marked", {"Y 位置已标记", "Y position marked"}},
            {"returning", {"返回 ACE 停放点", "Returning to ACE park"}},
            {"complete", {"测量完成，建议验证", "Measured; verification recommended"}},
            {"verified", {"往返验证通过", "Round trip verified"}},
            {"feed_paused", {"进料已暂停", "Feed paused"}},
            {"return_paused", {"回盒已暂停", "Return paused"}},
            {"verify_paused", {"验证已暂停", "Verification paused"}},
            {"verifying_feed", {"验证：进料中", "Verifying feed"}},
            {"verify_toolhead", {"验证：喷头位置", "Verifying toolhead position"}},
            {"verify_toolhead_adjust", {"验证：微调喷头位置", "Adjust toolhead position"}},
            {"verify_toolhead_adjusting", {"验证：微调中", "Adjusting toolhead position"}},
            {"verifying_splitter", {"验证：通过 Y 分料器", "Verifying Y splitter"}},
            {"verify_splitter", {"验证：检查 Y 位置", "Check Y splitter position"}},
            {"verify_splitter_adjusting", {"验证：调整 Y 位置", "Adjusting Y position"}},
            {"verifying_return", {"验证：回盒中", "Verifying return to ACE"}},
            {"homing", {"正在退回 ACE", "Returning to ACE"}},
            {"cancelled", {"已取消", "Cancelled"}}, {"failed", {"校准失败", "Calibration failed"}},
        };
        auto it = names.find(state);
        if (it == names.end()) return en ? "Unknown" : "未知";
        return en ? it->second.second : it->second.first;
    }();
    if (state!="idle") {
        std::string detail;
        if (!halted && c.contains("tip_position_mm") && c["tip_position_mm"].is_number()
            && state!="verified" && state!="complete")
            detail=fmt::format(en?" · Tip ~{:.0f} mm":" · 料尖约 {:.0f} mm", c["tip_position_mm"].get<double>());
        line(panel.root,state_name+detail,"font_body");
    }
    const bool jog = state=="at_sensor" || state=="retract_ready"
                  || state=="verify_splitter" || state=="verify_toolhead_adjust";
    const bool has_result = state == "complete" || state == "verified";
    if ((!jog && !has_result) || halted) feedback();
    if (state=="cancelled" && (halted || !c.contains("tip_position_mm") || !c["tip_position_mm"].is_number() || c["tip_position_mm"]>0)) {
        const bool supported=panel.calibration.value("manual_park_reset",false);
        const bool clear=c.contains("toolhead_sensor") && c["toolhead_sensor"]==false;
        if (halted) {
            auto mm=guard.value("reported_mm",Json());
            auto why=guard.value("reason","");
            auto cause=why=="blocked"?(en?"Feed resistance":"送料受阻"):
                why=="stuck"?(en?"Return resistance":"回撤受阻"):(en?"Travel unknown":"行程未确认");
            line(panel.root,std::string(cause)+(mm.is_number()?fmt::format(en?" · ACE reported {:.0f} mm":" · ACE 报告 {:.0f} mm",mm.get<double>()):""));
        }
        if (!clear || route.empty()) {
            line(panel.root,en?"Check head sensor and ACE connection":"请检查喷头传感器和料盒连接");
        } else if (!supported) {
            line(panel.root,en?"Check the tube. Manual reset needs the 209 screen service.":"请核对管内耗材，手动清除需要 209 屏幕服务。");
        } else {
            line(panel.root,en?"Clear only after parking the tip and checking the tube.":"确认线头已退回 ACE、管内无残料后再清除。");
            action_button(panel.root,en?"Tip parked · Clear measurement":"已退回 ACE，清除本次测量",owner,
                calibration_body(panel,"reset",{{"manually_parked",true}}),busy,true);
        }
        return;
    }
    if (halted) {
        auto why=guard.value("reason","");
        const char* cause=why=="blocked"?(en?"Feed resistance reported":"送料受阻提示"):
            why=="stuck"?(en?"Return resistance reported":"回撤受阻提示"):
            (en?"Motion unconfirmed":"行程未确认");
        line(panel.root,std::string(cause)+(en?" · Check filament. Cannot save.":" · 请检查线头，当前不可保存。"));
        if(guard.value("stop","")=="unconfirmed")
            line(panel.root,en?"Stop not confirmed":"停止未确认");
    }
    auto lengths = [&](const Json& obj, bool saved) {
        auto mm=[&](const char* field) {
            auto v=obj.find(field);
            return v!=obj.end() && v->is_number() ? fmt::format("{:.0f}",v->get<double>()) : std::string("-");
        };
        const std::string prefix=saved?(en?"Saved · ":"已存 · "):"";
        line(panel.root,prefix+fmt::format(en?"Feed {} · Y {} · Return {} mm":"进料 {} · 过 Y {} · 回盒 {} mm",
            mm(saved?"load_length":"load_length_mm"),
            mm(saved?"swap_retract_length":"swap_retract_length_mm"),
            mm(saved?"retract_length":"retract_length_mm")));
    };
    auto row = [&] {
        auto* bar=flex(panel.root,LV_FLEX_FLOW_ROW,lv_pct(100));
        lv_obj_set_style_pad_all(bar,0,0);
        lv_obj_set_style_pad_gap(bar,6,0);
        lv_obj_remove_flag(bar,LV_OBJ_FLAG_SCROLLABLE);
        return bar;
    };
    auto key = [&](lv_obj_t* bar,const char* label,const char* action,int mm=0,bool disabled=false) {
        Json fields=Json::object();
        if (mm) fields["length"]=mm;
        auto* b=action_button(bar,label,owner,calibration_body(panel,action,fields),busy || disabled,true);
        lv_obj_set_width(b,0);
        lv_obj_set_flex_grow(b,1);
    };
    if (state == "idle") {
        const auto hub = std::find_if(panel.calibration.at("hubs").begin(),
            panel.calibration.at("hubs").end(), [&](const Json& row) {
                return row.value("jack", std::string{}) == panel.selected_jack;
            });
        const auto heads = panel.calibration.value("heads", Json::array());
        const auto head = std::find_if(heads.begin(), heads.end(), [&](const Json& row) {
            return row.value("head", -1) == panel.selected_head;
        });
        const std::string print = panel.calibration.value("print_state",std::string("unknown"));
        const bool ready = (print == "idle" || print == "standby" || print == "complete" || print == "cancelled") && !route.empty() && hub != panel.calibration.at("hubs").end()
            && panel.selected_slot >= 0 && panel.selected_slot < 4
            && (*hub).at("slots").size() > static_cast<size_t>(panel.selected_slot)
            && (*hub).at("slots")[panel.selected_slot].value("state", std::string{}) == "ready"
            && head != heads.end() && head->contains("presence")
            && (*head)["presence"].is_boolean() && !(*head)["presence"].get<bool>()
            && head->value("ace_driven", false)
            && panel.calibration.value("mode", std::string{}) != "normal"
            && (panel.calibration.value("mode", std::string{}) != "multi"
                || panel.selected_slot == panel.selected_head);
        if (!ready && !busy) {
            const bool match = panel.calibration.value("mode", std::string{}) != "multi" ||
                               panel.selected_slot == panel.selected_head;
            const char* why = route.empty() ? (en?"Check the ACE connection":"请检查料盒连接") :
                !match ? (en?"Match slot and head numbers":"请保持槽号和喷头号一致") :
                head==heads.end() || !head->value("ace_driven",false) ? (en?"Select an ACE head":"请选用 ACE 供料的喷头") :
                !head->contains("presence") || (*head)["presence"]!=false ? (en?"Confirm the head is empty":"请确认目标喷头无料") :
                (en?"Check the slot and printer idle status":"请检查槽位有料且打印机空闲");
            line(panel.root,why);
        }
        Json body = {{"action", "start"}};
        for (auto it = route.begin(); it != route.end(); ++it) body[it.key()] = it.value();
        action_button(panel.root, en ? "Start and feed to head" : "开始测量并进料到喷头",
                      owner, body, busy || !ready, true);
        const auto configured = panel.calibration.value("configured", Json::object());
        if (configured.contains(panel.selected_jack)
            && configured.at(panel.selected_jack).is_array()
            && configured.at(panel.selected_jack).size() > static_cast<size_t>(panel.selected_slot)) {
            const auto& profile=configured.at(panel.selected_jack)[panel.selected_slot];
            const auto values=profile.value("values",Json::object());
            if (values.is_object() && !values.empty()) {
                lengths(values,true);
            }
            if (profile.value("calibrated", false))
                action_button(panel.root, en ? "Verify saved lengths" : "验证已保存的长度", owner,
                    calibration_body(panel, "verify_saved"), busy || !ready, true);
        }
        return;
    }

    if (halted && !moving) {
        if (state != "cancelled" && state != "failed")
            action_button(panel.root, en ? "Cancel calibration" : "取消校准", owner,
                calibration_body(panel, "cancel"), busy, true);
        return;
    }
    if (moving) {
        if (!adjusting)
            action_button(panel.root, en ? "Cancel calibration" : "取消校准", owner,
                calibration_body(panel, "cancel"), busy, true);
        return;
    }
    if (state == "prepared") {
        action_button(panel.root, en ? "Continue feed" : "继续进料", owner,
            calibration_body(panel, "feed"), busy, true);
    } else if (state == "at_sensor" || state == "retract_ready") {
        auto* steps=row();
        const auto back=c.value("commanded_retract_mm",0);
        key(steps,en?"Back 10":"退料 10","retract",10);
        key(steps,en?"Back 50":"退料 50","retract",50);
        key(steps,en?"Back 100":"退料 100","retract",100);
        key(steps,en?"Feed 5":"进料 5","feed_jog",5,back<5);
        auto* actions=row();
        key(actions,en?"Mark Y":"标记 Y 分料器位置","mark_swap",0,back<=0);
        key(actions,en?"Cancel":"取消测量","cancel");
        line(panel.root,en?"Steps in mm. Mark after the tip clears Y.":"单位 mm，料尖刚越过 Y 分料器时标记。");
        feedback();
        return;
    } else if (state == "swap_marked") {
        action_button(panel.root, en ? "Return to ACE park" : "继续退回 ACE 停放点", owner,
            calibration_body(panel, "return_park"), busy, true);
        action_button(panel.root, en ? "Undo Y mark" : "撤销 Y 标记", owner,
            calibration_body(panel, "mark_undo"), busy, true);
    } else if (has_result) {
        lengths(c,false);
        if (state == "complete")
            action_button(panel.root, en ? "Verify round trip" : "验证完整往返", owner,
                calibration_body(panel, "verify_start"), busy, true);
        auto* save_row = row();
        auto* scope = calibration_route_button(save_row, en
            ? (panel.selected_scope=="ace"?"Save: ACE":"Save: slot")
            : (panel.selected_scope=="ace"?"保存范围：整台 ACE":"保存范围：单槽"),owner,3,busy);
        lv_obj_set_width(scope,0);
        lv_obj_set_flex_grow(scope,1);
        auto* save = action_button(save_row, en ? "Save calibration" : "保存校准长度", owner,
            calibration_body(panel, "apply", {{"scope", panel.selected_scope}}), busy, true);
        lv_obj_set_width(save,0);
        lv_obj_set_flex_grow(save,1);
        action_button(panel.root, en ? "Finish calibration" : "结束校准", owner,
            calibration_body(panel, "reset"), busy, true);
        // Save feedback must not move the controls under the user's finger.
        if (last.is_object() && last.value("target",Json::object()).value("action","")=="calibration_apply"
            && last.value("state","")=="submitted")
            line(panel.root,en?"Saved. Restart Klipper to apply.":"已保存，Klipper 重启后生效。");
        feedback();
    } else if (state == "feed_paused" || state == "return_paused" || state == "verify_paused") {
        action_button(panel.root, en ? "Resume" : "继续校准", owner,
            calibration_body(panel, state == "verify_paused" ? "verify_resume" : "resume"), busy, true);
        action_button(panel.root, en ? "Cancel" : "取消校准", owner,
            calibration_body(panel, "cancel"), busy, true);
    } else if (state == "verify_toolhead_adjust") {
        auto* steps=row();
        key(steps,en?"Retract 2 mm":"退料 2 mm","verify_jog",-2);
        key(steps,en?"Feed 2 mm":"进料 2 mm","verify_jog",2);
        key(row(),en?"Cancel":"取消验证","cancel");
        feedback();
    } else if (state == "verify_toolhead") {
        action_button(panel.root, en ? "Continue verification" : "继续验证", owner,
            calibration_body(panel, "verify_continue"), busy, true);
        action_button(panel.root, en ? "Cancel calibration" : "取消校准", owner,
            calibration_body(panel, "cancel"), busy, true);
    } else if (state == "verify_splitter") {
        auto* steps=row();
        key(steps,en?"Retract 5 mm":"退料 5 mm","verify_hub_jog",5);
        key(steps,en?"Retract 10 mm":"退料 10 mm","verify_hub_jog",10);
        auto* actions=row();
        key(actions,en?"Continue":"继续验证","verify_continue");
        key(actions,en?"Cancel":"取消验证","cancel");
        feedback();
    } else if (state == "cancelled" || state == "failed") {
        if (!c.contains("tip_position_mm") || !c["tip_position_mm"].is_number()) {
            line(panel.root,en?"Check filament position":"请先确认线头位置");
            return;
        }
        if (c["tip_position_mm"].get<double>() > 0)
            action_button(panel.root, en ? "Return to ACE" : "退回 ACE 停放点", owner,
                calibration_body(panel, "home"), busy, true);
        else
            action_button(panel.root, en ? "Clear calibration state" : "清除校准状态", owner,
                calibration_body(panel, "reset"), busy, true);
    }
    if (state == "prepared" || state == "swap_marked")
        action_button(panel.root, en ? "Cancel calibration" : "取消校准", owner,
            calibration_body(panel, "cancel"), busy, true);
}

// Persistent 480x320 inventory. Button callbacks consult the current snapshot,
// never a saved upstream index. A card tap only selects a source or a head.
struct Tap {
    std::weak_ptr<Panel> owner;
    int index;
};

const Json& item_at(const Json& list, int n) {
    static const Json empty = Json::object();
    return list.is_array() && n >= 0 && n < static_cast<int>(list.size()) &&
        list[n].is_object() ? list[n] : empty;
}

void set_caption(lv_obj_t* label, const std::string& text) {
    if (text != lv_label_get_text(label)) lv_label_set_text(label, text.c_str());
}

lv_obj_t* caption(lv_obj_t* parent, const char* font = "font_small") {
    auto* label = lv_label_create(parent);
    apply_font(label, font);
    lv_label_set_text(label, "");
    lv_obj_set_width(label, lv_pct(100));
    lv_label_set_long_mode(label, LV_LABEL_LONG_DOT);
    lv_obj_set_style_text_align(label, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_color(label, kText(), 0);
    lv_obj_remove_flag(label, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_center(label);
    return label;
}

void poll(Owner& panel);
void draw_dashboard(Panel& p, std::weak_ptr<Panel> weak);
void confirm_request(Owner panel, Json body);
void tap_dashboard(Owner panel, int id) {
    auto& p = *panel;
    const bool en = ui::locale_current_language() == "en";
    if (p.calibration_view || id < 0 || id >= 16) return;
    if (lv_obj_has_state(p.buttons[id], LV_STATE_DISABLED)) return;
    if (p.mode==2) {
        p.action_message.clear();
        if (id==0) {
            ++p.view_generation;
            p.mode=0;
            paint(p,panel);
            return;
        }
        if (id>=2 && id<=5) {
            const auto jack="J"+std::to_string(id-1);
            if (jack==p.selected_jack) return;
            ++p.view_generation;
            p.selected_jack=jack;
            p.route=Json::object();
            p.temp=45; p.minutes=60;
            poll(panel);
        } else if (id==13 || id==14) {
            const auto body=p.commands[id-11];
            if (body.is_object() && body.contains("action") && lv_tick_elaps(p.last_update)<=5000)
                confirm_request(panel,body);
            else poll(panel);
            return;
        } else if (id>=7 && id<11) p.temp=std::array<int,4>{40,45,55,65}[id-7];
        else if (id==1 || id==6) p.temp=std::clamp(p.temp+(id==1?-5:5),35,65);
        else if (id==11 || id==12) p.minutes=std::clamp(p.minutes+(id==11?-30:30),30,1440);
        draw_dashboard(p,panel);
        return;
    }
    if (lv_tick_elaps(p.last_update) > 5000 && id >= 11 && id <= 14
        && p.mode!=1 && p.mode!=3) {
        p.action_message = en ? "Waiting for fresh data" : "正在读取耗材状态";
        draw_dashboard(p, panel);
        return;
    }
    p.action_message.clear();
    if (id == 15 || p.picking) return;
    if (id < 6) {
        p.mode = 0;
        if (id < 2) p.by_head = id == 1;
        else if (p.by_head) p.selected_head = id - 2;
        else {
            p.selected_jack = "J" + std::to_string(id - 1);
            p.selected_slot = 0;
        }
    } else if (id < 11) {
        int key = id - 7;
        if (p.mode == 1) {
            p.selected_head = key;
            p.mode = 0;
            p.confirm_load = true;
        } else if (p.by_head && p.mode == 0) {
            p.selected_jack = "J" + std::to_string(key + 1);
            p.selected_slot = 0;
            p.mode = 3;
        } else {
            p.selected_slot = key;
            if (p.mode == 3) p.mode = 4;
        }
    } else if (p.mode == 1 || p.mode == 3) {
        p.mode = 0;
    } else if (id == 14) {
        p.mode = 2;
    } else if (id == 11 && !p.by_head) {
        p.mode = 1;
    }
    auto body = p.route;
    if (id < 11 && !p.confirm_load) {
        draw_dashboard(p, panel);
        return;
    }
    if (p.confirm_load || (id == 11 && p.by_head && p.mode == 4)) {
        p.confirm_load = false;
        body["action"] = "load";
        body["head"] = p.selected_head;
    } else if (id >= 11) {
        body = p.commands[id - 11];
    }
    if (!body.is_object() || !body.contains("action")) {
        draw_dashboard(p, panel);
        return;
    }
    confirm_request(panel,body);
}

void confirm_request(Owner panel, Json body) {
    auto& p=*panel;
    const bool en=ui::locale_current_language()=="en";
    auto action = body.at("action").get<std::string>();
    if (action == "dry_stop") {
        post_action(panel, body);
        return;
    }
    std::string title, detail, yes;
    auto jack = body.at("jack").get<std::string>();
    if (action == "dry_start") {
        title = en ? "Start drying?" : "开始烘干？";
        detail = fmt::format("{} · {}°C · {} min", jack, p.temp, p.minutes);
        yes = en ? "Start" : "开始";
    } else {
        detail = fmt::format("{} · {} {}", jack, en ? "Slot" : "槽", body.at("slot").get<int>() + 1);
        if (action == "eject") {
            title = en ? "Fully eject from ACE?" : "完全退出 ACE？";
            detail += en ? "\nUnload the connected head first, then eject from ACE."
                         : "\n如有喷头在用，将先退料，再完全退出 ACE。";
            yes = en ? "Eject" : "确认退出";
        } else {
            bool load = action == "load";
            title = load ? (en ? "Load filament?" : "装载耗材？")
                         : (en ? "Return to ACE?" : "退回 ACE？");
            detail += fmt::format(" · {} {}", en ? "Head" : "喷头", body.at("head").get<int>() + 1);
            yes = en ? "Confirm" : "确认";
        }
    }
    paint(p, panel);
    const auto weak = std::weak_ptr<Panel>(panel);
    helix::ui::ConfirmOptions opts;
    opts.cancel_text = en ? "Cancel" : "取消";
    if (!helix::ui::modal_confirm(title.c_str(), detail.c_str(), ModalSeverity::Warning,
            yes.c_str(), [weak, body, picked=p.picking, generation=p.view_generation] {
                auto active=weak.lock();
                if (!active || active->picking!=picked || active->view_generation!=generation) return;
                post_action(weak,body);
            }, opts)) {
        p.action_message = en ? "Confirmation unavailable" : "无法打开确认框";
        paint(p, panel);
    }
}

void init_dashboard(Panel& p, std::weak_ptr<Panel> weak) {
    auto* layout = p.root;
    lv_obj_set_style_pad_all(layout, 5, 0);
    lv_obj_set_style_pad_gap(layout, 4, 0);
    clear_scroll(layout);
    auto row = [&](int h) {
        auto* r = flex(layout, LV_FLEX_FLOW_ROW, lv_pct(100));
        fill_obj(r, kScreen(), 0);
        lv_obj_set_height(r, h);
        lv_obj_set_style_pad_gap(r, 5, 0);
        return r;
    };
    p.dryer_layout=p.mode==2;
    if (p.dryer_layout) {
        // Keep every control in place across live telemetry updates.
        auto* tabs=row(43);
        p.climate=caption(layout);
        lv_obj_set_height(p.climate,24);
        auto* presets=row(42);
        auto* adjust=row(46);
        auto* footer=row(44);
        lv_obj_set_flex_grow(footer,1);
        auto add=[&](lv_obj_t* host,int id,int weight) {
            auto* b=p.buttons[id]=lv_obj_create(host);
            lv_obj_remove_style_all(b);
            lv_obj_set_size(b,0,lv_pct(100));
            lv_obj_set_flex_grow(b,weight);
            lv_obj_add_flag(b,LV_OBJ_FLAG_CLICKABLE);
            clear_scroll(b);
            auto* t=new Tap{weak,id};
            lv_obj_add_event_cb(b,[](lv_event_t* e) {
                auto* t=static_cast<Tap*>(lv_event_get_user_data(e));
                if (auto p=t->owner.lock()) tap_dashboard(p,t->index);
            },LV_EVENT_CLICKED,t);
            lv_obj_add_event_cb(b,[](lv_event_t* e) {
                delete static_cast<Tap*>(lv_event_get_user_data(e));
            },LV_EVENT_DELETE,t);
            p.labels[id]=caption(b);
        };
        auto metric=[&](lv_obj_t* host,int weight) {
            auto* item=make_box(host);
            lv_obj_remove_flag(item,LV_OBJ_FLAG_IGNORE_LAYOUT);
            lv_obj_set_size(item,0,lv_pct(100));
            lv_obj_set_flex_grow(item,weight);
            return caption(item,"font_body");
        };
        add(tabs,0,10);
        for(int i=0;i<4;++i) {
            add(tabs,2+i,11);
            add(presets,7+i,1);
        }
        add(adjust,1,5); p.temperature=metric(adjust,12); add(adjust,6,5);
        add(adjust,11,5); p.duration=metric(adjust,12); add(adjust,12,5);
        p.note=metric(footer,21);
        add(footer,13,11); add(footer,14,11); add(footer,15,11);
        p.dashboard=true;
        return;
    }
    auto* top = row(44);
    auto* cards = row(100);
    lv_obj_set_flex_grow(cards, 1);
    p.note = caption(layout);
    lv_obj_set_height(p.note, 21);
    auto* actions = row(44);
    for (int i = 0; i < 16; ++i) {
        auto* host = (i < 7 || i == 15) ? top : i < 11 ? cards : actions;
        auto* b = p.buttons[i] = lv_obj_create(host);
        lv_obj_remove_style_all(b);
        lv_obj_set_size(b, 0, lv_pct(100));
        lv_obj_set_flex_grow(b, i < 2 ? 15 : i == 6 || i == 15 ? 13 : 11);
        lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
        auto* t = new Tap{weak,i};
        lv_obj_add_event_cb(b, [](lv_event_t* e){
            auto* t = static_cast<Tap*>(lv_event_get_user_data(e));
            if (auto p = t->owner.lock()) tap_dashboard(p,t->index);
        }, LV_EVENT_CLICKED,t);
        lv_obj_add_event_cb(b, [](lv_event_t* e){
            delete static_cast<Tap*>(lv_event_get_user_data(e));
        }, LV_EVENT_DELETE,t);
        p.labels[i] = caption(b);
        if (i >= 7 && i < 11) {
            int n = i-7;
            lv_obj_align(p.labels[i], LV_ALIGN_TOP_MID, 0, 4);
            p.swatches[n] = make_box(b);
            lv_obj_set_size(p.swatches[n], lv_pct(87), lv_pct(40));
            lv_obj_center(p.swatches[n]);
            p.details[n] = caption(b);
            lv_obj_align(p.details[n], LV_ALIGN_BOTTOM_MID, 0, -4);
        }
    }
    p.dashboard = true;
}

void draw_dashboard(Panel& p, std::weak_ptr<Panel> weak) {
    if (p.hub && p.mode==0) {
        lv_obj_add_flag(p.root,LV_OBJ_FLAG_HIDDEN);
        if (!p.action_message.empty()) {
            ui_notification_error("耗材提示",p.action_message.c_str(),true);
            p.action_message.clear();
        }
        if (p.refresh_home) p.refresh_home();
        return;
    }
    if (p.dashboard && p.dryer_layout!=(p.mode==2)) {
        p.dashboard=false;
        lv_obj_clean(p.root);
    }
    if (!p.dashboard) init_dashboard(p, weak);
    bool en = ui::locale_current_language() == "en";
    const auto data = p.snapshot.is_object() ? p.snapshot : Json::object();
    const auto hubs = data.value("hubs", Json::array());
    const auto heads = data.value("heads", Json::array());
    std::string health = data.value("health",std::string("waiting"));
    bool live = health == "live";
    const auto op = data.value("operation",Json::object());
    const auto last = op.value("last", Json());
    const auto cal = data.value("calibration",Json::object());
    const auto cs = cal.is_object() ? cal.value("state",std::string("idle")) : "idle";
    const auto job = data.value("print_state",std::string("unknown"));
    bool busy = p.action_pending || op.value("active",Json()).is_object();
    bool idle = job=="idle" || job=="standby" || job=="complete" || job=="cancelled";
    bool available = live && !busy && idle && (cs=="idle" || cs=="complete" || cs=="verified");
    auto button = [&](int id, std::string text, bool on, bool enabled=true) {
        auto* b = p.buttons[id];
        bool tile = id >= 7 && id < 11;
        if (!enabled && !tile) on=false;
        auto bg = on ? (tile ? kPrimarySoft() : kPrimary()) : (tile ? kCard() : kElevated());
        if (id>=11) {
            if (text.empty()) lv_obj_add_flag(b,LV_OBJ_FLAG_HIDDEN);
            else lv_obj_remove_flag(b,LV_OBJ_FLAG_HIDDEN);
        }
        outline_obj(b, bg, on ? kPrimary() : kBorder(), 8, on && tile ? 2 : 1);
        lv_obj_set_style_bg_color(b, kPrimarySoft(), LV_STATE_PRESSED);
        lv_obj_set_style_text_color(p.labels[id], on && !tile ? kOnPrimary() :
                                    enabled ? kText() : kMuted(), 0);
        if (enabled) lv_obj_remove_state(b, LV_STATE_DISABLED);
        else lv_obj_add_state(b, LV_STATE_DISABLED);
        set_caption(p.labels[id],text);
    };
    auto& h = item_at(heads,p.selected_head);
    const auto source = h.value("source",Json());
    if (p.by_head && !p.mode && source.is_object() && h.value("state","")=="loaded") {
        p.selected_jack = source.at("jack").get<std::string>();
        p.selected_slot = source.at("slot").get<int>();
    }
    int index = p.selected_jack.back()-'1';
    const auto& hub = item_at(hubs,index);
    const auto unit = hub.value("unit",Json());
    bool online = live && unit.is_object() && hub.value("state","")=="online" &&
                  hub.value("jack","")==p.selected_jack;
    std::string key = online ? unit.value("key","") : "";
    if (p.route.value("jack","")==p.selected_jack &&
        !p.route.value("unit_key","").empty() && p.route.value("unit_key","")!=key) {
        if (p.mode==2) {
            p.temp=45; p.minutes=60;
        } else p.mode = 0;
        p.action_message = en ? "Device changed" : "料盒已变化";
    }
    auto slots = hub.value("slots",Json::array());
    const auto& slot = item_at(slots,p.selected_slot);
    auto loaded = slot.value("loaded_heads",Json::array());
    bool ready = online && !key.empty() && slot.value("state","")=="ready";
    bool choose_hub = p.by_head && p.mode==0;
    bool can_dry = online && unit.value("has_dryer",false);
    const auto dry=hub.value("dryer",Json::object());
    const auto phase=dry.value("phase",std::string("unknown"));
    const bool startable=can_dry && !key.empty() && phase=="idle" && dry.value("status","")=="stop"
        && dry.contains("running") && dry["running"]==false && dry.contains("target_temp") && dry["target_temp"]==0;
    const bool running=dry.value("running",false);
    p.route = {{"jack",p.selected_jack},{"unit_key",key},{"slot",p.selected_slot}};
    if (p.mode==2) {
        button(0,en?"Back":"返回",false);
        for(int i=0;i<4;++i) {
            const auto& port=item_at(hubs,i);
            button(2+i,"ACE "+std::to_string(i+1),index==i,port.value("state","")=="online");
            const int preset=std::array<int,4>{40,45,55,65}[i];
            button(7+i,fmt::format("{} {}°C",std::array<const char*,4>{"TPU","PLA","PETG","ABS"}[i],preset),
                   startable && p.temp==preset,startable);
        }
        auto value=[&](const char* field,const char* format) {
            auto it=dry.find(field);
            return it!=dry.end() && it->is_number()?fmt::format(fmt::runtime(format),it->get<double>()):std::string("--");
        };
        set_caption(p.climate,fmt::format(en?"{}  Drying   ·   Inside {}   ·   Humidity {}":"{}  烘干   ·   盒内温度 {}   ·   湿度 {}",
                     p.selected_jack,value("temp","{:.1f}°C"),value("humidity","{:.0f}%")));
        button(1,"-",false,startable && p.temp>35); button(6,"+",false,startable && p.temp<65);
        button(11,"-",false,startable && p.minutes>30); button(12,"+",false,startable && p.minutes<1440);
        set_caption(p.temperature,startable?fmt::format("{}°C",p.temp):value("target_temp","{:.0f}°C"));
        auto remaining=dry.find("remain_time");
        set_caption(p.duration,startable?fmt::format("{} min",p.minutes):
            running && remaining!=dry.end() && remaining->is_number()?
              fmt::format("{:.0f} min",std::ceil(remaining->get<double>()/60.0)):"--");
        const bool interrupted=cs=="cancelled" || cs=="failed";
        std::string note;
        if (!live || !online) note=en?"ACE offline":"料盒离线";
        else if (!can_dry) note=en?"No dryer":"不支持烘干";
        else if (phase=="fault") note=en?"Dryer fault":"烘干故障";
        else if (phase=="cooldown") note=en?"Cooling":"冷却中";
        else if (phase=="starting") note=en?"Starting":"启动中";
        else if (running) note=en?"Drying · time left":"正在烘干 · 剩余时间";
        else if (!startable) note=en?"Checking dryer":"正在读取烘干状态";
        else if (busy) note=en?"Working":"正在执行";
        else if (!idle) note=en?"Printer busy":"打印机忙";
        else if (interrupted) note=en?"Check cancelled route":"请到设置处理上次料路测量";
        else if (!available) note=en?"Route calibration active":"料路测量中";
        else note=en?"Ready · Temp / time":"待机 · 温度与时长";
        if (last.is_object() && last.value("state","")=="failed") {
            const auto target=last.value("target",Json::object());
            if (target.is_object() && target.value("jack","")==p.selected_jack &&
                target.value("action","").rfind("dry_",0)==0)
                note=en?"Dryer request failed":"烘干操作失败，请检查料盒";
        }
        if (!p.action_message.empty()) note=p.action_message;
        set_caption(p.note,note);
        const bool stop=running || phase=="fault";
        const bool recover=interrupted && startable && idle && !busy;
        button(13,stop || recover?"":en?"Start":"开始烘干",true,startable && available);
        button(14,stop?(en?"Stop":"停止烘干"):"",true,stop && can_dry && !key.empty() && !busy);
        button(15,"",false,false);
        p.commands[2]={{"action","dry_start"},{"jack",p.selected_jack},{"temp",p.temp},
                       {"unit_key",key},{"duration",p.minutes}};
        p.commands[3]={{"action","dry_stop"},{"jack",p.selected_jack},{"unit_key",key}};
        return;
    }
    button(0,"ACE",!p.by_head);
    button(1,en?"Head":"喷头",p.by_head);
    lv_obj_add_flag(p.buttons[6],LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(p.buttons[15],LV_OBJ_FLAG_HIDDEN);
    auto lane = [&](int i){return fmt::format("{} {}",en?"Slot":"槽",i+1);};
    auto head = [&](int i){return fmt::format("{} {}",en?"Head":"喷头",i+1);};
    for (int i=0;i<4;i++) {
        auto& hi = item_at(heads,i);
        auto& u = item_at(hubs,i);
        bool up = u.value("state","")=="online";
        std::string j = "J"+std::to_string(i+1);
        button(i+2,p.by_head?fmt::format("H{}",i+1):j,
               p.by_head?p.selected_head==i:index==i);
        const auto& s = item_at(slots,i);
        auto used = s.value("loaded_heads",Json::array());
        std::string top, foot, color;
        bool enabled=online, selected=i==p.selected_slot;
        if (p.mode==1) {
            top=head(i);
            foot=phrase(hi.value("state","unknown"),en);
            selected=false;
            enabled=available && ready && loaded.empty() && hi.value("state","")=="empty" && hi.value("ace_driven",false);
            if (hi.contains("color") && hi["color"].is_string()) color=hi["color"].get<std::string>();
        } else if (choose_hub) {
            top=j;
            enabled=up;
            selected=source.is_object() && source.value("jack","")==j;
            foot=selected ? lane(p.selected_slot) : phrase(u.value("state","offline"),en);
            if (selected && h.contains("color") && h["color"].is_string()) color=h["color"].get<std::string>();
            if (up && !selected) {
                const auto us=u.value("slots",Json::array());
                int count=0, known=0;
                for(const auto& ss:us) {
                    const auto state=ss.value("state","");
                    if (state=="ready") ++count;
                    if (state=="ready" || state=="empty") ++known;
                }
                foot=known==4 ? fmt::format("{} / 4",count) : phrase("unknown",en);
                enabled=known>0;
            }
        } else {
            top=lane(i);
            if(!used.empty()) top+=fmt::format(" → H{}",used[0].get<int>()+1);
            else if(s.contains("rfid") && s["rfid"].is_object() && s["rfid"].contains("rfid") && s["rfid"]["rfid"]==2) top+=" · RFID";
            foot=online?s.value("material",""):"";
            if(foot.empty()) foot=phrase(online?s.value("state","unknown"):hub.value("state","offline"),en);
            if(online && s.value("state","")=="unknown") foot=phrase("unknown",en);
            if(online && s.value("state","")!="unknown" && s.contains("color") && s["color"].is_string()) color=s["color"].get<std::string>();
        }
        button(i+7,top,selected,enabled);
        auto swatch = kElevated();
        if(color.size()==7 && color[0]=='#' && color.find_first_not_of("0123456789abcdefABCDEF",1)==std::string::npos)
            swatch=lv_color_hex(std::stoul(color.substr(1),nullptr,16));
        outline_obj(p.swatches[i],swatch,kBorder(),5,1);
        const bool metric=choose_hub;
        if (metric) lv_obj_add_flag(p.swatches[i],LV_OBJ_FLAG_HIDDEN);
        else lv_obj_remove_flag(p.swatches[i],LV_OBJ_FLAG_HIDDEN);
        lv_obj_align(p.labels[i+7],LV_ALIGN_TOP_MID,0,metric?14:4);
        lv_obj_align(p.details[i],LV_ALIGN_BOTTOM_MID,0,metric?-16:-4);
        apply_font(p.details[i],metric?"font_heading":"font_small");
        set_caption(p.details[i],foot);
        lv_obj_set_style_text_color(p.details[i],enabled || metric?kText():kMuted(),0);
    }
    std::string note = p.selected_jack + " · " + lane(p.selected_slot);
    for(auto& cmd:p.commands) cmd=Json::object();
    if (p.mode==1 || p.mode==3) {
        note+=p.mode==1?(en?" · Choose a head":" · 选择目标喷头"):(en?" · Choose a slot":" · 选择槽位");
        button(11,en?"Back":"返回",false);
        for(int i=12;i<=14;++i) button(i,"",false,false);
    } else {
        bool single=loaded.size()==1;
        bool freehead=h.value("state","")=="empty" && h.value("ace_driven",false);
        bool target=p.by_head ? freehead && p.mode==4 :
            std::any_of(heads.begin(),heads.end(),[](auto& v){
                return v.value("state","")=="empty" && v.value("ace_driven",false);});
        bool load=available && ready && target && loaded.empty();
        bool unload=available && online && single && (!p.by_head || loaded[0]==p.selected_head);
        if(choose_hub && !source.is_object()) note=head(p.selected_head)+(en?" · Select an ACE":" · 选择料盒");
        else if(single) note+=" → "+head(loaded[0].get<int>());
        else if(p.by_head) note+=" → "+head(p.selected_head);
        else if (online) note+=std::string(" · ")+phrase(slot.value("state","unknown"),en);
        if (!choose_hub && (!online || slot.value("state","")=="unknown"))
            note=p.selected_jack+" · "+phrase(online?"unknown":hub.value("state","offline"),en);
        if(!idle) note=en?"Printing or unavailable":"打印中或状态不可用";
        if(busy) note=en?"Working…":"正在执行…";
        else if(cs!="idle" && cs!="complete" && cs!="verified") note=en?"Open calibration":"请到设置查看长度测量";
        else if(last.is_object() && !last.value("ok",true)) note=en?"Last action unconfirmed":"上次操作未确认";
        button(11,en?"Load":"装载耗材",load,load);
        button(12,en?"Unload":"从喷头退出",unload,unload);
        button(13,en?"Eject":"退出 ACE",false,available && ready && !slot.value("eject_locked",true)
            && (!choose_hub || source.is_object()) && (!p.by_head || loaded.empty() || unload));
        button(14,phase=="cooldown"?(en?"Cooling":"冷却中"):phase=="fault"?(en?"Fault":"烘干故障"):
               running?(en?"Drying":"烘干中"):(en?"Dry":"烘干"),false,can_dry && (!choose_hub || source.is_object()));
        if(single){p.commands[1]=p.route;p.commands[1]["action"]="unload";p.commands[1]["head"]=loaded[0];}
        p.commands[2]=p.route;p.commands[2]["action"]="eject";
    }
    if(!p.action_message.empty()) note=p.action_message;
    if(!live) note=phrase(health,en);
    set_caption(p.note,note);
}

void paint(Panel& panel, std::weak_ptr<Panel> owner) {
    auto* root = panel.root;
    if (panel.calibration_view || panel.mode) {
        lv_obj_remove_flag(root,LV_OBJ_FLAG_HIDDEN);
        lv_obj_move_foreground(root);
        lv_obj_set_style_bg_color(root,kScreen(),0);
        lv_obj_set_style_bg_opa(root,LV_OPA_COVER,0);
    }
    const bool en = ui::locale_current_language() == "en";
    try {
        if (!panel.calibration_view) {
            if (!panel.dashboard) lv_obj_clean(root);
            draw_dashboard(panel,owner);
            return;
        }
        const auto c = panel.calibration.value("calibration",Json());
        const std::string state = c.is_object() ? c.value("state","") : "";
        int scroll = panel.dashboard || state != panel.last_phase ? 0 : lv_obj_get_scroll_y(root);
        panel.last_phase = state;
        panel.dashboard=false;
        lv_obj_clean(root);
        lv_obj_add_flag(root,LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_set_scroll_dir(root,LV_DIR_VER);
        lv_obj_set_scrollbar_mode(root,LV_SCROLLBAR_MODE_AUTO);
        calibration_page(panel,owner);
        lv_obj_update_layout(root);
        lv_obj_scroll_to_y(root,std::max(0,scroll),LV_ANIM_OFF);
    } catch (const Json::exception&) {
        panel.dashboard=false;
        lv_obj_clean(root);
        line(root,phrase("unsupported",en));
    }
}

void fetch_labels(Json& data);
void poll(Owner& panel) {
    if (!lv_obj_is_visible(panel->hub)) {
        if (panel->batch.running()) panel->batch={};
        return;
    }
    if (panel->pending) return;
    panel->pending = true;
    const bool read_calibration = panel->calibration_view;
    const auto generation = panel->view_generation;
    const auto dryer_jack = !read_calibration && panel->mode == 2 ? panel->selected_jack : std::string();
    http::HttpExecutor::fast().submit([weak = std::weak_ptr<Panel>(panel), read_calibration, generation, dryer_jack] {
        Json data = {{"health", "unavailable"}};
        Json calibration = {{"health", read_calibration ? "unavailable" : "waiting"}};
        if (!read_calibration) try {
            auto req = std::make_shared<HttpRequest>();
            req->url = "http://127.0.0.1:7138/v1/material";
            req->method = HTTP_GET;
            req->timeout = 3;
            const auto reply = requests::request(req);
            if (reply && reply->status_code == 200) {
                auto parsed = Json::parse(reply->body);
                if (parsed.is_object() && parsed.value("schema", 0) == 1) data = std::move(parsed);
            }
        } catch (const std::exception&) {
            // Clear previous highlights if the local service is unavailable.
        }
        try {
            if (needs_dryer_detail(data,dryer_jack)) {
                auto req = std::make_shared<HttpRequest>();
                req->url = "http://127.0.0.1:7125/printer/objects/query?ace=aces";
                req->method = HTTP_GET;
                req->timeout = 2;
                const auto reply = requests::request(req);
                if (reply && reply->status_code==200) {
                    const auto frame=Json::parse(reply->body);
                    add_dryer_detail(data,dryer_jack,frame.at("result").at("status").at("ace").at("aces"));
                }
            }
        } catch (const std::exception&) {
            // No confirmed idle phase. Preserve stop and do not infer a start.
        }
        if (!read_calibration && dryer_jack.empty() && data.value("health","")=="live") fetch_labels(data);
        if (read_calibration) try {
            auto req = std::make_shared<HttpRequest>();
            req->url = "http://127.0.0.1:7138/v1/calibration";
            req->method = HTTP_GET;
            req->timeout = 3;
            const auto reply = requests::request(req);
            if (reply && reply->status_code == 200) {
                auto parsed = Json::parse(reply->body);
                if (parsed.is_object() && parsed.value("schema", 0) == 1)
                    calibration = std::move(parsed);
            }
        } catch (const std::exception&) {
            // The material inventory remains available if calibration is offline.
        }
        ui::queue_update([weak, generation, data = std::move(data), calibration = std::move(calibration)]() mutable {
            if (auto active = weak.lock()) {
                active->pending = false;
                if (generation != active->view_generation) {
                    poll(active);
                    return;
                }
                active->last_update = lv_tick_get();
                const auto c = calibration.value("calibration", Json::object());
                const int session = c.is_object() ? c.value("session_id", -1) : -1;
                if (!c.is_object() || c.value("state", std::string("idle")) == "idle") {
                    active->calibration_route_synced = false;
                    active->calibration_session_id = -1;
                } else if (!active->calibration_route_synced
                           || active->calibration_session_id != session) {
                    const int ace = c.contains("ace") && c["ace"].is_number_integer()
                        ? c["ace"].get<int>() : -1;
                    for (const auto& hub : calibration.value("hubs", Json::array())) {
                        const auto unit = hub.value("unit", Json::object());
                        if (hub.value("state", std::string{}) == "online" && unit.is_object()
                            && unit.value("upstream_index", -2) == ace) {
                            active->selected_jack = hub.value("jack", active->selected_jack);
                            break;
                        }
                    }
                    if (c.contains("slot") && c["slot"].is_number_integer())
                        active->selected_slot = c["slot"].get<int>();
                    if (c.contains("head") && c["head"].is_number_integer())
                        active->selected_head = c["head"].get<int>();
                    active->selected_scope = c.value("scope", active->selected_scope);
                    active->suggest_head = true;
                    active->calibration_route_synced = true;
                    active->calibration_session_id = session;
                }
                const bool calibration_changed = active->calibration != calibration;
                const std::string language = ui::locale_current_language();
                const bool language_changed = active->last_language != language;
                active->last_language = language;
                active->calibration = std::move(calibration);
                if (active->calibration_view) {
                    if (calibration_changed || language_changed) paint(*active, active);
                } else if (active->batch.running() || active->snapshot != data || calibration_changed || language_changed) {
                    clear_removed_labels(data);
                    if (active->picking) {
                        sync_preview(active->preview,data);
                    }
                    active->snapshot = std::move(data);
                    if (active->batch.running()) check_batch(active);
                    paint(*active, active);
                }
            }
        });
    });
}

lv_obj_t* setup(lv_obj_t* host) {
    auto* hub=make_box(host);
    lv_obj_set_size(hub,lv_pct(100),lv_pct(100));
    fill_obj(hub,kScreen(),0);
    auto* root = lv_obj_create(hub);
    lv_obj_add_flag(root,LV_OBJ_FLAG_HIDDEN);
    lv_obj_remove_style_all(root);
    lv_obj_set_size(root, lv_pct(100), lv_pct(100));
    lv_obj_set_flex_flow(root, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_scroll_dir(root, LV_DIR_VER);
    lv_obj_set_style_pad_all(root, 6, LV_PART_MAIN);
    lv_obj_set_style_pad_gap(root, 5, LV_PART_MAIN);
    auto* owner = new Owner(std::make_shared<Panel>());
    (*owner)->root = root;
    (*owner)->hub=hub;
    lv_obj_set_user_data(hub, owner);
    (*owner)->timer = lv_timer_create([](lv_timer_t* timer) {
        poll(*static_cast<Owner*>(lv_timer_get_user_data(timer)));
    }, 1500, owner);
    lv_obj_add_event_cb(hub, [](lv_event_t* e) {
        auto* ref = static_cast<Owner*>(lv_event_get_user_data(e));
        lv_timer_delete((*ref)->timer);
        delete ref;
    }, LV_EVENT_DELETE, owner);
    return hub;
}

class LengthOverlay final : public OverlayBase {
  public:
    HELIX_KIND_TAG(LengthOverlay)
    const char* get_name() const override { return "LengthOverlay"; }
    bool destroy_on_close() const override { return true; }
    lv_obj_t* create(lv_obj_t* parent) override {
        parent_screen_=parent;
        cleanup_called_=false;
        const char* attrs[]={"title",ui::locale_current_language()=="en"?"Path length":"长度测量",nullptr};
        overlay_root_=ui::create_xml_hidden(parent,"overlay_panel",attrs);
        if (!overlay_root_) return nullptr;
        auto* hub=setup(overlay_root_);
        lv_obj_set_name(hub,"overlay_content");
        lv_obj_remove_flag(hub,LV_OBJ_FLAG_IGNORE_LAYOUT);
        lv_obj_set_height(hub,0);
        lv_obj_set_flex_grow(hub,1);
        ui_overlay_panel_setup_standard(overlay_root_,parent);
        auto& owner=*static_cast<Owner*>(lv_obj_get_user_data(hub));
        panel_=owner;
        owner->calibration_view=true;
        owner->calibration={{"health","waiting"}};
        paint(*owner,owner);
        return overlay_root_;
    }
    void on_activate() override {
        OverlayBase::on_activate();
        if (auto owner=panel_.lock()) poll(owner);
    }
  private:
    std::weak_ptr<Panel> panel_;
};

void open_measurement() {
    lazy_global<LengthOverlay>("LengthOverlay").show(lv_screen_active());
}

void show(lv_obj_t* root) {
    auto& owner = *static_cast<Owner*>(lv_obj_get_user_data(root));
    if (owner->calibration_view || owner->mode || owner->picking) ++owner->view_generation;
    owner->calibration_view=owner->picking=owner->by_head=false;
    owner->mode=0;
    owner->batch={};
    owner->preview={};
    if (lv_tick_elaps(owner->last_update) > 4000) {
        ++owner->view_generation;
        owner->snapshot = nullptr;
        owner->calibration = {{"health", "waiting"}};
    }
    paint(*owner, owner);
    poll(owner);
}
} // namespace plugin_inventory
