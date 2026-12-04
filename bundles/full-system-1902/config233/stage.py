"""Wire packaged firmware services to the 233 settings and install the boot migration."""
from pathlib import Path
import shutil

SOURCE = Path(__file__).resolve().parent
BOOT = 'etc/init.d/S49extended-config'
TEMPLATE = 'usr/local/share/233/233.ini'
INIT = 'usr/local/share/233/init_233_config.py'


def stage(root):
    files = []
    for src, rel in [('233.ini', TEMPLATE), ('init_233_config.py', INIT)]:
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SOURCE / src, dest)
        files.append(rel)

    boot = root / BOOT
    source = boot.read_text()
    seed = '    mkdir -p "$EXTENDED_DIR"'
    if source.count(seed) != 1:
        raise ValueError('Unrecognized persistent settings initialization')
    boot.write_text(source.replace(seed, seed + '\n    /usr/bin/python3 /' + INIT + ' || exit 1'))
    files.append(BOOT)

    # These packaged text consumers include the web settings actions, init
    # scripts and service hooks. Never rewrite files in persistent printer_data.
    patterns = ('etc/init.d/S*', 'etc/hooks/*/*.sh', 'usr/local/share/firmware-config/functions/*.yaml',
                'usr/local/share/multiace/common.sh', 'usr/local/bin/u1-native-ui-setup.py',
                'usr/local/lib/u1-device-service/device_service.py', 'usr/local/share/spoollink/klipper.cfg')
    for pattern in patterns:
        for path in root.glob(pattern):
            if not path.is_file() or path.is_symlink():
                continue
            data = path.read_bytes()
            if b'extended2.cfg' not in data:
                continue
            if b'\0' in data:
                raise ValueError(f'Unexpected binary settings consumer: {path}')
            source = data.decode().replace('extended2.cfg', '233.ini')
            if path.name == 'u1-native-ui-setup.py':
                choice = 'if initialized and selected != "helixscreen":'
                if source.count(choice) != 1:
                    raise ValueError('Unrecognized screen selection logic')
                source = source.replace(choice, 'if selected != "helixscreen":')
            if path.name == '27_settings_multiace.yaml':
                source = source.replace('default: none', 'default: multiace')
            if path.name == '17_settings_firmware_upgrade.yaml':
                source = source.replace('label: Firmware Upgrade', 'label: PAXX Firmware Upgrade')
            if path.name == '18_firmware_upgrade.yaml':
                source = source.replace('label: Check for Firmware Upgrade', 'label: Check for PAXX Firmware Upgrade')
            path.write_text(source)
            files.append(str(path.relative_to(root)))
    required = {'etc/init.d/S58u1-device-service', 'usr/local/bin/u1-native-ui-setup.py',
                'usr/local/lib/u1-device-service/device_service.py', 'usr/local/share/multiace/common.sh',
                'usr/local/share/firmware-config/functions/27_settings_multiace.yaml'}
    if not required.issubset(files):
        raise ValueError(f'Missing settings consumer(s): {sorted(required.difference(files))}')
    return files
