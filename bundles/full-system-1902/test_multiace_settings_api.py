"""Offline unit & HTTP tests for MultiACE unified settings & custom ACE2K firmware APIs."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "providers" / "multiACE-1.94" / "web" / "backend"
SHIPPED_ACE_CFG = REPO_ROOT / "providers" / "multiACE-1.94" / "config" / "extended" / "ace.cfg"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import ace2k_flasher
import settings_catalog
HTTPException = settings_catalog.HTTPException

try:
    from fastapi.testclient import TestClient
    import main as web_main
    _HAS_FASTAPI = True
except ImportError:
    TestClient = None
    web_main = None
    _HAS_FASTAPI = False


def _sample_raw_status() -> dict:
    return {
        "ace": {
            "mode": "head",
            "active_device": 0,
            "device_count": 2,
            "pickup_cleaning": False,
            "confirm_commands": False,
            "airprint_detection": True,
            "quad_replenish": False,
            "quad_first": True,
            "purge_matrix": True,
            "purge_scale": 100,
            "purge_floor": 0,
            "purge_cap": 0,
            "preflight_max_copies": 2,
            "preflight_copies_strict": False,
            "pa_sync": True,
            "remember_filament": False,
            "spoolman_url": "http://127.0.0.1:7912",
            "spoolman_auto": True,
            "spool_mode": "spoolman",
            "tag_write_format": "openspool",
            "tag_write_uid_sku": True,
            "head_manual": {"0": False, "1": True, "2": False, "3": False},
            "head_feeder": {"0": False, "1": False, "2": True, "3": False},
            "head_ace": {"0": 0, "1": 1, "2": 2, "3": 1},
            "head_source": {"0": {"ace_index": 0, "slot": 2, "type": "PLA"}},
            "aces": [
                {
                    "idx": 0,
                    "unit_key": "uid:8b3b3638-19309180-3438334a",
                    "unit_name": "J2",
                    "model": "ACE 2 Pro",
                    "protocol": "ace2k",
                    "kind": "ace2k",
                    "caps": {
                        "has_dryer": True,
                        "has_humidity": True,
                        "flash_engine": "ace2k",
                        "presence_sensor": True,
                    },
                    "firmware": "0.17.0-r2",
                    "connected": True,
                    "serial_path": "/dev/serial/by-path/usb-ace-0",
                    "fw_hold": False,
                    "humidity": 38,
                    "humidity_source": "device",
                    "humidity_effective": 38,
                    "dryer_max_temp": 65,
                    "dry_rotation_supported": True,
                    "dry_rotation_enabled": True,
                    "auto_dry": {"enabled": True, "rh_start": 45.0, "rh_end": 35.0, "temp": 50, "master": -1, "add_time": 60},
                    "auto_dry_running": False,
                    "slots": [{"index": s, "status": "empty"} for s in range(4)],
                    "gate_status": [0, 0, 0, 0],
                },
                {
                    "idx": 1,
                    "unit_key": "uid:11112222-33334444-55556666",
                    "unit_name": "Hub 2",
                    "model": "ACE 2 Pro",
                    "protocol": "ace2k",
                    "kind": "ace2k",
                    "caps": {
                        "has_dryer": True,
                        "has_humidity": True,
                        "flash_engine": "ace2k",
                        "presence_sensor": True,
                    },
                    "firmware": "0.17.0",
                    "connected": True,
                    "serial_path": "/dev/serial/by-path/usb-ace-1",
                    "fw_hold": False,
                    "humidity": 41,
                    "humidity_source": "device",
                    "humidity_effective": 41,
                    "dryer_max_temp": 60,
                    "dry_rotation_supported": False,
                    "dry_rotation_enabled": False,
                    "auto_dry": {"enabled": False, "rh_start": 45.0, "rh_end": 35.0, "temp": 50, "master": -1, "add_time": 60},
                    "auto_dry_running": False,
                    "slots": [{"index": s, "status": "empty"} for s in range(4)],
                    "gate_status": [0, 0, 0, 0],
                },
            ],
        },
        "ace_bg_swap": {
            "version": "1.94",
            "enabled_heads": [0, 3],
            "busy": [],
            "load_mode": "transport",
        },
        "ace_tipform": {"mode": "custom", "tables": ["pla", "petg"]},
        "save_variables": {"variables": {"ace__mode": "head", "ace__language": "zh"}},
        "filament_feed left": {},
        "filament_feed right": {},
        "print_task_config": {},
        "print_stats": {"state": "standby"},
        "idle_timeout": {"state": "Idle"},
    }


class CustomAce2kFirmwareTests(unittest.TestCase):
    def test_custom_binaries_exist_and_match_known_ace2k(self):
        expected = {
            "0.17.0-r2": (
                "ace2k-0.17.0-r2.bin",
                "f1dcb846639a6fb6352ee9ee99760757fea4bf189b144bbaa21c2ca95796f230",
                "dddf604387e0c3b1eb82f7c10b1d60e8",
                "2026-12-02",
            ),
        }
        self.assertEqual({p.name for p in (BACKEND_DIR / "custom_fw").glob("*.bin")},
                         {row[0] for row in expected.values()})
        self.assertEqual(set(settings_catalog.CUSTOM_FW_SPECS), set(expected))
        for ver, (filename, sha256, md5, tested) in expected.items():
            entry = ace2k_flasher.KNOWN_ACE2K.get(ver)
            self.assertIsNotNone(entry, f"missing {ver} in KNOWN_ACE2K")
            self.assertTrue(entry.get("custom"))
            self.assertEqual(entry.get("sha256"), sha256)
            self.assertEqual(entry.get("md5"), md5)
            self.assertEqual(entry.get("tested"), tested)
            self.assertFalse(ace2k_flasher.downloadable(ver))
            with self.assertRaises(ace2k_flasher.FlasherError):
                ace2k_flasher.check_download(ver, b"dummy")

            bin_path = BACKEND_DIR / "custom_fw" / filename
            self.assertTrue(bin_path.is_file(), f"missing {bin_path}")
            data = bin_path.read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), sha256)
            self.assertEqual(hashlib.md5(data).hexdigest(), md5)

            info = ace2k_flasher.classify_image(str(bin_path))
            self.assertEqual(info.get("kind"), "ace2k")
            self.assertEqual(info.get("version"), ver)
            self.assertEqual(info.get("md5"), md5)
            self.assertEqual(info.get("sha256"), sha256)
            ace2k_flasher.check_known(info)

        # Upstream releases remain downloadable
        self.assertTrue(ace2k_flasher.downloadable("0.17.0"))
        self.assertTrue((BACKEND_DIR / "custom_fw" / "SHA256SUMS.txt").is_file())

    def test_byte_pinned_local_upload_is_not_a_public_option(self):
        version = "0.17.0-local"
        digest = next(iter(ace2k_flasher._LOCAL_UPLOAD_ONLY_SHA256))
        image = {"kind": "ace2k", "version": version, "sha256": digest}
        ace2k_flasher.check_known(image)
        self.assertNotIn(version, ace2k_flasher.KNOWN_ACE2K)
        self.assertFalse(ace2k_flasher.downloadable(version))
        with self.assertRaises(ace2k_flasher.FlasherError):
            ace2k_flasher.check_known({**image, "sha256": "0" * 64})


class CfgPatchAndValidationTests(unittest.TestCase):
    def test_patch_cfg_preserves_comments_sections_and_crlf(self):
        sample = (
            "[ace]\r\n"
            "# comment stays\r\n"
            "max_dryer_temperature: 65\r\n"
            "#lean_flush: false\r\n"
            "\r\n"
            "[ace_tipform]\r\n"
            "mode: custom\r\n"
            "\r\n"
            "[ace_bg_swap]\r\n"
            "#pick_gate: True\r\n"
            "#debug: False\r\n"
        )
        patched = settings_catalog.patch_cfg_text(
            sample,
            {
                "ace": {"max_dryer_temperature": "60", "lean_flush": "true", "fa_debug": "true"},
                "ace_bg_swap": {"pick_gate": "false", "debug": "true"},
            },
        )
        self.assertIn("\r\n", patched)
        self.assertNotIn("\n\n", patched.replace("\r\n", ""))
        self.assertIn("# comment stays\r\n", patched)
        self.assertIn("max_dryer_temperature: 60\r\n", patched)
        self.assertIn("lean_flush: true\r\n", patched)
        self.assertIn("fa_debug: true\r\n", patched)
        self.assertIn("[ace_tipform]\r\nmode: custom\r\n", patched)
        self.assertIn("pick_gate: false\r\n", patched)
        self.assertIn("debug: true\r\n", patched)

    def test_range_and_cross_field_validation(self):
        with self.assertRaises(HTTPException):
            settings_catalog.validate_setting_value("max_dryer_temperature", 66)
        with self.assertRaises(HTTPException):
            settings_catalog.validate_setting_value("max_dryer_temperature", 34)
        with self.assertRaises(HTTPException):
            settings_catalog.validate_setting_value("preflight_max_copies", 0)
        with self.assertRaises(HTTPException):
            settings_catalog.validate_setting_value("preflight_max_copies", 5)
        with self.assertRaises(HTTPException):
            settings_catalog.validate_setting_value("swap_purge_scale", 20)
        with self.assertRaises(HTTPException):
            settings_catalog.validate_setting_value("wiggle_scheme", "EAX")
        with self.assertRaises(HTTPException):
            settings_catalog.plan_settings_apply(
                [
                    {"key": "v2_feed_check_check_length", "value": 100},
                    {"key": "v2_feed_check_error_length", "value": 120},
                ],
                cfg_text="[ace]\n",
            )
        with self.assertRaises(HTTPException):
            settings_catalog.plan_settings_apply(
                [
                    {"key": "max_dryer_temperature", "value": 50},
                    {"key": "dryer_temp", "value": 55},
                ],
                cfg_text="[ace]\n",
            )

    def test_live_gcode_generation_matches_klipper_commands(self):
        plan = settings_catalog.plan_settings_apply(
            [
                {"key": "mode", "value": "head"},
                {"key": "language", "value": "zh"},
                {"key": "confirm_commands", "value": True},
                {"key": "resistance_pause", "value": True},
                {"key": "quad_replenish", "value": True},
                {"key": "quad_first", "value": False},
                {"key": "pickup_cleaning", "value": True},
                {"key": "stock_pull_table", "value": False},
                {"key": "swap_purge_scale", "value": 85},
                {"key": "swap_purge_floor", "value": 15},
                {"key": "swap_purge_cap", "value": 120},
                {"key": "purge_matrix", "value": False},
                {"key": "bg_mode", "value": "transport"},
                {"key": "remember_filament", "value": True},
                {"key": "pa_sync", "value": False},
                {"key": "spoolman_url", "value": "http://10.0.0.5:7912"},
                {"key": "spool_mode", "value": "spoolman"},
                {"key": "spoolman_auto_sync", "value": True},
                {"key": "tag_write_format", "value": "anycubic"},
                {"key": "tag_write_uid_sku", "value": False},
                {"key": "preflight_max_copies", "value": 3},
                {"key": "preflight_copies_strict", "value": True},
                {"key": "state_debug", "value": True},
                {"key": "usb_debug", "value": False},
            ],
            current_state={"quad_replenish": False},
            raw_status=_sample_raw_status(),
            auto_dry={"ace": 0, "enabled": True, "rh_start": 50, "rh_end": 35, "temp": 55},
            dry_rotation={"ace": 0, "enabled": True},
            head_wiring={"head": 1, "kind": "ace", "ace": 2},
            bg_head={"head": 2, "enabled": True},
        )
        gcodes = plan["gcodes"]
        self.assertIn("SET_ACE_MODE MODE=head", gcodes)
        self.assertIn("MULTIACE_SET_LANGUAGE LANG=zh", gcodes)
        self.assertIn("ACE_SET_CONFIRM_COMMANDS ENABLE=1", gcodes)
        self.assertIn("ACE_SET_AIRPRINT_DETECTION ENABLE=1", gcodes)
        self.assertIn("ACE_SET_QUAD_REPLENISH ENABLE=1 FIRST=0", gcodes)
        self.assertIn("ACE_SET_PICKUP_CLEANING ENABLE=1", gcodes)
        self.assertIn("ACE_SET_STOCK_PULL TABLE=0", gcodes)
        self.assertIn("ACE_SET_PURGE SCALE=85 FLOOR=15 CAP=120 MATRIX=0", gcodes)
        self.assertIn("ACE_BG_SET_MODE MODE=transport", gcodes)
        self.assertIn("ACE_SET_REMEMBER_FILAMENT ENABLE=1", gcodes)
        self.assertIn("ACE_SET_PA_SYNC ENABLE=0", gcodes)
        self.assertIn("ACE_SET_SPOOLMAN URL=http://10.0.0.5:7912 MODE=spoolman AUTO=1", gcodes)
        self.assertIn("ACE_SET_TAG_WRITE FORMAT=anycubic UID_SKU=0", gcodes)
        self.assertIn("ACE_SET_PREFLIGHT_COPIES MAX=3 STRICT=1", gcodes)
        self.assertIn("ACE_DEBUG ENABLE=1", gcodes)
        self.assertIn("ACE_USB_DEBUG ENABLE=0", gcodes)
        self.assertIn("ACE_SET_AUTO_DRY ACE=0 ENABLE=1 RH_START=50 RH_END=35 TEMP=55", gcodes)
        self.assertIn("ACE_SET_DRY_ROTATION ACE=0 ENABLE=1", gcodes)
        self.assertIn("ACE_SET_HEAD_MANUAL HEAD=1 ENABLE=0", gcodes)
        self.assertIn("ACE_SET_HEAD_FEEDER HEAD=1 ENABLE=0", gcodes)
        self.assertIn("ACE_SET_HEAD_ACE HEAD=1 ACE=2", gcodes)
        self.assertIn("ACE_BG_SET_HEAD HEAD=2 ENABLE=1", gcodes)

        # Updating only quad_first preserves current quad_replenish state
        only_first = settings_catalog.build_live_gcode_commands(
            [("quad_first", False)], current_state={"quad_replenish": False}
        )
        self.assertEqual(only_first, ["ACE_SET_QUAD_REPLENISH ENABLE=0 FIRST=0"])


@unittest.skipUnless(_HAS_FASTAPI, "fastapi/httpx not installed in stdlib-only runner")
class SettingsAndFirmwareHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cfg_path = self.root / "ace.cfg"
        shutil.copyfile(SHIPPED_ACE_CFG, self.cfg_path)
        self.data_dir = self.root / "multiace-data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.acefw_dir = self.root / "acefw-stage"
        self.acefw_state = {
            "state": "idle", "pct": None, "msg": "", "ace": None,
            "result": None, "error": "", "file": "", "size": 0, "calibration": "",
        }
        self.raw_status = _sample_raw_status()
        self.sent_scripts: list[str] = []

        async def fake_mr_post(path: str, body: dict | None = None, timeout: float = 30.0):
            if path == "/printer/gcode/script":
                self.sent_scripts.append((body or {}).get("script", ""))
            return {"result": "ok"}

        self.patches = [
            patch.object(web_main, "_resolve_cfg_path", lambda: str(self.cfg_path)),
            patch.object(web_main, "MULTIACE_DATA_DIR", str(self.data_dir)),
            patch.object(web_main, "_ACEFW_DIR", self.acefw_dir),
            patch.object(web_main, "_acefw", self.acefw_state),
            patch.object(web_main, "SNAPSHOT_DIR", str(self.root / "snaps")),
            patch.object(web_main, "_DEBUG_FLAG_PATH", self.root / ".debug"),
            patch.object(web_main, "_query_state_gated", AsyncMock(return_value=self.raw_status)),
            patch.object(web_main, "_mr_post", AsyncMock(side_effect=fake_mr_post)),
            patch.object(web_main, "_mr_get", AsyncMock(return_value={"result": {"status": {}}})),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(web_main.app)

    def test_unconfirmed_source_is_not_shown_as_a_loaded_route(self):
        source = self.raw_status["ace"]["head_source"]["0"]
        for pending in (True, False):
            source["load_pending"] = pending
            state = self.client.get("/api/state").json()
            head = state["toolheads"][0]
            self.assertEqual((head["ace"], head["slot"]), (0, 2))
            self.assertEqual(head["load_pending"], pending)
            self.assertEqual(head["head_source_known"], not pending)
            self.assertEqual(any(w["toolhead"] == 0 for w in state["wiring"]), not pending)

    def test_slicer_receives_packaged_postprocessor_after_upgrade(self):
        tools = self.root / "config" / "tools"
        tools.mkdir(parents=True)
        name = "post_process_virtual_toolheads.py"
        (tools / name).write_text("# leftover copy from an older install")
        expected = (BACKEND_DIR.parents[1] / "tools" / name).read_text()
        with patch.object(web_main, "_CFG_DIR", str(tools.parent)), patch.dict(
                os.environ, {"MULTIACE_POST_PROCESS_SCRIPT": ""}):
            response = self.client.get("/api/preflight/pysrc")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["postprocess"], expected)

    def test_acefw_catalog_download_and_stage_custom(self):
        r = self.client.get("/api/acefw/catalog")
        self.assertEqual(r.status_code, 200)
        cat = r.json()
        self.assertEqual(len(cat["units"]), 2)
        self.assertEqual(cat["units"][0]["label"], "ACE 1")
        self.assertTrue(cat["units"][0]["dry_rotation_supported"])
        self.assertTrue(cat["units"][0]["dry_rotation_enabled"])
        self.assertEqual(cat["units"][1]["firmware"], "0.17.0")

        custom_vers = {b["version"]: b for b in cat["custom_builds"]}
        self.assertEqual(set(custom_vers.keys()), {"0.17.0-r2"})
        self.assertTrue(custom_vers["0.17.0-r2"]["available_locally"])
        self.assertEqual(custom_vers["0.17.0-r2"]["tested"], "2026-12-02")
        self.assertEqual({v["version"] for v in cat["version_comparison"]},
                         {"0.17.0", "0.17.0-r2"})

        dl = self.client.get("/api/acefw/custom/ace2k-0.17.0-r2.bin")
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(
            hashlib.sha256(dl.content).hexdigest(),
            "f1dcb846639a6fb6352ee9ee99760757fea4bf189b144bbaa21c2ca95796f230",
        )
        self.assertEqual(self.client.get("/api/acefw/custom/unknown.bin").status_code, 404)
        self.assertEqual(self.client.post("/api/acefw/stage_custom",
                                         json={"version": "0.17.0-local"}).status_code, 400)

        st = self.client.post("/api/acefw/stage_custom", json={"version": "0.17.0-r2"})
        self.assertEqual(st.status_code, 200)
        body = st.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["version"], "0.17.0-r2")
        self.assertEqual(body["ace2k_image"]["version"], "0.17.0-r2")
        self.assertTrue(body["ace2k_image"]["known"])
        self.assertTrue((self.acefw_dir / "upload.bin").is_file())

    def test_uploaded_standard_image_stays_eligible(self):
        path = BACKEND_DIR / "custom_fw" / "ace2k-0.17.0-r2.bin"
        data = path.read_bytes()
        response = self.client.post("/api/acefw/upload", files={"file": (path.name, data)})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ace2k_image"]["known"])
        self.assertEqual(response.json()["upload_id"], hashlib.sha256(data).hexdigest())

    def test_settings_catalog_and_apply_conflict_and_success(self):
        r = self.client.get("/api/settings/catalog")
        self.assertEqual(r.status_code, 200)
        cat = r.json()
        self.assertEqual(cat["mode"], "head")
        self.assertEqual(cat["language"], "zh")
        self.assertEqual(len(cat["heads"]), 4)
        self.assertEqual(len(cat["aces"]), 2)
        group_ids = [g["id"] for g in cat["groups"]]
        self.assertEqual(
            group_ids,
            ["mode_wiring", "feed_safety", "purge_swap", "bg_swap", "dryer", "spools_rfid", "diagnostics"],
        )
        for key in ("tipform", "notify", "spoolman", "orca", "preflight", "debug_mode", "snapshots"):
            self.assertIn(key, cat)

        # Missing base_sha1 for ace.cfg item -> 400
        bad = self.client.post(
            "/api/settings/apply",
            json={"updates": [{"key": "max_dryer_temperature", "value": 60}]},
        )
        self.assertEqual(bad.status_code, 400)

        # Stale base_sha1 -> 409
        stale = self.client.post(
            "/api/settings/apply",
            json={
                "updates": [{"key": "max_dryer_temperature", "value": 60}],
                "base_sha1": "0" * 40,
            },
        )
        self.assertEqual(stale.status_code, 409)

        # Live + cfg apply with current sha1
        res = self.client.post(
            "/api/settings/apply",
            json={
                "updates": [
                    {"key": "max_dryer_temperature", "value": 60},
                    {"key": "pick_gate", "value": False},
                    {"key": "swap_purge_scale", "value": 90},
                ],
                "dry_rotation": {"ace": 0, "enabled": False},
                "base_sha1": cat["sha1"],
            },
        )
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["needs_restart"])
        self.assertNotEqual(payload["sha1"], cat["sha1"])
        self.assertTrue((self.cfg_path.with_suffix(".cfg.bak")).is_file())
        new_cfg = self.cfg_path.read_text(encoding="utf-8")
        self.assertIn("max_dryer_temperature: 60", new_cfg)
        self.assertIn("pick_gate: false", new_cfg)
        self.assertIn("ACE_SET_PURGE SCALE=90", self.sent_scripts)
        self.assertIn("ACE_SET_DRY_ROTATION ACE=0 ENABLE=0", self.sent_scripts)


if __name__ == "__main__":
    unittest.main()
