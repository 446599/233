#!/usr/bin/env bash
# Build the screen alone. No plugin, PAxx, MultiACE or installer artifacts.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
bundles=$(cd "$here/../.." && pwd)
mkdir "${1:?pass a new output directory}"
out=$(cd "$1" && pwd)
if [[ -n "${SCREEN_BASELINE:-}" ]]; then
    SCREEN_BASELINE=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve(strict=True))' "$SCREEN_BASELINE")
fi
work=$(mktemp -d /tmp/233-ui-screen.XXXXXX)
echo "Screen build directory: $work"
"$here/prepare.sh" "$work/screen"
cd "$work/screen"

image=${SCREEN_IMAGE:-helixscreen/toolchain-snapmaker-u1:latest}
if ! docker image inspect "$image" >/dev/null 2>&1; then
    docker build -t "$image" -f docker/Dockerfile.snapmaker-u1 docker
fi
if [[ -n "${CJK_VF:-}" ]]; then
    cp "$CJK_VF" assets/fonts/NotoSansCJKsc-VF.ttf
fi
python3 "$bundles/full-system-1902/prepare_fonts_1908.py" .
if [[ -z "${LV_FONT_CONV:-}" ]]; then
    mkdir "$work/font-tools"
    cp "$bundles/native-ui/font-tools"/package*.json "$work/font-tools/"
    npm ci --prefix "$work/font-tools" --ignore-scripts --no-audit --no-fund
    export LV_FONT_CONV="$work/font-tools/node_modules/.bin/lv_font_conv"
fi
python3 scripts/regen_runtime_cjk.py
scripts/pool-docker.sh docker run --rm --user "$(id -u):$(id -g)" \
    -e HOME=/tmp -e CCACHE_DIR=/tmp/ccache -v "$PWD:/src" -w /src "$image" \
    make PLATFORM_TARGET=snapmaker-u1 SKIP_OPTIONAL_DEPS=1 DBGLEVEL=0 FAST_LINK=0 \
    ENABLE_REMOTE_CONTROL=yes ENABLE_DIAGNOSTIC_UPLOADS=no ENABLE_MOCKS=yes
docker run --rm "$image" cat /etc/ssl/certs/ca-certificates.crt > "$work/ca.crt"
python3 "$here/package.py" "$PWD" "$work/ca.crt" "$out/screen.tar.gz"
if [[ -n "${SCREEN_BASELINE:-}" ]]; then
    python3 "$here/delta.py" "$SCREEN_BASELINE" "$out/screen.tar.gz" "$out/screen-delta.tar.gz"
fi
