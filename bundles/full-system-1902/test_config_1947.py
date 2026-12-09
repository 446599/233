"""Exercise packaged boot migration against disposable printer data."""
from pathlib import Path
import subprocess
import sys
import tempfile

from compose_1947 import COMMON, LAVA, ROUTE, WEB

root = Path(sys.argv[1])
for path in (COMMON, LAVA, ROUTE, WEB):
    subprocess.run(["sh", "-n", root / path], check=True)

with tempfile.TemporaryDirectory() as scratch:
    work = Path(scratch)
    data = work / "data"
    template = work / "origin"
    for path in (data, template):
        (path / "config").mkdir(parents=True)
    (data / "config/printer.cfg").write_text("calibrated\n")
    (template / "config/printer.cfg").write_text("factory\n")
    (template / "config/new.cfg").write_text("new\n")
    script = (root / LAVA).read_text().split('\ncase "$1" in')[0]
    script = script.replace("/oem/printer_data", str(data))
    script = script.replace("/oem/.printer_data", str(work / "initialized"))
    script = script.replace("/home/lava/origin_printer_data", str(template))
    subprocess.run(["sh", "-ec", script + "\nchown() { :; }\nprepare_printer_data"], check=True)
    assert (data / "config/printer.cfg").read_text() == "calibrated\n"
    assert (data / "config/new.cfg").read_text() == "new\n"
    assert (work / "initialized").is_file()

    app = work / "app"
    (app / "config/extended/multiace").mkdir(parents=True)
    (app / "tools").mkdir()
    (app / "VERSION").write_text("1.94-233.test\n")
    (app / "config/extended/ace.cfg").write_text("[ace]\nretract_length: 1000\n")
    (app / "config/extended/multiace/ace_vars.cfg").touch()
    (app / "tools/set_managed_web.py").touch()
    for scenario in ("legacy", "clean", "unrelated"):
        config = work / scenario
        extended = config / "extended"
        (extended / "klipper").mkdir(parents=True)
        legacy = extended / "ace.cfg"
        original = "[ace]\nretract_length: 1300\n"
        legacy.write_text(original)
        target = extended / "233-multiace/ace.cfg"
        link = extended / "klipper/multiace.cfg"
        if scenario == "legacy":
            link.symlink_to("../ace.cfg")
        elif scenario == "unrelated":
            link.write_text("# user file\n")
        setup = '''
            MULTIACE_CONFIG_DIR="$1"
            MULTIACE_APP_DIR="$2"
            . "$3"
            chown() { :; }
            multiace_unmount_modules() { :; }
            multiace_merge_config() { :; }
        '''
        run = ["sh", "-ec", setup + (
            "\n! multiace_activate" if scenario == "unrelated" else "\nmultiace_seed_config"
        ), "test", config, app, root / COMMON]
        subprocess.run(run, check=True)
        assert legacy.read_text() == original
        if scenario == "unrelated":
            assert link.read_text() == "# user file\n"
            continue
        assert link.resolve() == target
        assert ("retract_length: 1300" if scenario == "legacy" else
                "retract_length: 1000") in target.read_text()
        target.write_text(target.read_text().replace("retract_length:", "load_length:"))
        expected = target.read_bytes()
        subprocess.run(run, check=True)
        assert target.read_bytes() == expected
        assert legacy.read_text() == original

print("1902.47 boot tests passed")
