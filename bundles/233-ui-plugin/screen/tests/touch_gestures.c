// Run with the LVGL built from the staged screen tree and an in-memory display.
#include "lvgl.h"
#include <assert.h>
#include <stdio.h>
static lv_indev_t *pointer;
static lv_indev_data_t sample;
static unsigned clicks, changes;
static void read_touch(lv_indev_t *dev, lv_indev_data_t *out) { *out = sample; }
static void count(lv_event_t *e) {
    if(lv_event_get_code(e)==LV_EVENT_CLICKED) ++clicks;
    if(lv_event_get_code(e)==LV_EVENT_VALUE_CHANGED) ++changes;
}
static void touch(int x, int y, int down) {
    lv_tick_inc(18);
    sample.point=(lv_point_t){x,y};
    sample.state=down ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
    lv_indev_read(pointer);
}
static void flush(lv_display_t *d, const lv_area_t *a, uint8_t *p) { lv_display_flush_ready(d); }
int main(void) {
    static uint8_t buffer[480*320*2];
    lv_init();
    lv_display_t *d=lv_display_create(480,320);
    lv_display_set_color_format(d,LV_COLOR_FORMAT_RGB565);
    lv_display_set_buffers(d,buffer,NULL,sizeof(buffer),LV_DISPLAY_RENDER_MODE_FULL);
    lv_display_set_flush_cb(d,flush);
    pointer=lv_indev_create();
    lv_indev_set_type(pointer,LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(pointer,read_touch);
    lv_indev_set_scroll_limit(pointer,8);
    lv_obj_t *page=lv_screen_active();
    lv_obj_set_scroll_dir(page,LV_DIR_VER);
    lv_obj_t *toggle=lv_obj_create(page);
    lv_obj_set_size(toggle,260,64);
    lv_obj_set_pos(toggle,40,20);
    lv_obj_set_checkable(toggle,true);
    lv_obj_set_scrollable(toggle,false);
    lv_obj_add_event_cb(toggle,count,LV_EVENT_ALL,NULL);
    lv_obj_t *slider=lv_slider_create(page);
    lv_obj_set_size(slider,320,30);
    lv_obj_set_pos(slider,40,180);
    lv_slider_set_value(slider,50,LV_ANIM_OFF);
    lv_obj_add_event_cb(slider,count,LV_EVENT_VALUE_CHANGED,NULL);
    lv_obj_update_layout(page);
    touch(70,45,1);touch(92,67,1);touch(70,45,1);touch(70,45,0);
    assert(!clicks && !changes && !lv_obj_has_state(toggle,LV_STATE_CHECKED));
    touch(70,45,1);touch(72,46,0);
    assert(clicks==1 && changes==1 && lv_obj_has_state(toggle,LV_STATE_CHECKED));
    changes=0;
    touch(110,195,1);touch(121,214,1);touch(132,238,1);touch(132,238,0);
    assert(!changes && lv_slider_get_value(slider)==50);
    touch(200,195,1);touch(245,197,1);touch(299,199,1);touch(299,199,0);
    assert(changes && lv_slider_get_value(slider)>75);
    touch(119,195,1);touch(120,195,0);
    assert(lv_slider_get_value(slider)>=23 && lv_slider_get_value(slider)<=27);
    lv_obj_t *tail=lv_obj_create(page);
    lv_obj_set_pos(tail,10,700);
    lv_obj_update_layout(page);
    changes=0;
    touch(120,195,1);touch(122,190,1);touch(138,158,1);touch(159,127,1);touch(170,80,1);
    assert(lv_obj_get_scroll_y(page)>0);
    touch(170,80,0);
    assert(!changes && clicks==1);
    puts("PASS edge swipe, toggle tap, diagonal slider rejection, intentional drag, track tap, scroll over slider");
    lv_deinit();
}
// The screen's crash reporter is deliberately absent in this headless test.
void helix_lvgl_anomaly(const char *k,const char *v) { fprintf(stderr,"%s %s\n",k,v); assert(0); }
void helix_crash_note_async_del(const void *obj, const char *name) {}
void helix_crash_note_sync_del(const void *obj, const char *name) {}
void helix_crash_note_event(const void *obj,const void *target,unsigned int code) {}
void helix_crash_note_event_target_id(const char *name,const char *id) {}
int helix_get_text_bounds(unsigned long *a,unsigned long *b) { return 0; }
