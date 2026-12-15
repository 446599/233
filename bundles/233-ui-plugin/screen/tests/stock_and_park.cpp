// Offline fixture. The generated include files use the staged screen functions.
#include <json.hpp>
#include <optional>
#include <functional>
#include <cassert>
#include <string>
#include <vector>
using Json = nlohmann::json;
constexpr uint32_t kAmsDefaultSlotColor = 0x808080;
struct Slot { int global_index; uint32_t color_rgb; std::string color_name; };
struct Unit { bool connected=true; };
struct AmsSystemInfo {
    int current_tool=0;
    bool held=false, head_focused_inventory=true;
    std::vector<Unit> units{{},{}};
    bool path_held(int) const {return held;}
} info;
struct AmsBackend {
    bool supported=true, ready=true;
    std::optional<int> routes[4]={4,1,2,3};
    bool supports_tool_park() const {return supported;}
    bool lane_records_ready() const {return ready;}
    AmsSystemInfo get_system_info() const {return info;}
    std::optional<int> head_source_slot(int head,const AmsSystemInfo&) {return routes[head];}
} device;
struct AmsState {
    static AmsState& instance() { static AmsState s; return s; }
    AmsBackend* get_backend(){return &device;}
};
namespace material_workspace {
    Slot slots[]={{0,1,""},{1,0x00ff00,""},{2,0xff0000,""},{3,0xffffff,""}};
    bool present=true;
    std::optional<int> physical;
    bool head_physical_presence(AmsBackend*,int){return present;}
    std::optional<int> head_physical_source(AmsBackend*,int){return physical;}
    const Slot* head_slot(const AmsSystemInfo&,int h){return h>=0&&h<4?&slots[h]:nullptr;}
    bool uses_external_spools(const AmsSystemInfo& i){return i.units.size()==1;}
    bool supports_head_inventory(const AmsSystemInfo& i){return i.head_focused_inventory || uses_external_spools(i);}
}
#include "stock.inc"

enum class ModalSeverity { Warning };
enum class FilamentMotion { Idle };
struct ConfirmOptions {int owner_token;const char* cancel_text;};
struct ToolState {
    int active=0;
    static ToolState& instance(){static ToolState t;return t;}
    int active_tool_index(){return active;}
};
struct Printer {
    int moving=0;
    Printer& print_state(){return *this;}
    int* get_machine_motion_blocked_subject(){return &moving;}
} printer;
Printer& get_printer_state(){return printer;}
int parks=0, motion=0, kFilamentMotionSubjectName=1;
void request_tool_park(Printer&){++parks;}
int* lv_xml_get_subject(void*,int){return &motion;}
int lv_subject_get_int(int* s){return *s;}
namespace fmt { std::string format(const char*,int){return "fixture";} }
std::function<void()> confirm;
void modal_confirm(const char*,const char*,ModalSeverity,const char*,std::function<void()> fn,ConfirmOptions){confirm=fn;}
#define NOTIFY_WARNING(msg) ((void)0)
struct Panel {
    bool visible_=true;
    int page_=9,session_=3,head_=0,busy_=0,nozzle_activation_ready_=1;
    struct Life {int token(){return 0;}} object_lifetime_;
    void refresh_nozzle(){}
    void press(std::string action="park_head"){
        confirm={};
        #include "park.inc"
    }
};
int main(){
    using namespace material_workspace;
    assert(!stock_lane(&device,info,0));
    for(int i=1;i<4;i++) assert(stock_lane(&device,info,i));
    device.routes[1].reset();
    assert(!stock_lane(&device,info,1));
    device.routes[1]=1;
    physical=4;
    assert(!stock_lane(&device,info,1));
    physical.reset();
    info.held=true;
    assert(!stock_lane(&device,info,1));
    info.held=false;
    Json view={{"health","live"},{"heads",Json::array()}};
    for(int i=0;i<4;i++) view["heads"].push_back({{"head",i},{"state","external"},{"presence",true},{"ace_driven",false},{"source",nullptr}});
    auto run=[&]{auto data=view; merge_stock_heads(data); return data.at("heads");};
    auto h=run();
    assert(!h[0].contains("stock_rgb") && h[1]["stock_rgb"]==0x00ff00 && h[2]["stock_rgb"]==0xff0000);
    present=false;
    assert(!run()[1].contains("stock_rgb"));
    present=true;
    view["heads"][1]["state"]="load_failed";
    assert(!run()[1].contains("stock_rgb"));
    view["heads"][1]["state"]="external";
    view["heads"][1]["ace_driven"]=true;
    assert(!run()[1].contains("stock_rgb"));
    view["heads"][1]["ace_driven"]=false;
    device.routes[1]=6;
    assert(!stock_lane(&device,info,1) && !run()[1].contains("stock_rgb"));
    info.head_focused_inventory=false;
    info.units.resize(1);
    assert(stock_lane(&device,info,1));
    Panel p;
    p.press();assert(confirm && !parks);
    ToolState::instance().active=1;confirm();assert(!parks);
    p.press();assert(!confirm);
    ToolState::instance().active=0;
    p.press();p.session_++;confirm();assert(!parks);
    p.press();printer.moving=1;confirm();assert(!parks);printer.moving=0;
    p.press();motion=1;confirm();assert(!parks);motion=0;
    p.press();p.visible_=false;confirm();assert(!parks);p.visible_=true;
    p.press();p.nozzle_activation_ready_=0;confirm();assert(!parks);p.nozzle_activation_ready_=1;
    p.press();info.current_tool=-1;confirm();assert(!parks);info.current_tool=0;
    p.press();assert(confirm);confirm();assert(parks==1);
}
