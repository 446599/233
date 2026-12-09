#!/usr/bin/env bash
# Input is the pinned Actions ZIP selected by the build profile below.
set -euo pipefail
[[ $(id -u) == 0 ]] || { echo 'run as root to preserve squashfs ownership' >&2; exit 1; }
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
BASE_ZIP=$(realpath "${1:?usage: build_1916.sh base.zip output-directory [profile [screen.tar.gz screen.json]]}")
OUT=$(realpath -m "${2:?output directory required}")
PROFILE=${3:-1916}
COMPOSE="$HERE/compose_$PROFILE.py"
case "$PROFILE" in
    1916)
        BASE_VERSION=2.1.2-233-1902.15
        BASE_COMMIT=e8968dfb9e612a43d19d2127b688022095946428
        BASE_SHA=2ab4caeee2665f8083b638fd7a375c9dfbd25e0ba779794857329eda57a7834e
        VERSION=2.1.2-233-1902.16
        ;;
    1917)
        BASE_VERSION=2.1.2-233-1902.16
        BASE_COMMIT=aa8a76573b11f910d3a37de0e9bba2d57fc4c987
        BASE_SHA=f01eb5d4a088bcda7f368ffe4ede1edd1b04c49afc6d7d2b68535b6c06b674e0
        VERSION=2.1.2-233-1902.17
        ;;
    1918)
        BASE_VERSION=2.1.2-233-1902.17
        BASE_COMMIT=3b50fbbcc42d7cd60be4cab64cc907d6779b7b32
        BASE_SHA=7e6564245867dbabd5cf31474041a83c3cdc13a433c9a55b8770fe6b2a2d4c68
        VERSION=2.1.2-233-1902.18
        ;;
    1919)
        BASE_VERSION=2.1.2-233-1902.18
        BASE_COMMIT=1c4dd6cbc859691f64d474b76434f62be12e50f1
        BASE_SHA=a48dd44795050dda13e1fb433d647c35f0a3561120387a251e0d3a6de9b9107d
        VERSION=2.1.2-233-1902.19
        COMPOSE="$HERE/compose_1918.py"
        ;;
    1922|1923|1924|1925|1926|1927|1928|1929|1930|1931|1932|1933|1934|1935|1936|1937|1938|1939|1940|1941|1942|1943|1944)
        BASE_VERSION=2.1.2-233-1902.16
        BASE_COMMIT=aa8a76573b11f910d3a37de0e9bba2d57fc4c987
        BASE_SHA=f01eb5d4a088bcda7f368ffe4ede1edd1b04c49afc6d7d2b68535b6c06b674e0
        VERSION=2.1.2-233-1902.${PROFILE#19}
        if (( PROFILE >= 1924 )); then COMPOSE="$HERE/compose_1923.py"; fi
        ;;
    1947)
        BASE_VERSION=2.1.2-233-1902.46
        BASE_COMMIT=3cc51624f595f455884f371bdec45275447924b7
        BASE_SHA=0fd3f90ea1338b25716d4ccf41802576ef436f434f5dc1211c133ff2a9941585
        VERSION=2.1.2-233-1902.47
        ;;
    *) echo 'unrecognized candidate profile' >&2; exit 1 ;;
