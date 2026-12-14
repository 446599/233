// Local adapter for exercising the shipped slot/action resolver without a printer.
#define FMT_HEADER_ONLY
#include "format.h"
#include <functional>
struct Panel {
    SlotBatch batch;
    void* hub=nullptr;
    unsigned view_generation=0;
    bool calibration_view=false,dryer_layout=false,dashboard=false;
    Json commands[4];
    int buttons[16]{};
    std::string action_message,calibration_message;
    SlotPreview preview;
    Json snapshot;
    bool picking=true, action_pending=false;
    int mode=0, last_update=0;
};
struct FakeSlot {
    int slot_index=0,global_index=0,mapped_tool=0;
    bool present=true;
    bool is_present() const { return present; }
};
struct AmsState {
    bool connected=true,absent=false,held=false,loaded=false;
    bool online=true,job=false;
    int action=0;
    FakeSlot slots[16];
    static AmsState& instance(){static AmsState mock;return mock;}
    AmsState* get_backend(){return this;}
    AmsState get_system_info()const{return *this;}
    const AmsState* unit_for_slot(int g)const{return g>=0 && g<16?this:nullptr;}
    const FakeSlot* get_slot_global(int g)const{return g>=0 && g<16?slots+g:nullptr;}
    bool path_held(int)const{return held;}
    AmsState& network_state(){return *this;}
    AmsState& print_state(){return *this;}
    bool get_job_holds_machine_subject(){return job;}
    bool get_nav_buttons_enabled_subject(){return online;}
};
namespace multiace { int bay_global(int a,int n){return 4*a+n;} }
AmsState& get_printer_state(){return AmsState::instance();}
bool lv_subject_get_int(bool x){return x;}
bool ams_action_holds_system(int x){return x!=0;}
bool head_has_filament(const AmsState& a,int){return a.loaded;}
using lv_obj_t=std::shared_ptr<Panel>;
auto& controller(lv_obj_t* obj){return *obj;}
int lv_tick_elaps(int n){return n;}
int polls=0;
void poll(lv_obj_t&){++polls;}
using Owner=lv_obj_t;
int dryer=-1;
void open_tool(lv_obj_t*,int id,int ace,int,int){assert(id==14);dryer=ace;}
std::vector<Json> requests_sent;
std::function<void()> accept;
std::string error,detail;
bool visible=true;
int dialogs=0;
void ui_notification_error(const char*,const char* reason,bool){error=reason;}
bool lv_obj_is_visible(void*){return visible;}
uint32_t lv_tick_get(){return 1;}
enum class ModalSeverity { Warning, Error };
namespace helix::ui {
struct ConfirmOptions {const char* cancel_text;};
bool modal_alert(const char* title,const char* msg,ModalSeverity level,const char* ok){
    assert(level==ModalSeverity::Error && std::string(ok)=="确定");
    error=std::string(title)+msg;return true;
}
bool modal_confirm(const char*,const char* msg,ModalSeverity,const char*,
                   std::function<void()> cb,ConfirmOptions){
    ++dialogs;
    detail=msg;
    accept=cb;
    return true;
}
}
void paint(Panel&,Owner){}
void stop_batch(Panel&,const char*);
constexpr int LV_STATE_DISABLED=1, HTTP_POST=5, APPLICATION_JSON=8;
bool lv_obj_has_state(int,int){return false;}
namespace http {
struct HttpExecutor {
    static HttpExecutor control(){return {};}
    void submit(std::function<void()> cb){cb();}
};
}
namespace ui {
std::string locale_current_language(){return "zh";}
void queue_update(std::function<void()> cb){cb();}
}
struct HttpRequest {
    std::string url,body;
    int method,content_type,timeout,status_code;
};
int reply_code=202;
namespace requests {
auto request(std::shared_ptr<HttpRequest> req) {
    assert(req->url=="http://127.0.0.1:7138/v1/action");
    Json cmd=Json::parse(req->body);
    requests_sent.push_back(cmd);
    Json target=cmd;
    if (cmd["action"]=="eject"){
        target["upstream_index"]=cmd["jack"]=="J1"?2:1;
        target["heads"]=Json::array();
    } else target.erase("unit_key");
    req->status_code=reply_code;
    req->body=Json({{"id",requests_sent.size()},{"state","accepted"},{"ok",true},
                    {"started_at",1.0},{"target",target}}).dump();
    return req;
}
}
#include "post.inc"
#include "picked.inc"
void test_actions(Json d) {
    auto p=std::make_shared<Panel>();
    auto& a=get_printer_state();
    auto& snap=p->snapshot;
    auto& batch=p->batch;
    auto& sent=requests_sent;
    auto& picked=p->preview;
    for (int i=0;i<16;++i) a.slots[i]={i%4,i,i/4==2?0:1,true};
    auto head=d["heads"][0]; head["head"]=1; head["presence"]=false;head["source"]=nullptr;
    d["heads"][0]["presence"]=false;d["heads"][0]["source"]=nullptr;
    d["heads"].push_back(head);
    auto slot=d["hubs"][0]["slots"][0];slot["slot"]=1;d["hubs"][0]["slots"].push_back(slot);
    auto second=d["hubs"][0];second["jack"]="J2";
    second["unit"]={{"key","unit-two"},{"upstream_index",1},{"has_dryer",true}};
    d["hubs"].push_back(second);
    auto reset=[&]{
        snap=d;picked={};batch={};sent.clear();dialogs=0;error.clear();detail.clear();accept={};
        picked.toggle(0,0,"unit-one");picked.toggle(1,0,"unit-two");
    };
    auto press=[&](int i){accept={};dryer=-1;error.clear();picked_action(&p,i);};
    auto finish=[&](int n,int i){
        const auto cmd=sent.at(n);
        auto& row=snap["hubs"][n]["slots"][0];
        auto& h=snap["heads"][n];
        if (i==0){
            h["state"]="loaded";h["presence"]=true;
            h["source"]={{"jack",cmd["jack"]},{"slot",0}};
            row["loaded_heads"]=Json::array({n});
        }else if(i==1){
            h["state"]="empty";h["presence"]=false;h["source"]=nullptr;
            row["loaded_heads"]=Json::array();
        }else row["state"]="empty";
        auto last=batch.receipt;
        last["state"]=i==2?"inlet_empty":"submitted";
        if(i==2)last["outcome"]="inlet_empty";
        snap["operation"]={{"active",nullptr},{"last",last}};
        sync_preview(picked,snap);
    };
    reset();picked={};
    for(int i=0;i<4;++i){press(i);assert(!accept&&dryer==-1);}
    reset();picked.toggle(1,0,"unit-two");picked.toggle(0,1,"unit-one");
    press(0);assert(!accept && error.find("喷头 1 无法进料")!=std::string::npos && sent.empty());
    assert(picked_targets(*p).available()[0]);
    a.loaded=true;press(0);assert(!accept && error.find("喷头 1 无法进料")!=std::string::npos && sent.empty());a.loaded=false;
    press(3);assert(dryer==2);
    press(2);assert(accept && detail.find("J1 · 槽 1、2")!=std::string::npos);
    reset();press(3);assert(dryer==-1);
    a.held=true;press(0);assert(!accept);a.held=false;
    a.job=true;press(2);assert(!accept);a.job=false;
    a.online=false;press(0);assert(!accept);a.online=true;
    p->last_update=5100;press(0);assert(!accept);p->last_update=0;
    p->action_pending=true;press(0);assert(!accept);p->action_pending=false;
    press(0);assert(accept && sent.empty());
    snap["hubs"][1]["unit"]["key"]="changed";accept();assert(sent.empty());
    for (int i=0;i<3;++i){
        reset();
        if(i==1){
            for(int n=0;n<2;n++){
                auto& h=snap["heads"][n];h["state"]="loaded";h["presence"]=true;
                h["source"]={{"jack",n?"J1":"J2"},{"slot",0}};
                snap["hubs"][n]["slots"][0]["loaded_heads"]=Json::array({n});
            }
            press(i);assert(!accept);
            for(int n=0;n<2;n++)snap["heads"][n]["source"]["jack"]=n?"J2":"J1";
        }
        press(i);assert(accept && sent.empty());accept();
        assert(batch.running() && sent.size()==1 && sent[0]["jack"]=="J1");
        snap["operation"]["active"]=batch.receipt;
        check_batch(p);assert(sent.size()==1);
        auto receipt=batch.receipt;
        finish(0,i);
        assert(batch_result(batch,snap,320000)==BatchResult::Stop);
        if(i==0){
            snap["heads"][0]["presence"]=false;
            check_batch(p);assert(sent.size()==1 && batch.running());
            snap["heads"][0]["presence"]=true;
        }
        check_batch(p);
        assert(batch.running() && sent.size()==2 && sent[1]["jack"]=="J2");
        assert(sent[0]["action"]==(i==0?"load":i==1?"unload":"eject"));
        finish(1,i);
        check_batch(p);check_batch(p);
        assert(!batch.running() && sent.size()==2 && dialogs==1 && !picked.count());
    }
    for(int scenario=0;scenario<10;++scenario){
        reset();press(0);assert(accept);accept();finish(0,0);
        auto& last=snap["operation"]["last"];
        if(scenario==0)last["ok"]=false;
        if(scenario==1)last["id"]=300;
        if(scenario==2)last["started_at"]=400;
        if(scenario==3)snap["health"]="offline";
        if(scenario==4)snap["hubs"][1]["unit"]["key"]="changed";
        if(scenario==5)snap["heads"][0]["source"]["slot"]=1;
        if(scenario==6)last["target"]["head"]=1;
        if(scenario==7)visible=false;
        if(scenario==8)batch={};
        if(scenario==9)a.slots[4].mapped_tool=0;
        check_batch(p);
        assert(!batch.running() && sent.size()==1);
        visible=true;a.slots[4].mapped_tool=1;
    }
    reset();reply_code=409;press(2);accept();assert(sent.size()==1 && !batch.running());reply_code=202;
    reset();press(2);accept();finish(0,2);
    snap["operation"]["last"]["outcome"]="inlet_occupied";
    check_batch(p);assert(!batch.running()&&sent.size()==1);
}
