#!/usr/bin/env bash
# Compile the staged LVGL on the host and replay pointer sequences without a printer.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "${1:?pass a prepared screen tree}" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
mkdir build
ln -s "$root/lib" lib
cat >lv_conf.h <<'EOF'
#ifndef LV_CONF_H
#define LV_CONF_H
#define LV_COLOR_FORMAT_DEFAULT LV_COLOR_FORMAT_RGB565
#define LV_USE_STDLIB_MALLOC LV_STDLIB_CLIB
#define LV_USE_STDLIB_STRING LV_STDLIB_CLIB
#define LV_USE_STDLIB_SPRINTF LV_STDLIB_CLIB
#define LV_USE_FS_MEMFS 1
#define LV_FS_MEMFS_LETTER 'A'
#define LV_USE_LOG 1
#define LV_LOG_PRINTF 1
#define LV_USE_FLEX 1
#define LV_USE_FONT_COMPRESSED 1
#define LV_USE_OBJ_NAME 1
#define LV_USE_OS LV_OS_NONE
#define LV_USE_SYSMON 0
#define LV_USE_DRAW_SW 1
#define LV_HELIX_THREAD_CHECK 0
#define LV_USE_ASSERT_NULL 1
#define LV_USE_ASSERT_MALLOC 1
#define LV_ASSERT_HANDLER __builtin_trap();
#endif
EOF
find lib/lvgl/src -name '*.c' -print0 | xargs -0 -P 4 -n 1 sh -c '
    cc -w -O0 -I. -Ilib -Ilib/lvgl -DLV_CONF_INCLUDE_SIMPLE -c "$0" -o "build/$(echo "$0" | tr / _).o"'
ar rcs lib.a build/*.o
cc -I. -Ilib -Ilib/lvgl -DLV_CONF_INCLUDE_SIMPLE "$here/touch_gestures.c" lib.a -o touch
./touch
