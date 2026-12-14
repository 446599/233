set -euo pipefail
cd /build
OUT=/w/assets/U1_233_2.2.0-233-221.1_upgrade.bin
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
old='2.2.0-233-209.1'
new='2.2.0-233-221.1'
for p in [P('new/UPFILE_VERSION'),P('port/etc/FULLVERSION')]:change(p,old,new)
meta=store/'native-ui.json'
o=json.loads(meta.read_text());assert o['firmware_version']==old
o['firmware_version']=new
r=o['runtime']
archive=store/r['archive']
assert digest(archive)==r['sha256']
archive.unlink()
dst=store/'screen-221.tar.gz'
shutil.copyfile('/sc/screen-221.tar.gz',dst)
assert digest(dst)=='4dc47f0dcc2cc2dab63d2efd35a1c2f1ffb44748934417b8db6b93672bb85ff0'
n=dict(package_version='1.2.0-233.20261214.221',archive=dst.name,sha256=digest(dst),binary_sha256='095bf44c5b7948a5e9a3b0b8bcf9dcb46983ede09ef57757197aaad1f07bc832',bytes=dst.stat().st_size)
for k in ['package_version','archive','sha256']:change(share/'extended-pkg/helixscreen',r[k],n[k])
o['runtime']=n
meta.write_text(json.dumps(o,indent=2))
service=share/'233-ui-plugin/service.py'
assert digest(service)=='3fe40d9a371da441b19063a23404a7c871ba0cb8d61d662634e946b6fa916ba5'
assert digest(store/'multiace-managed-2.00.tar.gz')=='7e1ca6ee30b4128ecd7cdef4456de89cb303ccdf73992af931b7efd06d12698f'
change(P('port/etc/BUILD_VERSION'),'2.2.0.262-233-207.1','2.2.0.262-233-221.1')
P('port/etc/init.d/S46u1-220-migrate').unlink()
hub=P('port/etc/init.d/S56u1-233-hub')
shutil.copyfile('/w/src/S56u1-233-hub',hub)
hub.chmod(0o755)
PY
diff -qr --no-dereference original port >/w/changes.log || test $? = 1
cat /w/changes.log
test "$(wc -l </w/changes.log)" = 8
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
echo VERIFIED
sha256sum "$OUT"
mkdir -p ext/home/lava/origin_printer_data
cp -a original/home/lava/origin_printer_data/config ext/home/lava/origin_printer_data/
bash /w/src/test.sh validate
