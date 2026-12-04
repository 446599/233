"""Package the merged MultiACE 1.94 provider with its profile's verified screen."""
import argparse
import json
from pathlib import Path
import shutil

from config233.stage import stage as stage_233_config
from compose_1916 import require, sha
from compose_1922 import SCREEN_VERSION, compose as compose_system

VERSION = '2.1.2-233-1902.23'
PROVIDER = '1.94-233.20261129-paxx.23'
SOURCE = Path(__file__).resolve().parents[2] / 'providers/multiACE-1.94'
UPSTREAM_COMMIT = 'a23fa7d8ce1277b9d69ebb572dcb8061f692c8f2'
SCREEN_COMMIT = '94b4de857f8650773a043b44d05b7eb4a0116bb1'
RELEASE_SCREEN_COMMIT = '9c4800ae4351dc1e70450bbdba182f3ce85a44b2'
RELEASE_SCREEN_VERSION = '1.2.0-233.20261202.1937'
ACE2K_STANDARD_IMAGE = 'ace2k-0.17.0-r2.bin'
ACE2K_STANDARD_SHA256 = 'f1dcb846639a6fb6352ee9ee99760757fea4bf189b144bbaa21c2ca95796f230'
SCREEN_SHA256 = 'ef8c40720dcfb8a1e3de38b782c7b6632c9878f864a1e8b7242aca32b7aa0019'
ACTIVATION_HOOK = 'usr/local/share/multiace/common.sh'
PROFILES = {
    '1923': (VERSION, PROVIDER,
             'MultiACE 1.94 merged with the 233 ACE2K motion, parking and Hub adaptations.'),
    '1924': ('2.1.2-233-1902.24', '1.94-233.20261129-paxx.24',
             'Overlap nozzle preheating with verified ACE2K load and unload preparation.'),
    '1925': ('2.1.2-233-1902.25', '1.94-233.20261129-paxx.25',
             'Continue tip forming on a verified ACE2K terminal and shorten long park retracts.'),
    '1926': ('2.1.2-233-1902.26', '1.94-233.20261130-paxx.26',
             'Scope material recovery to the physical route and refresh unknown UI task status.'),
    '1927': ('2.1.2-233-1902.27', '1.94-233.20261130-paxx.27',
             'Support explicit native ejection from a verified loaded head without a park reference.'),
    '1928': ('2.1.2-233-1902.28', '1.94-233.20261201-paxx.28',
             'Package the verified 1902.25 live screen and current MultiACE field updates.'),
    '1929': ('2.1.2-233-1902.29', '1.94-233.20261201-paxx.28',
             'Rebuild the 233 touchscreen with Chinese and English display support.'),
    '1930': ('2.1.2-233-1902.30', '1.94-233.20261201-paxx.28',
             'Fix loaded head colors, top cover controls, and multilingual screen text.'),
    '1931': ('2.1.2-233-1902.31', '1.94-233.20261201-paxx.28',
             'Support legacy MultiACE head color evidence with top cover and multilingual fixes.'),
    '1932': ('2.1.2-233-1902.32', '1.94-233.20261201-paxx.32',
             'Dryer 65 C boundary and confirmed head filament swap; empty-slot rotation pending.'),
    '1933': ('2.1.2-233-1902.33', '1.94-233.20261202-paxx.33',
             'Add empty-inlet dryer rotation, 65 C maximum and confirmed head filament swap.'),
    '1934': ('2.1.2-233-1902.34', '1.94-233.20261202-paxx.33',
             'Restore the dryer page after keypad use and include Chinese rotation labels.'),
    '1935': ('2.1.2-233-1902.35', '1.94-233.20261202-paxx.35',
             'Display actual dryer state and support continuous empty-inlet rotation.'),
    '1936': ('2.1.2-233-1902.36', '1.94-233.20261202-paxx.35',
             'Show the actual dryer cooling state on the screen.'),
    '1937': ('2.1.2-233-1902.37', '1.94-233.20261202-paxx.37',
             'Fix reboot loaded filament state, /material/progress companion routes, dryer 65 C UI, and unified full web settings with ACE2K -r2 catalog.'),
    '1938': ('2.1.2-233-1902.38', '1.94-233.20261202-paxx.38',
             'Public release of the 1902.37 features with the standard ACE2K rotation image.'),
    '1939': ('2.1.2-233-1902.39', '1.94-233.20261203-paxx.39',
             'Clear recoverable MultiACE holds and discard old task errors at restart.'),
    '1940': ('2.1.2-233-1902.40', '1.94-233.20261203-paxx.40',
             'Keep interrupted filament routes, recover stopped exits and shorten background changes.'),
    '1941': ('2.1.2-233-1902.41', '1.94-233.20261203-paxx.41',
             'Drain queued tool motion at pickup, preserve pending routes and avoid repeated priming and wipes.'),
    '1942': ('2.1.2-233-1902.42', '1.94-233.20261203-paxx.42',
             'Use the configured return length for a confirmed nozzle unload when automatic measurement is off.'),
    '1943': ('2.1.2-233-1902.43', '1.94-233.20261204-paxx.43',
             'Use live motion for local update checks, enable advanced mode on install and offer the factory screen.'),
    '1944': ('2.1.2-233-1902.44', '1.94-233.20261204-paxx.44',
             'Migrate to 233 settings, enable MultiACE and tube measurement on clean installs, and report slot label write failures.'),
}

