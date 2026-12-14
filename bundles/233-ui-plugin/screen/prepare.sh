#!/usr/bin/env bash
# Export a private screen tree. Do not mix in the legacy material/batch routes.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
pin=4edbd50feb36e47d072b5cd4e516b9792b8b4ea9
mkdir "${1:?pass a new screen source directory}"
screen=$(cd "$1" && pwd)
git -C "$repo" archive "$pin:02-屏幕层/233-screen" | tar -x -C "$screen"
cd "$screen"

# Existing hunks are already in the vendored libraries. Only restore new files.
export GIT_CEILING_DIRECTORIES="$screen"
git -C lib/lvgl apply --include=src/misc/lv_helix_thread_check.h ../../patches/lvgl_thread_check_hook.patch
git -C lib/lvgl apply --include=src/drivers/display/drm/lv_linux_drm_egl_upload.h ../../patches/lvgl-egl-partial-upload.patch
git -C lib/libhv apply --include=base/dns_resolv.c --include=base/dns_resolv.h ../../patches/libhv-dns-resolver-fallback.patch
python3 scripts/check_patch_markers.py

PYTHONPATH="$repo/bundles/full-system-1902" python3 - <<'PY'
from pathlib import Path
from prepare_screen_1913 import restore_compact_controls
restore_compact_controls(Path.cwd())
PY
python3 "$here/stage.py" --with-views . src/ui/filament/u1_filament_overview.cpp
