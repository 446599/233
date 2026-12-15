set -eu
cd /build
T=$1
mkdir -p "$T"/{oem/printer_data/config/persistent,userdata/233-apps/multiace,tmp,run,dev,proc,self}
touch "$T"/dev/null "$T"/proc/mounts
cp -a ext/home/lava/origin_printer_data/config/. "$T"/oem/printer_data/config/
mkdir -p "$T"/oem/printer_data/config/extended
touch "$T"/oem/printer_data/config/extended/old "$T"/oem/printer_data/config/persistent/keep
chroot "$T" /bin/bash -ec '
export PATH=/usr/local/bin:/usr/bin:/bin:/sbin:/usr/sbin
test ! -e /etc/init.d/S46u1-220-migrate
test -f /oem/printer_data/config/extended/old
test -f /oem/printer_data/config/persistent/keep
cmp /oem/printer_data/config/printer.cfg /home/lava/origin_printer_data/config/printer.cfg
/etc/init.d/S49extended-config start
/etc/init.d/S56u1-233-hub start
hub=/oem/printer_data/config/233-ui/hub.json
cmp "$hub" /usr/local/share/233/hub.json
echo "{}" > "$hub"
/etc/init.d/S56u1-233-hub start
test "$(cat "$hub")" = "{}"
cp /usr/local/share/233/hub.json "$hub"
test -f /oem/printer_data/config/extended/old
echo HUB_SEED_AND_RETAIN_OK
/etc/init.d/S57u1-native-ui start
extended-pkg multiace upgrade
extended-pkg multiace check
extended-pkg helixscreen check
xml=/oem/apps/helixscreen/latest/ui_xml/advanced_panel.xml
grep -q "row_stepper_resonance_cal" "$xml"
! grep -q "printer_has_stepper_resonance_cal" "$xml" || exit 1
. /usr/local/share/multiace/common.sh
multiace_enabled
multiace_seed_config
test -f "$MULTIACE_CONFIG_LINK"
test -d "$MULTIACE_CONFIG_DIR/persistent"
test -d "$MULTIACE_CONFIG_DIR/extended/multiace"
sha256sum /oem/apps/helixscreen/latest/bin/helix-screen /userdata/233-apps/multiace/latest/klipper/extras/ace.py
/usr/bin/python3 -B /usr/local/lib/u1-device-service/slot_config.py
test "$(sha256sum /oem/apps/helixscreen/latest/bin/helix-screen |cut -c1-64)" = 2940012561ac2388d580d0323e116e95c00e66b3b701de5c51baff92e59036a4
cd /home/lava/klipper/klippy
while read src dst;do cp "$MULTIACE_APP_ROOT/klipper/$src" "$dst";done <<EOF
$(multiace_module_map)
EOF
cp /usr/local/share/233/extruder_220.py kinematics/extruder.py
python3 -B -c "from kinematics import extruder;from extras import ace,phase_stepping,filament_feed,filament_detect;print(extruder.PrinterExtruder.__mro__)"
cd /usr/local/share/233-ui-plugin;python3 -B -c "import service"
cd "$MULTIACE_APP_ROOT/web/backend"; multiace_export_environment
PYTHONPATH="$MULTIACE_WEB_VENDOR_DIR" python3 -B -c "import fastapi, uvicorn, httpx, pydantic, websockets, multipart, serial, main; print(main.app)"
echo ARM64_PASS
'
