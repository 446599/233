// SPDX-License-Identifier: GPL-3.0-or-later
// The native hub owns the layout, the editor, and the resolved lane colors.
// The 233 view supplies presence, physical jack identity and action permissions.
namespace plugin_inventory {
Owner& controller(lv_obj_t* hub) {
    return *static_cast<Owner*>(lv_obj_get_user_data(hub));
}

struct Target {
    std::string jack, key, state, tag, material, color;
    std::string web_rgb, web_type;
    int ace=-1, slot=-1, head=-1;
    bool loaded=false;
    std::array<bool,4> enabled{};
    Json body(const std::string& action) const {
        Json cmd={{"action",action},{"jack",jack},{"unit_key",key},{"slot",slot}};
        if (action!="eject") cmd["head"]=head;
        return cmd;
    }
    std::string identity() const {
        return Json::array({key,slot,tag,material,color}).dump();
    }
};

// Service rows are in J order. Native cards are addressed by upstream ACE
// index. Never translate a card by its position, or a head number by its bay.
Target resolve(const Json& data,int ace,int slot,int head,bool pending) {
    Target t;
    if (ace<0 || ace>=4 || slot<0 || slot>=4 || !data.is_object()) return t;
    try {
        if (data.value("health","")!="live") return t;
        const auto& hubs=data.at("hubs");
        if (!hubs.is_array()) return t;
        const Json* match=nullptr;
        for (const auto& hub:hubs) {
            if (!hub.is_object() || !hub.contains("unit") || !hub.at("unit").is_object()) continue;
            const auto& unit=hub.at("unit");
            if (unit.value("upstream_index",-1)!=ace) continue;
            if (match) return {};
            match=&hub;
        }
        if (!match || match->value("state","")!="online") return {};
        const auto& unit=match->at("unit");
        t.jack=match->value("jack","");
        t.key=unit.value("key","");
        if (t.jack.size()!=2 || t.jack[0]!='J' || t.jack[1]<'1' || t.jack[1]>'4' ||
            t.key.empty() || &item_at(hubs,t.jack[1]-'1')!=match) return {};
        for (const auto& other:hubs) {
            if (&other==match) continue;
            auto u=other.value("unit",Json());
            if (other.value("jack","")==t.jack || (u.is_object() && u.value("key","")==t.key))
                return {};
        }
        const auto& row=item_at(match->at("slots"),slot);
        if (row.value("slot",-1)!=slot) return {};
        t.ace=ace; t.slot=slot; t.head=head;
        t.state=row.value("state","unknown");
        t.material=row.value("material","");
        if (row.contains("color") && row["color"].is_string()) t.color=row["color"].get<std::string>();
        if (row.contains("rfid") && row["rfid"].is_object()) t.tag=row["rfid"].value("uid","");
        const auto web=data.value("web_labels",Json::object());
        const auto label=web.value(std::to_string(ace)+"_"+std::to_string(slot),Json::object());
        if (label.is_object() && label.value("ace",ace)==ace && label.value("slot",slot)==slot) {
            if (label.contains("color") && label["color"].is_string()) t.web_rgb=label["color"].get<std::string>();
            if (label.contains("material") && label["material"].is_string()) t.web_type=label["material"].get<std::string>();
        }
        const auto& heads=data.at("heads");
        const auto& h=item_at(heads,head);
        const auto& loaded=row.at("loaded_heads");
        if (!loaded.is_array()) return {};
        t.loaded=loaded.size()==1 && loaded[0]==head;
        auto op=data.at("operation");
        const auto job=data.value("print_state","");
        const auto phase=data.at("calibration").value("state","");
        const bool free=!pending && op.is_object() && op.contains("active") && op["active"].is_null()
            && (job=="idle" || job=="standby" || job=="complete" || job=="cancelled")
            && (phase=="idle" || phase=="complete" || phase=="verified");
        const bool mapped=head>=0 && head<4 && h.value("head",-1)==head && h.value("ace_driven",false);
        const bool ready=t.state=="ready";
        t.enabled={free && mapped && ready && loaded.empty() && h.value("state","")=="empty",
                   free && mapped && t.loaded && h.value("state","")=="loaded",
                   free && ready && !row.value("eject_locked",true) && (loaded.empty() || (mapped && t.loaded)),
                   unit.value("has_dryer",false)};
        return t;
    } catch (const Json::exception&) { return {}; }
}

bool command_current(const Json& data,const Json& body) {
    try {
        if (!data.is_object() || !body.is_object()) return false;
        const auto a=body.value("action","");
        const int index=a=="load"?0:a=="unload"?1:a=="eject"?2:-1;
        if (index<0) return false;
        for (const auto& h:data.at("hubs")) {
            if (h.value("jack","")!=body.value("jack","")) continue;
            const int ace=h.at("unit").value("upstream_index",-1);
            const int slot=body.value("slot",-1);
            int head=body.value("head",-1);
            if (index==2) {
                const auto& used=item_at(h.at("slots"),slot).at("loaded_heads");
                if (used.size()==1) head=used.at(0).get<int>();
            }
            const auto t=resolve(data,ace,slot,head,false);
            return t.enabled[index] && t.body(a)==body;
        }
    } catch(const Json::exception&) {}
    return false;
}

Target target(lv_obj_t* hub,int ace,int slot,int head) {
    auto& p=*controller(hub);
    return resolve(p.snapshot,ace,slot,head,p.action_pending);
}

// The old editor submitted a vendor-specific sync operation which is absent
// from the installed service. Keep user changes in HelixScreen's own settings.
std::string label_path(Config& config,const Target& t) {
    return config.df()+"u1_screen_labels/"+t.jack+"_"+std::to_string(t.slot);
}

// Only invalidate a local label after positive empty evidence from the same
// unit. Missing telemetry and a temporarily disconnected box are not removal.
void clear_removed_labels(const Json& data) {
    auto* cfg=Config::get_instance();
    if (!cfg || !data.is_object() || !data.contains("hubs") || !data["hubs"].is_array()) return;
    bool changed=false;
    for (const auto& h:data["hubs"]) {
        if (!h.is_object() || !h.contains("unit") || !h["unit"].is_object()) continue;
        const auto& u=h["unit"];
        if (!u.contains("upstream_index") || !u["upstream_index"].is_number_integer()) continue;
        for (int i=0;i<4;++i) {
            const auto t=resolve(data,u["upstream_index"].get<int>(),i,-1,false);
            if (t.state!="empty") continue;
            const auto path=label_path(*cfg,t);
            const auto label=cfg->get<Json>(path,Json());
            if (label.is_object() && label.contains("unit") && label["unit"]==t.key) {
                cfg->set<Json>(path,Json());
                changed=true;
            }
        }
    }
    if (changed && !cfg->save()) ui_notification_info("耗材","屏幕标记未保存");
}

bool save_label(const Target& t,const std::string& material,uint32_t rgb) {
    auto* cfg=Config::get_instance();
    if (!cfg || t.key.empty() || t.state!="ready" || rgb>0xffffffu) return false;
    const auto path=label_path(*cfg,t);
    const Json previous=cfg->get<Json>(path,Json());
    const Json value={{"identity",t.identity()},{"unit",t.key},{"material",material},
                      {"rgb",rgb==0x808080u && t.color.empty()?Json():Json(rgb)}};
    cfg->set<Json>(path,value);
    if (cfg->get<Json>(path,Json())==value && cfg->save()) return true;
    cfg->set<Json>(path,previous);
    return false;
}

std::optional<uint32_t> parse_swatch(const std::string& s) {
    if (s.size()!=7 || s[0]!='#' || s.find_first_not_of("0123456789abcdefABCDEF",1)!=std::string::npos)
        return std::nullopt;
    return static_cast<uint32_t>(std::stoul(s.substr(1),nullptr,16));
}

template<class Card>
void decorate(Card& card,const Target& t) {
    if (!card.connected || card.ace<0) return;
    if (t.key.empty()) {
        // The native inventory remains readable when the action service is down.
        card.editable=false;
        return;
    }
    if (t.state=="empty" || t.state=="unknown") {
        card.has_color=card.has_weight=card.current=card.source_unknown=card.editable=false;
        card.empty=t.state=="empty";
        card.type=card.empty?"无耗材":"未知";
        return;
    }
    if (t.state!="ready" || card.empty) { card.editable=false; return; }
    // Preserve the native lane record. Fall back to an explicit device RGB,
    // including black, white and real #808080 (also the native sentinel).
    if (card.type=="未识别" && !t.material.empty()) card.type=t.material;
    if (!card.has_color) {
        if (auto rgb=parse_swatch(t.color)) {
            card.has_color=true;
            card.color_rgb=*rgb;
        }
    }
    if (auto* cfg=Config::get_instance()) {
        const auto label=cfg->get<Json>(label_path(*cfg,t),Json());
        if (label.is_object() && label.contains("identity") && label["identity"]==t.identity()
            && label.contains("material") && label["material"].is_string()) {
            if (label.contains("rgb") && label["rgb"].is_number_integer()
                && label["rgb"]>=0 && label["rgb"]<=0xffffff) {
                card.has_color=true;
                card.color_rgb=label["rgb"].get<uint32_t>();
            }
            card.type=label["material"].get<std::string>();
            if (card.type.empty()) card.type="未识别";
        }
    }
    if (auto rgb=parse_swatch(t.web_rgb)) {
        card.has_color=true;
        card.color_rgb=*rgb;
    }
    if (!t.web_type.empty()) card.type=t.web_type;
}

// resolve() has validated the physical jack, unit and slot. The visual
// column may refer to a different ACE in the head view.
int pick_port(const Target& t) {
    if (t.state!="ready" || t.key.empty() || t.slot<0 || t.slot>=4 ||
        t.jack.size()!=2 || t.jack[0]!='J' || t.jack[1]<'1' || t.jack[1]>'4') return -1;
    return t.jack[1]-'1';
}

void open_tool(lv_obj_t* hub,int id,int ace,int slot,int head) {
    auto& p=controller(hub);
    const auto t=target(hub,ace,slot,head);
    ++p->view_generation;
    p->selected_jack=t.key.empty()?"J1":t.jack;
    p->selected_slot=slot>=0 && slot<4?slot:0;
    p->selected_head=head>=0 && head<4?head:0;
    p->action_message.clear();
    p->route=Json::object();
    p->by_head=false;
    // The dryer is a temporary view. Keep the checked slots on return.
    p->mode=id==14?2:0;
    paint(*p,p);
    poll(p);
}

// The bottom row stays in the native overview. Only checked, current routes
// may enter confirmation. Never fall back to the previous single-card focus.
struct PickedTargets {
    std::array<std::vector<Target>,4> routes;
    unsigned heads=0;
    int same_head=0; // 1-based number for the conflict dialog
    void add(const Target& t) {
        // Check all selected mappings, including an already occupied head.
        if (t.head>=0 && t.head<4) {
            const unsigned bit=1u<<t.head;
            if ((heads&bit) && !same_head) same_head=t.head+1;
            heads|=bit;
        }
        for (size_t i=0;i<routes.size();++i) {
            if (!t.enabled[i]) continue;
            auto& list=routes[i];
            if (i==3 && std::any_of(list.begin(),list.end(),[&](const Target& x) {
                return x.key==t.key;
            })) continue;
            list.push_back(t);
        }
    }
    std::array<bool,4> available() const {
        return {same_head || !routes[0].empty(),!routes[1].empty(),!routes[2].empty(),!routes[3].empty()};
    }
};

PickedTargets picked_targets(const Panel& p) {
    PickedTargets result;
    if (!p.picking || p.action_pending || p.mode || !p.preview.count() ||
        !p.snapshot.is_object() || !p.snapshot.contains("hubs") ||
        !lv_subject_get_int(get_printer_state().network_state().get_nav_buttons_enabled_subject())) return result;
    const auto* backend=AmsState::instance().get_backend();
    if (!backend) return result;
    const auto info=backend->get_system_info();
    const bool idle=!ams_action_holds_system(info.action) &&
        !lv_subject_get_int(get_printer_state().print_state().get_job_holds_machine_subject());
    for (int j=0;j<4;++j) {
        if (!p.preview.masks[j]) continue;
        const auto& box=item_at(p.snapshot.at("hubs"),j);
        if (!box.contains("unit") || !box.at("unit").is_object()) continue;
        const auto& unit=box.at("unit");
        if (!unit.contains("upstream_index") || !unit.at("upstream_index").is_number_integer()) continue;
        const int ace=unit.at("upstream_index").get<int>();
        if (ace<0 || ace>=4) continue;
        for (int n=0;n<4;++n) {
            if (!p.preview.selected(j,n)) continue;
            const int global=multiace::bay_global(ace,n);
            const auto* source=info.unit_for_slot(global);
            const auto* slot=info.get_slot_global(global);
            if (!source || !source->connected || source->absent || !slot || slot->slot_index!=n ||
                slot->global_index!=global) continue;
            const int head=slot->mapped_tool;
            auto t=resolve(p.snapshot,ace,n,head,false);
            if (pick_port(t)!=j || t.key!=p.preview.keys[j]) continue;
            for (int i=0;i<3;++i) t.enabled[i]=t.enabled[i] && idle;
            t.enabled[0]=t.enabled[0] && slot->is_present() && !info.path_held(head) &&
                !head_has_filament(*backend,head);
            if (t.enabled[1]) {
                const auto& h=item_at(p.snapshot.at("heads"),head);
                t.enabled[1]=h.contains("source") && h.at("source")==Json{{"jack",t.jack},{"slot",n}};
            }
            result.add(t);
        }
    }
    return result;
}

// Store routes by physical jack, key, bay and mapping, in displayed J/slot order.
// Only the request inside each step goes to the existing single-action endpoint.
std::vector<Json> picked_plan(const Panel& p,int index) {
    if (index<0 || index>2) return {};
    const auto choices=picked_targets(p);
    const auto& list=choices.routes[index];
    if ((index==0 && choices.same_head) || static_cast<int>(list.size())!=p.preview.count()) return {};
    std::vector<Json> plan;
    for (const auto& t:list) {
        const int port=pick_port(t);
        const auto& row=p.snapshot.at("hubs").at(port).at("slots").at(t.slot);
        const auto cmd=t.body(index==0?"load":index==1?"unload":"eject");
        if (!command_current(p.snapshot,cmd)) return {};
        plan.push_back({{"body",cmd},{"port",port},{"ace",t.ace},{"mapped_head",t.head},
                        {"loaded",row.at("loaded_heads")},{"tag",t.tag}});
    }
    return plan;
}

void stop_batch(Panel& p,const char* reason) {
    if (!p.batch.running()) return;
    auto msg=fmt::format("{} · 已完成 {}/{}",reason,p.batch.next,p.batch.steps.size());
    p.batch={};
    ui_notification_error("耗材",msg.c_str(),true);
}

void send_next(Owner p) {
    if (!p->batch.running()) return;
    const auto& step=p->batch.current();
    const auto& body=step.at("body");
    const int index=body.at("action")=="load"?0:body.at("action")=="unload"?1:2;
    const auto now=picked_plan(*p,index);
    if (!lv_obj_is_visible(p->hub) || lv_tick_elaps(p->last_update)>5000 ||
        now.size()!=p->batch.steps.size()-p->batch.next ||
        !std::equal(now.begin(),now.end(),p->batch.steps.begin()+p->batch.next)) {
        stop_batch(*p,"料路已变化，停止后续操作");
        paint(*p,p);
        return;
    }
    p->batch.sent=lv_tick_get();
    p->batch.receipt=nullptr;
    const auto progress=fmt::format("{}/{} · {} · 槽 {}",p->batch.next+1,p->batch.steps.size(),
                                    body.at("jack").get<std::string>(),body.at("slot").get<int>()+1);
    ui_notification_info("耗材",progress.c_str());
    post_action(p,body,false,true);
    paint(*p,p);
}

void check_batch(Owner p) {
    auto& batch=p->batch;
    if (!batch.running() || p->action_pending || batch.receipt.is_null()) return;
    if (!p->picking || !lv_obj_is_visible(p->hub)) {
        batch={};
        return;
    }
    const auto result=batch_result(batch,p->snapshot,lv_tick_elaps(batch.sent));
    if (result==BatchResult::Waiting) return;
    if (result==BatchResult::Stop) {
        stop_batch(*p,"未确认完成，停止后续操作");
        return;
    }
    const auto& step=batch.current();
    const int port=step.at("port").get<int>();
    if (p->preview.keys[port]==step.at("body").at("unit_key"))
        p->preview.masks[port]&=~(1u<<step.at("body").at("slot").get<int>());
    ++batch.next;
    if (!batch.running()) {
        batch={};
        ui_notification_info("耗材","所选槽位操作完成");
        return;
    }
    send_next(p);
}

void picked_action(lv_obj_t* hub,int index) {
    auto& p=controller(hub);
    if (!p->picking || index<0 || index>3 || p->action_pending || p->batch.running()) return;
    const auto choices=picked_targets(*p);
    if (index==0 && choices.same_head) {
        const auto title=fmt::format("喷头 {} 无法进料",choices.same_head);
        if (!helix::ui::modal_alert(title.c_str(),"同一喷头只能选一个进料槽。",ModalSeverity::Error,"确定"))
            ui_notification_error("无法进料","同一喷头只能选一个进料槽。",true);
        return;
    }
    const auto& list=choices.routes[index];
    if (list.empty() || lv_tick_elaps(p->last_update)>5000) {
        poll(p);
        ui_notification_info("耗材","请重新确认耗材状态");
        return;
    }
    if (index==3) {
        if (list.size()>1) {
            ui_notification_info("烘干","烘干按整盒设置，请只选同一台 ACE 的槽。");
            return;
        }
        const auto& t=list.front();
        open_tool(hub,14,t.ace,t.slot,t.head);
        return;
    }
    const auto plan=picked_plan(*p,index);
    if (plan.empty()) {
        ui_notification_error("耗材","部分所选槽位不可操作，请检查后重新选择。",true);
        return;
    }
    std::string detail;
    for (const auto& step:plan) {
        const auto& cmd=step.at("body");
        const auto jack=cmd.at("jack").get<std::string>();
        const int slot=cmd.at("slot").get<int>()+1;
        if (index==2) {
            if (detail.empty() || detail.rfind(jack)==std::string::npos) {
                if (!detail.empty()) detail+="\n";
                detail+=jack+" · 槽 ";
            } else detail+="、";
            detail+=std::to_string(slot);
        } else {
            if (!detail.empty()) detail+="\n";
            detail+=fmt::format("{} · 槽 {} · 喷头 {}",jack,slot,cmd.at("head").get<int>()+1);
        }
    }
    if (index==2) detail+="\n如有喷头在用，将先退料。";
    const auto title=fmt::format("{} · {} 个槽",index==0?"依次进料":index==1?"从喷头退出":"完全退出 ACE",plan.size());
    const auto weak=std::weak_ptr<Panel>(p);
    const auto generation=p->view_generation;
    helix::ui::ConfirmOptions opts;
    opts.cancel_text="取消";
    if (!helix::ui::modal_confirm(title.c_str(),detail.c_str(),ModalSeverity::Warning,"确认",
        [weak,generation,plan,index] {
            auto active=weak.lock();
            if (!active || !active->picking || generation!=active->view_generation ||
                !lv_obj_is_visible(active->hub) || active->batch.running() || active->action_pending) return;
            if (picked_plan(*active,index)!=plan) {
                ui_notification_error("耗材","料路已变化，请重新确认。",true);
                return;
            }
            active->batch.steps=plan;
            send_next(active);
        },opts)) ui_notification_info("耗材","无法打开确认框");
}

void native_action(lv_obj_t* hub,int index,int ace,int slot,int head) {
    auto& p=controller(hub);
    if (p->picking) return;
    const auto t=target(hub,ace,slot,head);
    if (index<0 || index>3 || !t.enabled[index] || lv_tick_elaps(p->last_update)>5000) {
        poll(p);
        ui_notification_info("耗材","请重新确认耗材状态");
        return;
    }
    if (index==3) { open_tool(hub,14,ace,slot,head); return; }
    confirm_request(p,t.body(index==0?"load":index==1?"unload":"eject"));
}
// Screen metadata only. The web service replaces a whole record on POST.
Json label_request(bool write=false, const Json& body=Json(), bool material=false) {
    auto req=std::make_shared<HttpRequest>();
    req->url=material?"http://127.0.0.1:7138/v1/material":"http://127.0.0.1:7126/api/slot-override";
    req->method=write?HTTP_POST:HTTP_GET;
    req->timeout=3;
    if (write) { req->content_type=APPLICATION_JSON; req->body=body.dump(); }
    const auto response=requests::request(req);
    if (!response || response->status_code!=200) return {};
    return Json::parse(response->body,nullptr,false);
}
void fetch_labels(Json& data) {
    try {
        auto labels=label_request();
        if (labels.contains("overrides") && labels["overrides"].is_object())
            data["web_labels"]=std::move(labels["overrides"]);
    } catch (...) {}
}
void sync_label(Owner panel,Target t,std::string material,uint32_t rgb) {
    if (panel->action_pending) return;
    panel->action_pending=true;
    http::HttpExecutor::control().submit([weak=std::weak_ptr<Panel>(panel),t,material,rgb] {
        bool ok=false;
        try {
            const auto key=fmt::format("{}_{}",t.ace,t.slot);
            const auto rows=label_request().at("overrides");
            auto body=rows.value(key,Json::object());
            const auto live=resolve(label_request(false,Json(),true),t.ace,t.slot,t.head,false);
            if (live.state=="ready" && live.identity()==t.identity() && live.jack==t.jack &&
                body.is_object() && body.value("color","")==t.web_rgb && body.value("material","")==t.web_type) {
                body["ace"]=t.ace; body["slot"]=t.slot;
                body["material"]=material; body["color"]=fmt::format("#{:06X}",rgb&0xffffff);
                if (label_request(true,body).value("ok",false)) {
                    auto check=label_request().at("overrides").at(key);
                    ok=check.at("color")==body["color"] && check.at("material")==material;
                }
            }
        } catch (...) {}
        ui::queue_update([weak,t,material,rgb,ok] {
            if (auto p=weak.lock()) {
                p->action_pending=false;
                if (ok) {
                    save_label(t,material,rgb);
                    p->snapshot["web_labels"][fmt::format("{}_{}",t.ace,t.slot)]={{"color",fmt::format("#{:06X}",rgb)},{"material",material}};
                    paint(*p,p);
                } else ui_notification_error("耗材","同步失败，请刷新后重试",true);
                ++p->view_generation;
                poll(p);
            }
        });
    });
}

void publish_colors(const Json& data) {
    const auto heads=data.is_object() && data.value("health","")=="live"?data.value("heads",Json::array()):Json::array();
    for (int i=0;i<4;i++) {
        const auto& h=item_at(heads,i);
        auto name=fmt::format("u1_lane_{}",i);
        auto subject=[&](const char* suffix){return lv_xml_get_subject(nullptr,(name+suffix).c_str());};
        auto* has=subject("_has_color");auto* color=subject("_color");
        if (!has || !color) continue;
        std::optional<uint32_t> rgb;
        if (h.value("head",-1)==i &&
            (h.value("state","")=="loaded" || (h.value("state","")=="external" &&
             h.contains("ace_driven") && h["ace_driven"]==false && h.contains("stock_rgb"))) &&
            h.contains("presence") && h["presence"]==true) {
            if (h.value("state","")=="external") rgb=h.at("stock_rgb").get<uint32_t>();
            else if (h.contains("color") && h["color"].is_string()) rgb=parse_swatch(h["color"].get<std::string>());
            auto src=h.value("source",Json());
            if (src.is_object()) for (const auto& box:data.at("hubs")) {
                if (box.value("jack","")!=src.value("jack","") || !box.at("unit").is_object()) continue;
                auto t=resolve(data,box.at("unit").value("upstream_index",-1),src.value("slot",-1),i,false);
                if (!t.loaded || t.state!="ready") continue;
                struct Sample {
                    bool connected=true,empty=false,has_color=false,has_weight=false,current=false,source_unknown=false,editable=false;
                    int ace=0;uint32_t color_rgb=0;std::string type;
                } sample;
                decorate(sample,t);
                if (sample.has_color) rgb=sample.color_rgb;
            }
        }
        if (rgb && (lv_color_to_u32(lv_subject_get_color(color))&0xffffff)!=*rgb)
            lv_subject_set_color(color,lv_color_hex(*rgb));
        if (lv_subject_get_int(has)!=int(rgb.has_value())) lv_subject_set_int(has,rgb.has_value());
    }
}
// Keep the local head record authoritative only on a confirmed stock path.
// Do not turn a configured colour into a claim that filament is present.
void merge_stock_heads(Json& data) {
    auto* backend = AmsState::instance().get_backend();
    if (!backend || !backend->lane_records_ready() || !data.is_object() || data.value("health","")!="live" ||
        !data.contains("heads") || !data["heads"].is_array()) return;
    const auto info = backend->get_system_info();
    if (!material_workspace::supports_head_inventory(info) || info.units.empty() ||
        !info.units.front().connected) return;
    for (int i=0; i<4 && size_t(i)<data["heads"].size(); ++i) {
        auto& h=data["heads"][i];
        const auto* lane=material_workspace::head_slot(info,i);
        if (!lane || lane->global_index!=i || !h.is_object() || h.value("head",-1)!=i ||
            h.value("state","")!="external" || !h.contains("ace_driven") || h["ace_driven"]!=false ||
            info.path_held(i) || material_workspace::head_physical_source(backend,i) ||
            (!material_workspace::uses_external_spools(info) && backend->head_source_slot(i,info)!=i) ||
            h.value("source",Json()).is_object() || !h.contains("presence") || h["presence"]!=true ||
            material_workspace::head_physical_presence(backend,i)!=true) continue;
        if (lane->color_rgb==kAmsDefaultSlotColor && lane->color_name.empty()) continue;
        h["stock_rgb"]=lane->color_rgb & 0xffffffu;
    }
}
void watch_home(lv_obj_t* root) {
    if (!root) return;
    auto* timer=lv_timer_create([](lv_timer_t* timer){
        static bool pending=false;
        if (pending || !lv_obj_is_visible(static_cast<lv_obj_t*>(lv_timer_get_user_data(timer)))) return;
        pending=true;
        http::HttpExecutor::fast().submit([] {
            Json data;
            try { data=label_request(false,Json(),true); if (data.is_object()) fetch_labels(data); } catch (...) {}
            ui::queue_update([data=std::move(data)]() mutable {
                pending=false;
                try { merge_stock_heads(data); publish_colors(data); } catch (const Json::exception&) {}
            });
        });
    },1200,root);
    lv_obj_add_event_cb(root,[](lv_event_t* e){lv_timer_delete(static_cast<lv_timer_t*>(lv_event_get_user_data(e)));},LV_EVENT_DELETE,timer);
    lv_timer_ready(timer);
}
} // namespace plugin_inventory