REPO = Path(__file__).resolve().parents[2]
DEVICE_SERVICE_REL = 'usr/local/lib/u1-device-service/device_service.py'
NGINX_WEB_REL = 'etc/nginx/fluidd.d/u1-web.conf'
PAXX_STATUS_YAML_REL = 'usr/local/share/firmware-config/functions/01_status_system.yaml'


def enable_advanced_at_install(script):
    # The factory upgrader clears /oem/.printer_data before activating the new slot.
    # S48 runs this copy once per install, before starting the settings/web services.
    initialize = "\t\tcp -rfH /home/lava/origin_printer_data/* /oem/printer_data/\n\t\tsync"
    require(script.count(initialize) == 1, 'factory printer-data initialization changed')
    return script.replace(initialize, initialize.replace('\t\tsync', '\t\ttouch /oem/printer_data/.fluidd\n\t\tsync'))


def allow_section_spacing(script):
    # PAXX reads INI sections with ConfigParser. Its line-preserving writer must
    # find the same section boundary when an existing user config has blank lines.
    boundary = '        elif section_found and line.strip() == "":\n            break\n'
    require(script.count(boundary) == 1, 'unexpected PAXX INI writer')
    return script.replace(boundary, '')


def support_provider_194(hook):
    previous = '        1.90.2|1.90.2-*)'
    require(hook.count(previous) == 3, 'unexpected MultiACE activation version checks')
    return hook.replace(previous, '        1.90.2|1.90.2-*|1.94|1.94-*)')