esac
FILE="U1_233_${VERSION}_upgrade.bin"
[[ ! -e "$OUT/$FILE" ]] || { echo 'output image already exists' >&2; exit 1; }
WORK=$(mktemp -d "${TMPDIR:-/tmp}/u1-unified-web.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
if (( PROFILE == 1947 )); then
    printf '%s  %s\n' "$BASE_SHA" "$BASE_ZIP/U1_233_${BASE_VERSION}_upgrade.bin" | sha256sum -c -
    BASE="$BASE_ZIP"
else
    printf '%s  %s\n' "$BASE_SHA" "$BASE_ZIP" | sha256sum -c -
    unzip -q "$BASE_ZIP" -d "$WORK/base"
    BASE="$WORK/base"
fi
(cd "$BASE" && sha256sum -c SHA256SUMS.txt)
[[ $(cat "$BASE/SOURCE_COMMIT.txt") == "$BASE_COMMIT" ]]
make -C "$REPO/tools" -j2
INPUT="$WORK/input"
"$REPO/scripts/helpers/unpack_firmware.sh" "$BASE/U1_233_${BASE_VERSION}_upgrade.bin" "$INPUT" | tee "$WORK/base-unpack.log"
[[ $(cat "$INPUT/UPFILE_VERSION") == "$BASE_VERSION" ]]
BASE_SIZE=$(stat -c %s "$INPUT/rk-unpacked/rootfs.img")
(cd "$INPUT" && find . -maxdepth 1 -type f ! -name rk-rom.img ! -name update.img ! -name UPFILE_VERSION -print0 | sort -z | xargs -0 -r sha256sum) > "$WORK/base-outer.sha256"
ROOT="$WORK/rootfs"
unsquashfs -d "$ROOT" "$INPUT/rk-unpacked/rootfs.img"
[[ $(stat -c '%u:%g' "$ROOT/etc/passwd") == 0:0 ]]
[[ $(stat -c '%u:%g' "$ROOT/home/lava/bin/hwver.sh") == 1000:1000 ]]
COMMIT=$(git -C "$REPO" rev-parse HEAD)
compose_args=("$ROOT" "$BASE/composition.json" "$WORK/composition.json" "$COMMIT")
if (( PROFILE >= 1918 && PROFILE != 1947 )); then
    SCREEN_ARCHIVE=$(realpath "${4:?screen archive required}")
    SCREEN_PROVENANCE=$(realpath "${5:?screen provenance required}")
    compose_args+=("$SCREEN_ARCHIVE" "$SCREEN_PROVENANCE")
    if (( PROFILE == 1918 || PROFILE == 1919 || PROFILE >= 1924 )); then
        compose_args+=(--profile "$PROFILE")
    fi
    cp "$SCREEN_PROVENANCE" "$BASE/screen-provenance.json"
fi
python3 "$COMPOSE" "${compose_args[@]}"
if (( PROFILE == 1947 )); then
    python3 "$HERE/test_config_1947.py" "$ROOT"
fi
sh -n "$ROOT/etc/init.d/S58u1-device-service"
bash -n "$ROOT/usr/local/bin/extended-pkg"
mksquashfs "$ROOT" "$WORK/rootfs-new.img" -comp zstd -noappend -processors 2
python3 "$HERE/rootfs_capacity.py" "$WORK/base-unpack.log" "$BASE_SIZE" "$WORK/rootfs-new.img"
mv "$WORK/rootfs-new.img" "$INPUT/rk-unpacked/rootfs.img"
printf '%s\n' "$VERSION" > "$INPUT/UPFILE_VERSION"
"$REPO/scripts/helpers/pack_firmware.sh" "$INPUT" "$WORK/$FILE"
READBACK="$WORK/readback"
"$REPO/scripts/helpers/unpack_firmware.sh" "$WORK/$FILE" "$READBACK" | tee "$WORK/readback.log"
[[ $(cat "$READBACK/UPFILE_VERSION") == "$VERSION" ]]
diff -r "$INPUT/rk-unpacked" "$READBACK/rk-unpacked"
(cd "$READBACK" && sha256sum -c "$WORK/base-outer.sha256")
IMAGE="$READBACK/rk-unpacked/rootfs.img"
python3 "$HERE/rootfs_capacity.py" "$WORK/base-unpack.log" "$BASE_SIZE" "$IMAGE" --readback-log "$WORK/readback.log" --report "$WORK/rootfs-capacity.json"
# Verify all runtime files and both retained archives in the final packed image.
python3 - "$WORK/composition.json" > "$WORK/rootfs.sha256" <<'PY'
import json, sys
with open(sys.argv[1]) as source:
    report = json.load(source)
files = dict(report["runtime_file_sha256"])
for key in ("screen", "provider"):
    files[report[key + "_archive"]] = report[key + "_sha256"]
for path, digest in sorted(files.items()):
    print(digest, path)
PY
while read -r expected file; do
    actual=$(unsquashfs -cat "$IMAGE" "$file" | sha256sum | cut -d' ' -f1)
    [[ "$actual" == "$expected" ]] || { echo "readback mismatch: $file" >&2; exit 1; }
done < "$WORK/rootfs.sha256"
mkdir -p "$OUT"
cp "$WORK/composition.json" "$WORK/rootfs-capacity.json" "$BASE/screen-provenance.json" "$OUT/"
mv "$WORK/$FILE" "$OUT/$FILE"
printf '%s\n' "$COMMIT" > "$OUT/SOURCE_COMMIT.txt"
(cd "$OUT" && sha256sum "$FILE" composition.json rootfs-capacity.json screen-provenance.json SOURCE_COMMIT.txt > SHA256SUMS.txt)
