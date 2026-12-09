"""Patch the verified 1902.46 rootfs without rebuilding unrelated components."""
import argparse
import json
from pathlib import Path
import tarfile
import tempfile

from compose import replace_once
from compose_1916 import repin, require, sha

BASE = "2.1.2-233-1902.46"
BASE_PROVIDER = "1.94-233.20261208-paxx.46"
VERSION = "2.1.2-233-1902.47"
PROVIDER = "1.94-233.20261209-paxx.47"
COMMON = "usr/local/share/multiace/common.sh"
ROUTE = "etc/hooks/klipper.d/10-multiace.sh"
WEB = "etc/init.d/S98multiace-web"
LAVA = "etc/init.d/S48setup-lava-env"
SETUP = "usr/local/lib/u1-device-service/first_boot_setup.py"


def preserve_printer_data(text):
    text = replace_once(text, "\t\ttouch /oem/.printer_data\n", "")
    return replace_once(
        text,
        "cp -rfH /home/lava/origin_printer_data/* /oem/printer_data/",
        "cp -rnH /home/lava/origin_printer_data/* /oem/printer_data/ || return 1\n"
        "\t\ttouch /oem/.printer_data",
    )


def migrate_common(text):
    text = replace_once(
        text, 'MULTIACE_CONFIG_FILE="$MULTIACE_EXTENDED_DIR/ace.cfg"',
        'MULTIACE_LEGACY_CONFIG_FILE="$MULTIACE_EXTENDED_DIR/ace.cfg"\n'
        'MULTIACE_CONFIG_FILE="$MULTIACE_EXTENDED_DIR/233-multiace/ace.cfg"',
    )
    text = replace_once(text, 'multiace_seed_config() {', '''multiace_link_points_to() {
    [ -L "$MULTIACE_CONFIG_LINK" ] || return 1
    [ "$(readlink "$MULTIACE_CONFIG_LINK")" = "$1" ] && return 0
    link_target="$(readlink -f "$MULTIACE_CONFIG_LINK")" || return 1
    config_target="$(readlink -f "$1")" || return 1
    [ "$link_target" = "$config_target" ]
}

multiace_remove_config_link() {
    if multiace_link_points_to "$MULTIACE_CONFIG_FILE" ||
       multiace_link_points_to "$MULTIACE_LEGACY_CONFIG_FILE"; then
        rm -f "$MULTIACE_CONFIG_LINK"
    fi
}

multiace_seed_config() {''')
    text = replace_once(text, '''        cp "$MULTIACE_APP_ROOT/config/extended/ace.cfg" \\
            "$MULTIACE_CONFIG_FILE" || return 1
        config_seeded=1
''', '''        source_cfg="$MULTIACE_APP_ROOT/config/extended/ace.cfg"
        if [ -f "$MULTIACE_LEGACY_CONFIG_FILE" ] &&
           { multiace_link_points_to "$MULTIACE_LEGACY_CONFIG_FILE" ||
             [ -f "$MULTIACE_MANAGED_MARKER" ]; }; then
            source_cfg="$MULTIACE_LEGACY_CONFIG_FILE"
        else
            config_seeded=1
        fi
        pending_cfg="$(mktemp "$MULTIACE_CONFIG_FILE.seed.XXXXXX")" || return 1
        if ! cp -p "$source_cfg" "$pending_cfg" ||
           ! mv -f "$pending_cfg" "$MULTIACE_CONFIG_FILE"; then
            rm -f "$pending_cfg"
            return 1
        fi
''')
    text = replace_once(text, '''    if [ -L "$MULTIACE_CONFIG_LINK" ]; then
        if [ "$(readlink "$MULTIACE_CONFIG_LINK")" != "$MULTIACE_CONFIG_FILE" ]; then
            echo "multiACE config-link conflict: $MULTIACE_CONFIG_LINK points elsewhere" >&2
            return 1
        fi
    else
        ln -s "$MULTIACE_CONFIG_FILE" "$MULTIACE_CONFIG_LINK"
    fi''', '''    if multiace_link_points_to "$MULTIACE_LEGACY_CONFIG_FILE"; then
        ln -sfn "$MULTIACE_CONFIG_FILE" "$MULTIACE_CONFIG_LINK" || return 1
    elif [ -L "$MULTIACE_CONFIG_LINK" ]; then
        if ! multiace_link_points_to "$MULTIACE_CONFIG_FILE"; then
            echo "multiACE config-link conflict: $MULTIACE_CONFIG_LINK points elsewhere" >&2
            return 1
        fi
    else
        ln -s "$MULTIACE_CONFIG_FILE" "$MULTIACE_CONFIG_LINK" || return 1
    fi''')
    # Settings writers replace ace.cfg atomically as lava.
    text = replace_once(text, '    chown -h lava:lava "$MULTIACE_CONFIG_LINK"',
                        '    chown lava:lava "$(dirname "$MULTIACE_CONFIG_FILE")" || return 1\n'
                        '    chown -h lava:lava "$MULTIACE_CONFIG_LINK"')
    before, end = text.split("\nmultiace_activate() {", 1)
    require(end.count('rm -f "$MULTIACE_CONFIG_LINK"') == 3, "unexpected MultiACE link cleanup")
    return before + "\nmultiace_activate() {" + end.replace(
        'rm -f "$MULTIACE_CONFIG_LINK"', 'multiace_remove_config_link')


