// U1 screen regression fixture. All RPCs stay in memory.
#include "json.hpp"
#include <atomic>
#include <cassert>
#include <functional>
#include <iostream>
#include <mutex>
using json = nlohmann::json;
namespace spdlog {
template<class... T> void warn(T...) {}
template<class... T> void error(T...) {}
template<class... T> void debug(T...) {}
template<class... T> void info(T...) {}
}
namespace fmt { std::string format(const char*, std::string value) {return value;} }
namespace helix::json_util {
const json* find_member(const json& j,const char* key) {return j.contains(key)? &j.at(key):nullptr;}
}
namespace helix::print_start { bool server_takes_tool_slots(const json&) {return false;} }
namespace rpc_error_policy {struct CallerIntent {bool silent, surfaces_errors;};}
enum class MoonrakerErrorType {TIMEOUT, CONNECTION_LOST, RPC};
struct MoonrakerError {
    MoonrakerErrorType type;
    int code=0;
    std::string message="failed";
    bool is_transport_loss() const {return type!=MoonrakerErrorType::RPC;}
};
enum class MoonrakerEventType {DISCOVERY_DEFERRED,DISCOVERY_FAILED};
struct PrinterDiscovery {void set_server_takes_print_start_tools(bool) {}};
struct Fake {
    uint64_t gen=1;
    int polls=0, probes=0, subscriptions=0;
    std::function<void(json)> reply;
    std::function<void(MoonrakerError)> fail;
    uint64_t connection_generation() const {return gen;}
    void emit_event(MoonrakerEventType,std::string,bool) {}
    void poll_klippy_state_until_settled() {++polls;}
    template<class A,class B,class... Args>
    void send_jsonrpc(std::string method,json,A ok,B error,Args...) {
        if(method=="server.info") ++probes;
        else {assert(method=="printer.objects.subscribe");++subscriptions;}
        reply=ok;fail=error;
    }
    void info(std::string value) { auto cb=reply;cb({{"result",{{"klippy_state",value}}}}); }
    void confirm() {auto cb=reply;cb({{"result",{{"status",json::object()}}}});}
};
enum class ConnectionState {CONNECTED,RECONNECTING};
struct MoonrakerDiscoverySequence {
    Fake client_;
    uint64_t discovery_generation_=0,discovery_sequence_=0;
    std::atomic<uint64_t> pending_retry_{0};
    std::atomic<bool> identified_{true},discovery_completed_{false};
    unsigned retry_ticks_=0,retry_delay_=0;
    bool partial_discovery_sent_=false,subscribed_=false;
    PrinterDiscovery hardware_;
    std::mutex hardware_mutex_,subscription_mutex_;
    json last_sent_objects_;
    std::function<void()> on_complete_discovery_;
    std::function<void(std::string)> on_error_discovery_;
    void reset_subscription_state(){subscribed_=false;}
    #include "reset.inc"
    void start(std::function<void(std::string)> on_error={}) {
        std::function<void()> on_complete=[]{};
        #include "start.inc"
        continue_discovery(seq);
    }
    void tick(int n=1,ConnectionState c=ConnectionState::CONNECTED) {
        std::atomic<ConnectionState> connection_state_{c};
        auto& discovery_=*this;
        while(n-->0) {
            #include "tick.inc"
            (void)state;
        }
    }
    void discover_power_devices(){}
    void discover_sensors(){}
    void drain_pending_refresh(){}
    void reject_extras(const json&){}
    json merge_subscription_objects(json app,const json&){return app;}
    void finish_discovery_subscription(const PrinterDiscovery&,size_t,const json& result){
        discovery_completed_.store(result.contains("result"));
    }
    bool is_stale() const;
    bool is_current_sequence(uint64_t) const;
    bool defer_discovery(uint64_t);
    void klippy_disconnected();
    void retry_deferred();
    void continue_discovery(uint64_t);
    void send_discovery_subscribe(uint64_t,const PrinterDiscovery&,const json&,const json&);
    void continue_discovery_objects(uint64_t seq) {
        send_discovery_subscribe(seq,hardware_,{{"webhooks",nullptr}},json::object());
    }
};
#include "methods.inc"
int main() {
    MoonrakerDiscoverySequence d;
    auto& c=d.client_;
    d.start();c.info("startup");
    d.start();c.info("startup"); // ready event received 475 ms before server.info is settled
    d.tick();
#if !FIXED
    assert(c.probes==2 && c.subscriptions==0);
    std::cout<<"222 reproduced: no subscription after early ready event\n";
#else
    assert(c.probes==3);
    d.tick(8);assert(c.probes==3);
    c.info("ready");assert(c.subscriptions==1);
    d.tick(5);assert(c.subscriptions==1 && c.probes==3);
    c.confirm();d.tick(30);assert(c.probes==3 && d.subscribed_);
    d.klippy_disconnected();assert(!d.subscribed_);
    d.tick();c.info("disconnected");
    d.tick();assert(c.probes==4);
    d.tick();assert(c.probes==5);
    for(int i=0;i<10;++i){c.info("startup");d.tick(4);}
    assert(c.probes==15 && c.polls==3);
    c.info("ready");c.confirm();assert(d.subscribed_ && c.subscriptions==2);
    d.start();auto stale=c.reply;c.info("startup");d.start();stale({{"result",{{"klippy_state","ready"}}}});
    d.tick(4);assert(c.subscriptions==2 && c.probes==17);
    c.info("ready");auto fail=c.fail;fail({MoonrakerErrorType::TIMEOUT});
    d.tick();assert(c.probes==18);c.info("ready");c.confirm();assert(c.subscriptions==4);
    d.start();c.info("startup");d.reset_completion();d.tick(8);assert(c.probes==19);
    d.start();c.info("startup");++c.gen;d.tick(8);assert(c.probes==20);
    d.start();c.info("error");d.tick(8);assert(c.probes==21);
    d.start();fail=c.fail;fail({MoonrakerErrorType::RPC,401});d.tick(8);assert(c.probes==22);
    int errors=0;d.start([&](auto){++errors;});c.info("startup");d.tick(5);
    assert(errors==1 && c.probes==23);
    d.start();c.info("shutdown");c.confirm();assert(c.subscriptions==5);
    d.start();fail=c.fail;fail({MoonrakerErrorType::TIMEOUT});
    d.tick(5,ConnectionState::RECONNECTING);assert(c.probes==25);
    d.tick();assert(c.probes==26);c.info("ready");c.confirm();d.tick(8);
    assert(c.subscriptions==6 && c.probes==26);
    std::cout<<"223 PASS early ready, late/missed notification, single flight, backoff, stale replies, RPC timeout, auth, wizard, shutdown and socket reset\n";
#endif
}
