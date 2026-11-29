"""Assemble the current ACE parking, 233 touchscreen and U1 web updates."""
import argparse
import json
from pathlib import Path
import shutil

from compose_1915 import INSTALL_DIR, WEB, asset_files
from compose_1916 import repin, require, sha
from compose_1917 import compose as compose_park, patch_provider
from package_screen_1913 import verify_screen

VERSION = '2.1.2-233-1902.22'
PROVIDER = '1.90.2-233.20261126-paxx.22'
SCREEN_VERSION = '1.2.0-233.20261129.1922'


def compose(root, previous, output, commit, screen_archive, screen_provenance, *,
            version=VERSION, provider_version=PROVIDER, stage_provider=patch_provider,
            screen_commit=None, screen_version=SCREEN_VERSION):
    screen = json.loads(screen_provenance.read_text())
    expected_screen_commit = screen_commit or commit
    require(screen['integration_commit'] == expected_screen_commit, 'screen integration commit mismatch')
    verify_screen(screen_archive, screen, screen_version)
    compose_park(root, previous, output, commit, version=version,
                 provider_version=provider_version, stage_provider=stage_provider)
    report = json.loads(output.read_text())

    old = root / report['screen_archive']
    new = old.with_name(f'helixscreen-233-{screen_version}.tar.gz')
    require(not new.exists(), 'screen output already exists')
    shutil.copyfile(screen_archive, new)
    new_archive = str(new.relative_to(root))
    repin(root, 'helixscreen', report['screen_package_version'], screen_version,
          report['screen_archive'], new_archive, report['screen_sha256'], screen['sha256'])
    old.unlink()

    web_paths = []
    for name, source in sorted(asset_files(WEB).items()):
        path = f'{INSTALL_DIR}/{name}'
        shutil.copyfile(source, root / path)
        (root / path).chmod(0o644)
        web_paths.append(path)
    changed = ['usr/local/share/extended-pkg/helixscreen', *web_paths]
    report['runtime_files'] = sorted(set(report['runtime_files']).union(changed))
    report['runtime_file_sha256'].update({path: sha(root / path) for path in changed})
    report['unified_web_files'] = sorted(set(report['unified_web_files']).union(web_paths))
    report.update(screen_archive=new_archive, screen_sha256=screen['sha256'],
                  screen_binary_sha256=screen['binary_sha256'],
                  screen_build_package_version=screen_version, screen_package_version=screen_version,
                  screen_integration_commit=expected_screen_commit,
                  scope='ACE hot flow and tip-form parking compensation, native end-of-motion '
                        'verification, touchscreen material tasks, and live print console.')
    output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('root', 'previous', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('commit')
    for name in ('screen_archive', 'screen_provenance'):
        parser.add_argument(name, type=Path)
    compose(**vars(parser.parse_args()))