def patch_engine(text):
    return replace_once(text, "'ace_cfg': os.path.join(extended_dir, 'ace.cfg'),",
                        "'ace_cfg': os.path.join(extended_dir, '233-multiace', 'ace.cfg'),")


def patch_tipform(text):
    start = text.index("    def _default_cfg_path(self):")
    end = text.index("    @staticmethod", start)
    return text[:start] + """    def _default_cfg_path(self):
        ace = self.printer.lookup_object('ace', None)
        if ace is not None:
            return ace.ACE_CFG_PATH
        return '/home/lava/printer_data/config/extended/233-multiace/ace.cfg'

""" + text[end:]


def patch_route(text):
    return replace_once(text, '''                if [ -L "$MULTIACE_CONFIG_LINK" ] &&
                   [ "$(readlink "$MULTIACE_CONFIG_LINK")" = "$MULTIACE_CONFIG_FILE" ]; then
                    rm -f "$MULTIACE_CONFIG_LINK"
                fi''', '                multiace_remove_config_link')


def compose(root, previous, output, commit):
    report = json.loads(previous.read_text())
    require(report["firmware_version"] == BASE and report["provider"] == BASE_PROVIDER
            and (root / "etc/FULLVERSION").read_text().strip() == BASE,
            "expected the verified 1902.46 image")
    for path, digest in report["runtime_file_sha256"].items():
        require(sha(root / path) == digest, "base runtime mismatch: " + path)
    for key in ("screen", "provider"):
        require(sha(root / report[key + "_archive"]) == report[key + "_sha256"],
                "base archive mismatch: " + key)

    patches = {
        COMMON: migrate_common,
        ROUTE: patch_route,
        WEB: lambda text: replace_once(text,
            "        MULTIACE_CONFIG_DIR='$MULTIACE_CONFIG_DIR' " + "\\\n",
            "        MULTIACE_CONFIG_DIR='$MULTIACE_CONFIG_DIR' " + "\\\n"
            "        MULTIACE_CFG_PATH='$MULTIACE_CONFIG_FILE' " + "\\\n"),
        LAVA: preserve_printer_data,
        SETUP: lambda text: replace_once(text, 'return self.extended_dir / "ace.cfg"',
                                        'return self.extended_dir / "233-multiace" / "ace.cfg"'),
    }
    for path, patch in patches.items():
        dest = root / path
        changed = patch(dest.read_text())
        if path.endswith(".py"):
            compile(changed, path, "exec")
        dest.write_text(changed)

    old = root / report["provider_archive"]
    new = old.with_name(f"multiace-managed-{PROVIDER}.tar.gz")
    with tempfile.TemporaryDirectory(prefix="1947-provider-") as temp:
        with tarfile.open(old, "r:gz") as archive:
            archive.extractall(temp, filter="data")
        provider = Path(temp) / f"multiace-{BASE_PROVIDER}"
        require((provider / "VERSION").read_text().strip() == BASE_PROVIDER, "unexpected provider")
        # The verified archive digest above pins all base contents.
        for path, patch in (("klipper/extras/ace.py", patch_engine),
                            ("klipper/extras/ace_tipform.py", patch_tipform)):
            dest = provider / path
            source = patch(dest.read_text())
            compile(source, path, "exec")
            dest.write_text(source)
            report["route_file_sha256"][path] = sha(dest)
        (provider / "VERSION").write_text(PROVIDER + "\n")
        with tarfile.open(new, "w:gz", compresslevel=6) as archive:
            archive.add(provider, arcname=f"multiace-{PROVIDER}")
    new_path = str(new.relative_to(root))
    new_sha = sha(new)
    repin(root, "multiace", BASE_PROVIDER, PROVIDER, report["provider_archive"],
          new_path, report["provider_sha256"], new_sha)
    old.unlink()
    (root / "etc/FULLVERSION").write_text(VERSION + "\n")
    changed = set(patches) | {"etc/FULLVERSION", "usr/local/share/extended-pkg/multiace"}
    report["runtime_files"] = sorted(set(report["runtime_files"]) | changed)
    report["runtime_file_sha256"].update({path: sha(root / path) for path in changed})
    report.update(
        base_firmware_version=BASE, firmware_version=VERSION, integration_commit=commit,
        provider=PROVIDER, provider_archive=new_path, provider_sha256=new_sha,
        engine_sha256=report["route_file_sha256"]["klipper/extras/ace.py"],
        scope="Preserve U1 printer data and Wi-Fi; isolate MultiACE settings.",
        hardware_verified=False,
    )
    output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "previous", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("commit")
    compose(**vars(parser.parse_args()))
