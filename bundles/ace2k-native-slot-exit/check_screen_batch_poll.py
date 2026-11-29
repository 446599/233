from pathlib import Path
import subprocess
import sys
import tempfile

source = Path(sys.argv[1]).resolve()
src = (source / 'src/ui/filament/u1_filament_overview.cpp').read_text()
f = src[
    src.index('void U1FilamentOverview::poll_batch()') : src.index(
        'void U1FilamentOverview::next_batch_task()'
    )
]
confirm = (
    src[
        src.index('void U1FilamentOverview::confirm_action()') : src.index(
            '    if (!batch_action_.empty()) { start_batch(); return; }',
            src.index('void U1FilamentOverview::confirm_action()'),
        )
    ]
    + '}\n'
)
pre = r'''
#include "json.hpp"
#include <cassert>
#include <iostream>
#include <memory>
#include <vector>
#include <functional>
using json=nlohmann::json;
struct Widget { bool disabled=false; std::string text; Widget* child=nullptr; };
void lv_label_set_text(Widget* w,const char* t){w->text=t;}
void lv_obj_set_disabled(Widget* w,bool v){w->disabled=v;}
Widget* lv_obj_get_child(Widget* w,int){return w->child?w->child:w;}
namespace fmt {template<class... T> std::string format(const char*,T...){return "row";}}
namespace u1_filament {bool material_batch_slot_finished(std::string s){return s=="complete"||s=="cancelled"||s=="failed"||s=="rejected"||s=="recovery";}}
json response; std::string response_error; int requests=0;
namespace material_workspace {template<class F> void request(const char*,json,F f,bool){++requests; f(response,response_error);}}
class U1FilamentOverview { public:
 bool batch_progress_=true,batch_pending_=false,batch_polling_=false,batch_awaiting_=false,batch_finished_=false;
 std::string active_batch_="B"; unsigned long batch_view_generation_=1; std::shared_ptr<int> batch_lifetime_=std::make_shared<int>(1);
 std::vector<std::string> batch_task_ids_; std::vector<bool> batch_task_stoppable_; size_t batch_task_index_=0;
 Widget target,body,cancel,next,ok; Widget *confirm_target_=&target,*confirm_body_=&body,*confirm_cancel_=&cancel,*batch_next_=&next,*confirm_ok_=&ok;
 void poll_batch();
 void confirm_action();
 void confirm_batch_parking(){assert(false);}
 void show_hub(){assert(false);}
 void refresh(){assert(false);}
};
'''
post = r'''
int main(){U1FilamentOverview u; u.batch_awaiting_=true; u.batch_finished_=true; u.batch_task_ids_.push_back("stale"); u.batch_task_stoppable_.push_back(true);
 response=json::object();response_error="timeout";u.poll_batch();assert(u.cancel.disabled&&u.next.disabled&&!u.ok.disabled&&u.target.text=="任务状态未确认"&&!u.batch_awaiting_&&!u.batch_finished_&&u.batch_task_ids_.empty());std::cout<<"timeout => all stop/next disabled, refresh enabled, polling="<<u.batch_polling_<<"\n";
 response_error="";response={{"tasks",json::array({{{"id","T"},{"state","native"},{"ace",0},{"slot",0}}})}};u.confirm_action();assert(requests==2&&!u.cancel.disabled&&!u.ok.disabled&&!u.batch_finished_);std::cout<<"manual refresh => native recovered, stop and refresh enabled\n";
 response={{"tasks",json::array({{{"id","T"},{"state","complete"},{"ace",0},{"slot",0}}})}};u.poll_batch();assert(u.batch_finished_&&!u.ok.disabled&&u.cancel.disabled);std::cout<<"complete => done enabled, stop disabled\n";
 response={{"tasks",json::array()}};u.poll_batch();assert(!u.batch_finished_&&!u.ok.disabled&&u.cancel.disabled&&u.next.disabled&&u.batch_task_ids_.empty());std::cout<<"empty tasks => unconfirmed, stop/next disabled, refresh enabled\n";
 std::cout<<"PASS production poll_batch compiled, requests="<<requests<<"\n";
}
'''
with tempfile.TemporaryDirectory(prefix='u1-batch-poll-') as directory:
    p = Path(directory)
    (p / 'poll.cpp').write_text(pre + f + confirm + post)
    subprocess.run(
        [
            'c++',
            '-std=c++17',
            '-I' + str(source / 'lib/libhv/cpputil'),
            str(p / 'poll.cpp'),
            '-o',
            str(p / 'poll'),
        ],
        check=True,
    )
    subprocess.run([str(p / 'poll')], check=True)
