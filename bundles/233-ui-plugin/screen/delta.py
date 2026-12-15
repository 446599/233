#!/usr/bin/env python3
"""Generate a reviewable screen-only delta, never an installer or an OTA."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile
import xml.etree.ElementTree as ET


GUI = 'helixscreen/bin/helix-screen'
ALLOWED = {GUI, 'helixscreen/ui_xml/material_workspace.xml', 'helixscreen/ui_xml/components/tune_pa_row.xml',
           'helixscreen/ui_xml/components/u1_controls_overview.xml',
           'helixscreen/ui_xml/fan_control_overlay.xml', 'helixscreen/ui_xml/settings_language_time_overlay.xml',
           'helixscreen/ui_xml/print_tune_panel.xml',
           'helixscreen/ui_xml/components/u1_home_overview.xml', 'helixscreen/ui_xml/u1_factory_calibration.xml', 'helixscreen/ui_xml/advanced_panel.xml',
           'helixscreen/ui_xml/calibration_pid_panel.xml',
           'helixscreen/ui_xml/settings_panel.xml', 'helixscreen/ui_xml/settings_help_overlay.xml'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inventory(path):
    digests, keep = {}, {}
    with tarfile.open(path, 'r:gz') as archive:
        for item in archive:
            if item.isdir():
                continue
            if not item.isfile() or item.name in digests:
                raise ValueError('unexpected or duplicate file: ' + item.name)
            data = archive.extractfile(item).read()
            digests[item.name] = (sha(data), item.mode)
            if item.name in ALLOWED:
                keep[item.name] = data
    return digests, keep


def build(baseline, candidate, output):
    if output.exists() or output.with_suffix('.json').exists():
        raise FileExistsError('use a new delta output path')
    old, _ = inventory(baseline)
    new, content = inventory(candidate)
    changed = {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
    if not changed or not changed <= ALLOWED or old.keys() != new.keys():
        raise ValueError('unexpected screen delta: ' + str(sorted(changed)))
    if GUI not in new or not (new[GUI][1] & 0o111):
        raise ValueError('expected an executable screen')
    # The same checks apply to layout-only and combined GUI + layout updates.
    for name in changed - {GUI}:
        if not name.endswith('.xml') or old[name][1] != new[name][1] or new[name][1] & 0o111:
            raise ValueError('unexpected layout entry: ' + name)
        try:
            component = ET.fromstring(content[name])
        except ET.ParseError as exc:
            raise ValueError('malformed layout: ' + name) from exc
        if component.tag != 'component' or component.find('view') is None:
            raise ValueError('missing component view: ' + name)
    with output.open('xb') as stream, gzip.GzipFile(filename='', fileobj=stream, mode='wb', mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode='w') as archive:
            for name in sorted(changed):
                item = tarfile.TarInfo(name)
                item.mode = new[name][1]
                item.size = len(content[name])
                archive.addfile(item, io.BytesIO(content[name]))
    packed, _ = inventory(output)
    if {**old, **packed} != new or set(packed) != changed:
        raise ValueError('delta failed archive reconstruction check')
    report = dict(profile='screen-only-delta', hardware_verified=False,
                  baseline_sha256=sha(baseline.read_bytes()), candidate_sha256=sha(candidate.read_bytes()),
                  delta_sha256=sha(output.read_bytes()), unchanged=len(new)-len(changed),
                  files={name: dict(before=old[name][0], after=new[name][0], mode=oct(new[name][1]))
                         for name in sorted(changed)})
    output.with_suffix('.json').write_text(json.dumps(report, indent=2)+'\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('baseline', 'candidate', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.baseline, args.candidate, args.output), indent=2))
