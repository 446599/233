set -euo pipefail
cd /build
OUT=/w/assets/U1_233_2.2.0-233-223.1_upgrade.bin
cp -a prev new
cp -a port original
python3 - <<'PY'
from pathlib import Path as P
import json,hashlib,shutil
share=P('port/usr/local/share')
store=share/'233-firmware'
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def change(p,a,b):
 s=p.read_text()
 assert s.count(a)==1,(p,a)
 p.write_text(s.replace(a,b))
old='2.2.0-233-222.1'
new='2.2.0-233-223.1'
for p in [P('new/UPFILE_VERSION'),P('port/etc/FULLVERSION')]:change(p,old,new)
meta=store/'native-ui.json'
o=json.loads(meta.read_text());assert o['firmware_version']==old
o['firmware_version']=new
r=o['runtime']
archive=store/r['archive']
assert digest(archive)==r['sha256']=='2a142d5d28a07952659ffd2aea4bcfd23c4af9c5ee278a300a45303687d7ade3'
archive.unlink()
dst=store/'screen-223.tar.gz'
shutil.copyfile('/sc/screen-223.tar.gz',dst)
assert digest(dst)=='47e7316e3ab4a18f9c452d1a01ee8582407a271c0ca50df448d966a3a940a32d'
n=dict(package_version='1.2.0-233.20261215.223',archive=dst.name,sha256=digest(dst),binary_sha256='2940012561ac2388d580d0323e116e95c00e66b3b701de5c51baff92e59036a4',bytes=dst.stat().st_size)
for k in ['package_version','archive','sha256']:change(share/'extended-pkg/helixscreen',r[k],n[k])
o['runtime']=n
meta.write_text(json.dumps(o,indent=2))
service=share/'233-ui-plugin/service.py'
assert digest(service)=='3fe40d9a371da441b19063a23404a7c871ba0cb8d61d662634e946b6fa916ba5'
assert digest(store/'multiace-managed-2.00.tar.gz')=='7e1ca6ee30b4128ecd7cdef4456de89cb303ccdf73992af931b7efd06d12698f'
change(P('port/etc/BUILD_VERSION'),'2.2.0.262-233-222.1','2.2.0.262-233-223.1')
assert P('port/etc/init.d/S56u1-233-hub').is_file()
PY
diff -qr --no-dereference original port >/w/changes.log || test $? = 1
cat /w/changes.log
test "$(wc -l </w/changes.log)" = 6
mksquashfs port new/fs -no-progress -noappend -comp zstd -Xcompression-level 15 -processors 6
test "$(stat -c%s new/fs)" -lt $((300*1024*1024))
mv new/fs new/rk-unpacked/rootfs.img
scripts/helpers/pack_firmware.sh new "$OUT"
scripts/helpers/unpack_firmware.sh "$OUT" check
for n in MCU_DESC at32f403a.bin at32f415.bin gd32h757.bin rk-loader.img UPFILE_MAGIC_VER UPFILE_EXT UPFILE_BUILD_DATE rk-unpacked/{boot.img,MiniLoaderAll.bin,misc.img,oem.img,userdata.img,uboot.img,parameter.txt,package-file}; do cmp "prev/$n" "check/$n";cmp "stock/$n" "check/$n";done
cmp new/UPFILE_VERSION check/UPFILE_VERSION
cmp new/rk-unpacked/rootfs.img check/rk-unpacked/rootfs.img
unsquashfs -no-progress -d validate check/rk-unpacked/rootfs.img
diff -qr --no-dereference port validate
cmp validate/usr/local/share/233-firmware/screen-223.tar.gz /sc/screen-223.tar.gz
stat -c%s check/rk-unpacked/rootfs.img >/w/rootsize
sha256sum check/rk-unpacked/rootfs.img >/w/rootsha
echo VERIFIED
sha256sum "$OUT"
mkdir -p ext/home/lava/origin_printer_data
cp -a original/home/lava/origin_printer_data/config ext/home/lava/origin_printer_data/
bash /w/src/test.sh validate
