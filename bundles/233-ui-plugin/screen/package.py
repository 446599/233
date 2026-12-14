"""Package only the plugin screen profile, with its own endpoint checks."""
import argparse
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tarfile

from stage import RELATIVE, VIEWS

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / 'scripts/native-ui'))
sys.path.insert(0, str(REPO / 'bundles/full-system-1902'))
from package_runtime import collect
from package_screen_1913 import BINARIES, NEEDED, SCREEN_PIN, arm64, normalize, sha
from prepare_screen_1913 import COMPACT_FILES


def verify_gui(data):
    for token in ('print_tune_compact_panel', 'http://127.0.0.1:7138/v1/material',
                  'http://127.0.0.1:7138/v1/calibration/action', 'verify_saved',
                  '长度测量', 'Path length', 'on_route_length_clicked', 'u1_filament_multi', 'calibration_valid',
                  'u1_home_fan_caption', 'u1_controls_fan_text', 'u1_controls_fan_caption',
                  'PHASE_STEPPING_AUTO_ENABLE ENABLE=1', 'PHASE_STEPPING_AUTO_ENABLE ENABLE=0',
                  'STEPPER_RESONANCE_FACTORY_CALIBRATE'):
        if token.encode() not in data:
            raise ValueError('missing compiled screen feature: ' + token)


def package(source, ca, output):
    bins = source / 'build/snapmaker-u1/bin'
    for command in ([sys.executable, 'scripts/check_patch_markers.py'],
                    ['bash', 'scripts/check_cjk_font_staleness.sh'],
                    [sys.executable, 'scripts/check_cjk_font_coverage.py']):
        subprocess.run(command, cwd=source, check=True)
    files = collect(source, bins, ca, REPO / 'bundles/native-ui/licenses')
    missing = set(NEEDED) - files.keys()
    if missing or b'BEGIN CERTIFICATE' not in ca.read_bytes():
        raise ValueError(f'check CA bundle and missing runtime inputs: {missing}')
    fonts = [k for k in files if k.startswith('assets/fonts/cjk/') and k.endswith('.bin')]
    if len(fonts) != 35:
        raise ValueError('expected 35 runtime CJK fonts')
    if (bins / 'helix-screen').stat().st_mtime_ns < max(
            (source / path).stat().st_mtime_ns for path in (RELATIVE, *VIEWS) if path.endswith('.cpp')):
        raise ValueError('screen predates the staged plugin')
    hashes = {name: sha(files[name]) for name in BINARIES}
    for name in BINARIES:
        data = files[name].read_bytes()
        if not arm64(data) or int.from_bytes(data[16:18], 'little') not in (2, 3):
            raise ValueError('expected an AArch64 executable: ' + name)
    verify_gui(files['bin/helix-screen'].read_bytes())
    with output.open('wb') as f, gzip.GzipFile(filename='', fileobj=f, mode='wb', mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode='w', dereference=True) as archive:
            for name, path in sorted(files.items()):
                archive.add(path, arcname='helixscreen/' + name, recursive=False, filter=normalize)
    with tarfile.open(output, 'r:gz') as archive:
        for name in (*NEEDED, *fonts):
            item = archive.getmember('helixscreen/' + name)
            if not item.isfile() or (name in BINARIES and not item.mode & 0o111):
                raise ValueError('bad runtime member: ' + name)
            if archive.extractfile(item).read() != files[name].read_bytes():
                raise ValueError('archive content mismatch: ' + name)
    report = dict(profile='233-screen-only', source_pin=SCREEN_PIN, sha256=sha(output),
                  binaries=hashes, bytes=output.stat().st_size, cjk_faces=len(fonts),
                  source_files={k: sha(source / k) for k in (RELATIVE, *VIEWS, "include/u1_phase_status.h",
                                                             "include/u1_fan_readout.h", *COMPACT_FILES)},
                  hardware_verified=False)
    output.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n')
    print('Verified', output, report['sha256'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('source', 'ca', 'output'):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    package(args.source, args.ca, args.output)