def stage_provider(provider):
    # The pinned base contains the target ARM64 runtime dependencies and
    # existing MCU binaries. The source tree supplies the application files.
    require((SOURCE / 'VERSION').read_text().strip() == PROVIDER, 'wrong managed provider version')
    require((provider / 'web/backend/requirements.txt').read_bytes() ==
            (SOURCE / 'web/backend/requirements.txt').read_bytes(),
            'provider dependency changes need a target runtime rebuild')
    shutil.copytree(SOURCE, provider, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo', '.DS_Store'))


def stage_public_provider(provider):
    stage_provider(provider)
    firmware_root = provider / 'web/backend'
    standard = firmware_root / 'custom_fw' / ACE2K_STANDARD_IMAGE
    require(standard.is_file() and sha(standard) == ACE2K_STANDARD_SHA256,
            'standard ACE2K image is missing or its digest differs')
    require(set((firmware_root / 'custom_fw').glob('*.bin')) == {standard},
            'public ACE2K catalog must contain only the standard image')
    legacy_firmware = firmware_root / 'firmware'
    legacy_firmware.mkdir(exist_ok=True)
    shutil.copyfile(standard, legacy_firmware / standard.name)
    for name in ('ace2k-0.17.0-jr2.bin', 'ace2k-0.17.0-j3e2.bin'):
        require(not list(firmware_root.rglob(name)), 'private ACE2K image in public package: ' + name)


def compose(root, previous, output, commit, screen_archive, screen_provenance, profile='1923'):
    version, provider, scope = PROFILES[profile]
    rebuild_screen = profile in ('1926', '1927', '1929', '1930', '1931', '1932', '1933', '1934', '1935', '1936', '1937')
    screen_commit = commit if rebuild_screen else SCREEN_COMMIT
    screen_version = ('1.2.0-233.20261202.1937' if profile == '1937' else
                      '1.2.0-233.20261202.1936' if profile == '1936' else
                      '1.2.0-233.20261202.1935' if profile == '1935' else
                      '1.2.0-233.20261202.1934' if profile == '1934' else
                      '1.2.0-233.20261202.1933' if profile == '1933' else
                      '1.2.0-233.20261201.1932' if profile == '1932' else
                      '1.2.0-233.20261201.1931' if profile == '1931' else
                      '1.2.0-233.20261201.1930' if profile == '1930' else
                      '1.2.0-233.20261201.1929' if profile == '1929' else
                      f'1.2.0-233.20261130.{profile}' if rebuild_screen else SCREEN_VERSION)
    provider_stager = stage_provider
    if profile in ('1938', '1939'):
        screen_commit = RELEASE_SCREEN_COMMIT
        screen_version = RELEASE_SCREEN_VERSION
        provider_stager = stage_public_provider
    elif profile in ('1940', '1941', '1942'):
        screen_commit = '9dedf1b01a9d6fcc434b753b4c89b0d7e8e42ade'
        screen_version = '1.2.0-233.20261203.1940'
        provider_stager = stage_public_provider
    elif profile in ('1943', '1944'):
        screen_commit = 'ec8825f07190d728611b7537a5aad8cd6373d5bc'
        screen_version = '1.2.0-233.20261204.1943'
        provider_stager = stage_public_provider
    elif not rebuild_screen:
        require(sha(screen_archive) == SCREEN_SHA256, 'expected the deployed 1902.22 screen archive')
    compose_system(root, previous, output, commit, screen_archive, screen_provenance,
                   version=version, provider_version=provider, stage_provider=provider_stager,
                   screen_commit=screen_commit, screen_version=screen_version)
    report = json.loads(output.read_text())
    hook = root / ACTIVATION_HOOK
    hook.write_text(support_provider_194(hook.read_text()))
    report['runtime_file_sha256'][ACTIVATION_HOOK] = sha(hook)
    if profile in ('1937', '1938', '1939', '1940', '1941', '1942', '1943', '1944'):
        extra_runtime = []
        ds_src = REPO / 'overlays/233-native-ui/root' / DEVICE_SERVICE_REL
        ds_dst = root / DEVICE_SERVICE_REL
        ds_text = ds_src.read_text()
        require('route.startswith("/material/batch/")' in ds_text, 'device_service missing /material/batch/ handler')
        compile(ds_text, DEVICE_SERVICE_REL, 'exec')
        shutil.copyfile(ds_src, ds_dst)
        ds_dst.chmod(0o644)
        extra_runtime.append(DEVICE_SERVICE_REL)

        nginx_src = REPO / 'bundles/unified-web/install/unified-web.conf'
        nginx_dst = root / NGINX_WEB_REL
        shutil.copyfile(nginx_src, nginx_dst)
        nginx_dst.chmod(0o644)
        extra_runtime.append(NGINX_WEB_REL)

        status_yaml = root / PAXX_STATUS_YAML_REL
        if status_yaml.is_file():
            yaml_text = status_yaml.read_text()
            old_cmd = 'cmd: cat /etc/BUILD_VERSION'
            new_cmd = 'cmd: "[ -s /etc/FULLVERSION ] && cat /etc/FULLVERSION || cat /etc/BUILD_VERSION"'
            if old_cmd in yaml_text:
                status_yaml.write_text(yaml_text.replace(old_cmd, new_cmd, 1))
                extra_runtime.append(PAXX_STATUS_YAML_REL)

        if profile in ('1943', '1944'):
            for path in ('usr/local/lib/u1-device-service/idle_checks.py',
                         'home/lava/klipper/klippy/extras/u1_native_upgrade.py'):
                destination = root / path
                require(destination.is_file(), 'missing installed upgrade component: ' + path)
                shutil.copyfile(REPO / 'overlays/233-native-ui/root' / path, destination)
                extra_runtime.append(path)
            init = 'etc/init.d/S48setup-lava-env'
            (root / init).write_text(enable_advanced_at_install((root / init).read_text()))
            extra_runtime.append(init)
            writer = 'usr/local/bin/extended-config.py'
            (root / writer).write_text(allow_section_spacing((root / writer).read_text()))
            extra_runtime.append(writer)

        if profile == '1944':
            extra_runtime.extend(stage_233_config(root))
            report['route_file_sha256']['config/extended/ace.cfg'] = sha(SOURCE / 'config/extended/ace.cfg')

        report['runtime_files'] = sorted(set(report['runtime_files']).union(extra_runtime))
        report['runtime_file_sha256'].update({p: sha(root / p) for p in extra_runtime})
    for path in ('klipper/extras/ace_protocol_ace2k.py', 'klipper/extras/ace_protocol_cfs.py',
                 'klipper/extras/ace_settings.py',
                 'web/backend/ace2k_flasher.py', 'web/backend/settings_catalog.py',
                 'web/backend/preflight_core.py', 'web/backend/orca_plugin/multiace_orca.py'):
        report['route_file_sha256'][path] = sha(SOURCE / path)
    if profile in ('1940', '1941', '1942', '1943', '1944'):
        for path in ('klipper/extras/ace_bg_swap.py', 'klipper/extras/ace_swap.py',
                     'tools/post_process_virtual_toolheads.py'):
            report['route_file_sha256'][path] = sha(SOURCE / path)
    report.update(upstream_commit=UPSTREAM_COMMIT,
                  web_sha256=report['route_file_sha256']['web/backend/main.py'],
                  scope=scope)
    output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('root', 'previous', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('commit')
    for name in ('screen_archive', 'screen_provenance'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--profile', choices=PROFILES, default='1923')
    compose(**vars(parser.parse_args()))
