"""Offline unit and HTTP route tests for u1-device-service upgrades."""

import http.client
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

SERVICE_DIR = (
    Path(__file__).resolve().parents[2]
    / "overlays/233-native-ui/root/usr/local/lib/u1-device-service"
)
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

spec = importlib.util.spec_from_file_location(
    "u1_device_service_routes_target", SERVICE_DIR / "device_service.py"
)
service = importlib.util.module_from_spec(spec)
spec.loader.exec_module(service)


class FakeBackendHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, payload, content_type="application/json"):
        raw = (
            payload.encode("utf-8")
            if isinstance(payload, str)
            else json.dumps(payload).encode("utf-8")
        )
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.server.requests.append(("GET", self.path, None))
        if self.path == "/firmware-config/api/status":
            if self.server.paxx_status_fail:
                self._send(502, {"error": "down"})
                return
            self._send(200, self.server.paxx_status)
        elif self.path == "/firmware-config/api/actions":
            self._send(200, self.server.paxx_actions)
        elif self.path == "/firmware-config/api/settings":
            self._send(200, self.server.paxx_settings)
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else {}
        self.server.requests.append(("POST", self.path, body))
        if self.path.startswith("/firmware-config/api/action/"):
            action_id = self.path.rsplit("/", 1)[-1]
            if self.server.action_mode == "disconnect":
                self.close_connection = True
                return
            if self.server.action_mode == "error":
                self._send(
                    200,
                    f"=== {action_id} ===\nERROR: boom\n",
                    "text/plain",
                )
                return
            if self.server.action_mode == "unverified":
                self._send(200, f"=== {action_id} ===\nrunning\n", "text/plain")
                return
            self._send(
                200,
                f"=== {action_id} ===\nDone\n\nSUCCESS: Completed successfully (exit code: 0)\n",
                "text/plain",
            )
            return
        self._send(404, {"error": "not found"})


class MaterialRoutesTests(unittest.TestCase):
    def setUp(self):
        service._invalidate_material_progress_cache()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), service.Handler)
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join()

    def _http(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            payload = None if body is None else json.dumps(body)
            hdrs = dict(headers or {})
            if body is not None and "Content-Type" not in hdrs:
                hdrs["Content-Type"] = "application/json"
            conn.request(method, path, body=payload, headers=hdrs)
            resp = conn.getresponse()
            data = json.loads(resp.read().decode("utf-8"))
            return resp.status, data
        finally:
            conn.close()

    def test_material_progress_defaults_when_upstreams_offline(self):
        with (
            patch.object(service, "web", side_effect=OSError("7126 down")),
            patch.object(service, "moonraker_request", side_effect=OSError("7125 down")),
        ):
            code, data = self._http("GET", "/material/progress")
        self.assertEqual(code, 200)
        self.assertIsInstance(data["slot_action"], dict)
        self.assertIsInstance(data["tag_op"], dict)
        self.assertEqual(data["dryers"], [])
        self.assertEqual(data["feeds"], [])
        self.assertEqual(data["paths"], [])
        self.assertFalse(data["unload_all_active"])
        self.assertFalse(data["swap_in_progress"])

    def test_material_progress_synthesizes_dryers_calibration_and_caches(self):
        multiace_state = {
            "unload_all_active": True,
            "swap_in_progress": False,
            "tag_op": {"busy": True, "kind": "read", "seq": 3, "tasks": [{"ace": 1, "slot": 2}]},
            "calibration": {"state": "feeding", "session_id": 7, "message": "送料中"},
            "aces": [
                {
                    "idx": 0,
                    "dryer": {"status": "drying", "state": "heating", "target_temp": 55, "remain_time": 125},
                },
                {
                    "idx": 1,
                    "dryer": {"status": "stop", "state": "idle", "target_temp": 0, "remain_time": 0},
                },
            ],
        }
        with patch.object(service, "web", return_value=multiace_state) as mock_web:
            code1, data1 = self._http("GET", "/material/progress")
            code2, data2 = self._http("GET", "/material/progress")
        self.assertEqual(code1, 200)
        self.assertEqual(code2, 200)
        self.assertEqual(data1, data2)
        self.assertEqual(mock_web.call_count, 1)

        self.assertIsInstance(data1["slot_action"], dict)
        self.assertEqual(len(data1["slot_action"]["epoch"]), 16)
        self.assertTrue(data1["unload_all_active"])
        self.assertEqual(data1["tag_op"]["ace"], 1)
        self.assertEqual(data1["tag_op"]["slot"], 2)
        self.assertEqual(data1["path_calibration"]["task_id"], "cal-7")
        self.assertTrue(data1["path_calibration"]["active"])

        self.assertEqual(len(data1["dryers"]), 1)
        dryer = data1["dryers"][0]
        self.assertEqual(dryer["ace"], 0)
        self.assertEqual(len(dryer["cycle_id"]), 32)
        self.assertEqual(dryer["phase"], "warming")
        self.assertIn("55°C", dryer["message"])
        self.assertIn("3 分钟", dryer["message"])

    def test_material_progress_suppresses_200_access_logs_only(self):
        logs = []

        class RecordingHandler(service.Handler):
            def log_message(self, fmt, *args):
                # Capture calls that would reach BaseHTTPRequestHandler.log_message
                logs.append((fmt, args))

        def fake_super_log(self, fmt, *args):
            logs.append((fmt, args))

        with (
            patch.object(service.BaseHTTPRequestHandler, "log_message", fake_super_log),
            patch.object(service, "web", return_value={"aces": []}),
        ):
            code, _ = self._http("GET", "/material/progress")
            self.assertEqual(code, 200)
            self.assertEqual(logs, [])

            code, _ = self._http("GET", "/firmware/files")
            self.assertEqual(code, 200)
            self.assertEqual(len(logs), 1)

            code, _ = self._http("POST", "/material/stop", {"kind": "unknown"})
            self.assertEqual(code, 400)
            self.assertEqual(len(logs), 2)

    def test_material_stop_dispatch_contracts(self):
        with patch.object(service, "moonraker_gcode", return_value={"result": "ok"}) as gcode:
            code, res = self._http("POST", "/material/stop", {"kind": "dry", "ace": 2})
            self.assertEqual(code, 200)
            self.assertTrue(res["cancelled"])
            gcode.assert_called_once_with("ACE_STOP_DRYING ACE=2")

            gcode.reset_mock()
            code, res = self._http("POST", "/material/stop", {"kind": "unload_all", "seq": 1, "epoch": "a" * 16})
            self.assertEqual(code, 200)
            self.assertTrue(res["cancelled"])
            gcode.assert_called_once_with("ACE_UNLOAD_ALL_CANCEL")

        with patch.object(
            service,
            "web",
            side_effect=[{"calibration_unload": {"active": True}}, {"ok": True}],
        ) as mock_web:
            code, res = self._http("POST", "/material/stop", {"kind": "calibration", "task_id": "cal-1"})
            self.assertEqual(code, 200)
            self.assertTrue(res["cancelled"])
            self.assertEqual(mock_web.call_args_list[1].args[0], "calibration/unload-cancel")

        with patch.object(
            service,
            "web",
            side_effect=[{"state": "feed"}, {"ok": True}],
        ) as mock_web:
            code, res = self._http("POST", "/material/stop", {"kind": "calibration", "task_id": "cal-2"})
            self.assertEqual(code, 200)
            self.assertTrue(res["cancelled"])
            self.assertEqual(mock_web.call_args_list[1].args[0], "calibration/action")
            self.assertEqual(mock_web.call_args_list[1].args[1], {"action": "cancel"})

        with patch.object(service, "web", return_value={"accepted": True}) as mock_web:
            code, res = self._http("POST", "/material/stop", {"kind": "eject", "task_id": "t-9"})
            self.assertEqual(code, 200)
            self.assertTrue(res["cancelled"])
            mock_web.assert_called_once_with("material/batch/stop", {"task": "t-9"}, timeout=5.0)

        code, err = self._http("POST", "/material/stop", {"kind": "dry", "ace": 9})
        self.assertEqual(code, 400)
        self.assertIn("ACE", err["error"])


class SystemOverviewAndActionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend = ThreadingHTTPServer(("127.0.0.1", 0), FakeBackendHandler)
        cls.worker = threading.Thread(target=cls.backend.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.backend.shutdown()
        cls.backend.server_close()
        cls.worker.join()

    def setUp(self):
        self.backend.requests = []
        self.backend.paxx_status_fail = False
        self.backend.action_mode = "success"
        self.backend.paxx_status = {
            "version": {
                "title": "System Information",
                "hidden": False,
                "items": [
                    {"label": "Base", "value": "2.1.2.159"},
                    {"label": "Active Firmware", "value": "B"},
                ],
            },
            "mmc": {
                "title": "eMMC & Performance",
                "hidden": False,
                "items": [{"label": "Uptime", "value": "1d 2h 3m"}],
            },
        }
        self.backend.paxx_actions = {
            "services": {
                "label": "Services",
                "items": [
                    {"id": "restart-klipper", "label": "Restart Klipper", "description": "Restart", "confirm": True, "background": False, "hidden": False},
                    {"id": "restart-moonraker", "label": "Restart Moonraker", "description": "Restart", "confirm": True, "background": False, "hidden": False},
                ],
            },
            "troubleshooting": {
                "label": "Troubleshooting",
                "items": [
                    {"id": "show-status", "label": "Show MCUs Version", "description": "Show", "confirm": False, "background": False, "hidden": False},
                    {"id": "collect-logs", "label": "Collect System Logs", "description": "Logs", "confirm": "Collecting...", "background": False, "download_file": "/userdata/logs.tar.gz", "hidden": False},
                    {"id": "tailscale-status", "label": "Tailscale Status", "description": "TS", "confirm": False, "background": False, "hidden": False},
                ],
            },
            "recovery": {
                "label": "Recovery",
                "items": [
                    {"id": "reset-extended-to-defaults", "label": "Reset", "description": "Reset", "confirm": "Reset?", "background": True, "hidden": False},
                    {"id": "reset-to-backup-firmware", "label": "Reset Backup", "description": "Reset", "confirm": "Reset?", "background": True, "hidden": False},
                    {"id": "switch-to-backup-firmware", "label": "Switch", "description": "Switch", "confirm": "Switch?", "background": True, "hidden": False},
                ],
            },
            "system": {
                "label": "System",
                "items": [
                    {"id": "reboot-system", "label": "Reboot System", "description": "Reboot", "confirm": True, "background": True, "hidden": False},
                ],
            },
        }
        self.backend.paxx_settings = {}
        env = patch.dict(
            os.environ,
            {
                "U1_PAXX_API_URL": f"http://127.0.0.1:{self.backend.server_port}/firmware-config/api",
                "U1_PAXX_API_KEY": "test-key",
            },
        )
        env.start()
        self.addCleanup(env.stop)

    def test_system_overview_translates_and_degrades_gracefully(self):
        with tempfile.TemporaryDirectory() as tmp:
            fullver = Path(tmp) / "FULLVERSION"
            buildver = Path(tmp) / "BUILD_VERSION"
            fullver.write_text("2.1.2-233-1902.35\n")
            buildver.write_text("2.1.2-233-paxx\n")

            orig_read = service._read_text_if_exists

            def fake_read(path, default=""):
                if path == "/etc/FULLVERSION":
                    return fullver.read_text().strip()
                if path == "/etc/BUILD_VERSION":
                    return buildver.read_text().strip()
                return orig_read(path, default)

            with (
                patch.object(service, "_read_text_if_exists", side_effect=fake_read),
                patch.object(service, "status", return_value={"state": "idle"}),
            ):
                data = service.system_overview()
        self.assertTrue(data["available"])
        self.assertEqual(data["current_version"], "2.1.2-233-1902.35")
        self.assertEqual(data["build_version"], "2.1.2-233-paxx")
        self.assertEqual(data["active_slot"], "B")
        self.assertEqual(data["uptime"], "1d 2h 3m")
        self.assertEqual(data["status"]["version"]["title"], "系统信息")
        self.assertEqual(data["status"]["version"]["items"][0]["label"], "基础固件")
        self.assertEqual(data["upgrade_status"], {"state": "idle"})

        self.backend.paxx_status_fail = True
        with patch.object(service, "status", return_value={"state": "idle"}):
            degraded = service.system_overview()
        self.assertFalse(degraded["available"])
        self.assertTrue(degraded["error"])
        self.assertEqual(degraded["status"], {})

    def test_system_actions_metadata_and_execution_guards(self):
        catalog = service.system_actions()
        self.assertTrue(catalog["available"])
        by_id = {item["id"]: item for item in catalog["actions"]}
        expected_known = {
            "restart-klipper": ("重启 Klipper 服务", True, False),
            "restart-moonraker": ("重启 Moonraker 服务", False, False),
            "reboot-system": ("重启打印机系统", True, True),
            "show-status": ("检查 MCU 与系统版本状态", False, False),
            "collect-logs": ("收集系统诊断日志", False, False),
            "tailscale-status": ("查看 Tailscale 连接状态", False, False),
            "reset-extended-to-defaults": ("重置扩展配置为默认值", True, True),
            "reset-to-backup-firmware": ("恢复出厂/备份固件", True, True),
            "switch-to-backup-firmware": ("切换至备用系统启动槽", True, True),
        }
        for action_id, (label, req_idle, danger) in expected_known.items():
            self.assertIn(action_id, by_id)
            self.assertEqual(by_id[action_id]["label"], label)
            self.assertEqual(by_id[action_id]["requires_idle"], req_idle)
            self.assertEqual(by_id[action_id]["danger"], danger)
            self.assertTrue(by_id[action_id]["category_label"])

        # Missing confirm=True is rejected
        with self.assertRaisesRegex(ValueError, "确认"):
            service.run_system_action({"id": "show-status", "confirm": False})

        # Unknown action is rejected
        with self.assertRaisesRegex(ValueError, "不支持"):
            service.run_system_action({"id": "nonexistent", "confirm": True})

        # requires_idle=True blocks when machine is busy
        with patch.object(service, "machine_idle", side_effect=ValueError("打印中")):
            with self.assertRaisesRegex(ValueError, "打印中"):
                service.run_system_action({"id": "restart-klipper", "confirm": True})
            # requires_idle=False succeeds even when machine is busy
            res = service.run_system_action({"id": "show-status", "confirm": True})
            self.assertTrue(res["ok"])
            self.assertEqual(res["state"], "completed")
            self.assertEqual(self.backend.requests[-1][1], "/firmware-config/api/action/show-status")

        # Error stream and disconnect are surfaced cleanly
        self.backend.action_mode = "error"
        res_err = service.run_system_action({"id": "show-status", "confirm": True})
        self.assertFalse(res_err["ok"])
        self.assertEqual(res_err["state"], "failed")

        self.backend.action_mode = "disconnect"
        res_disc = service.run_system_action({"id": "restart-moonraker", "confirm": True})
        self.assertFalse(res_disc["ok"])
        self.assertEqual(res_disc["state"], "unverified")


class RebootAndTranslationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Path(self.tmp.name) / "stage"
        self.usb = Path(self.tmp.name) / "usb"
        self.usb.mkdir()
        self.pkg = self.usb / "U1.bin"
        self.pkg.write_bytes(b"pkg")
        self.prev_state = dict(service.STATE)
        self.prev_prepared = dict(service.PREPARED)
        self.addCleanup(self._restore_state)
        service.STATE.clear()
        service.STATE.update(state="idle", pct=0, msg="请选择本地固件", error="")
        service.PREPARED.clear()

    def _restore_state(self):
        service.STATE.clear()
        service.STATE.update(self.prev_state)
        service.PREPARED.clear()
        service.PREPARED.update(self.prev_prepared)

    def test_stale_prepared_and_error_reset_across_boot_or_empty_prepared(self):
        with (
            patch.object(service, "STORE", self.store),
            patch.object(service, "scan_files", return_value=[{"path": str(self.pkg)}]),
            patch.object(service, "validate_u1", return_value={"size": 3, "version": "2.1.2"}),
            patch.object(service, "boot_id", return_value="boot-1"),
        ):
            service.prepare({"path": str(self.pkg), "target": "u1"})
            self.assertEqual(service.STATE["state"], "prepared")
            self.assertEqual(service.STATE["boot_id"], "boot-1")
            # Same boot + valid PREPARED stays prepared
            self.assertEqual(service.status()["state"], "prepared")

        # Across reboot: resets to idle
        with (
            patch.object(service, "STORE", self.store),
            patch.object(service, "boot_id", return_value="boot-2"),
        ):
            res = service.status()
            self.assertEqual(res["state"], "idle")
            self.assertEqual(res["file"], "")
            self.assertEqual(res["sha256"], "")

        # Same boot but empty PREPARED (e.g., service restarted): resets to idle
        service.STATE.update(state="prepared", boot_id="boot-1", file="U1.bin", sha256="abc", target="u1")
        service.PREPARED.clear()
        with (
            patch.object(service, "STORE", self.store),
            patch.object(service, "boot_id", return_value="boot-1"),
        ):
            self.assertEqual(service.status()["state"], "idle")

        # Stale error across reboot: resets to idle
        service.STATE.update(state="error", error="bad", boot_id="boot-1")
        with (
            patch.object(service, "STORE", self.store),
            patch.object(service, "boot_id", return_value="boot-2"),
        ):
            res = service.status()
            self.assertEqual(res["state"], "idle")
            self.assertEqual(res["error"], "")

    def test_paxx_chinese_translations_complete(self):
        for setting_id in service.PAXX_LABELS:
            with self.subTest(setting_id=setting_id):
                self.assertIn(setting_id, service.PAXX_DESCRIPTIONS)
                self.assertTrue(service.PAXX_DESCRIPTIONS[setting_id].strip())

        required_values = [
            "paxx12", "snapmaker", "helixscreen", "fluidd", "mainsail",
            "octoeverywhere", "tailscale", "popstation_mini", "multiace",
            "1080p30", "1080p25", "720p30", "480p30", "openrfid",
            "auto", "manual", "force_generic", "bypass_thermistor",
            "bypass_mcu", "none", "stock",
        ]
        for val in required_values:
            with self.subTest(option_value=val):
                self.assertIn(val, service.PAXX_OPTION_LABELS)
                # Raw value fallback works when raw_label equals raw_value
                self.assertEqual(
                    service.translate_option_label(val, val),
                    service.PAXX_OPTION_LABELS[val],
                )

        # Confirm translation preserves unknown source text and translates known text
        known = "Changing the firmware upgrade channel requires a reboot. Reboot now?"
        self.assertNotEqual(service.translate_confirm(known), known)
        unknown = "Some brand new PAXX confirmation text?"
        self.assertEqual(service.translate_confirm(unknown), unknown)

    def test_material_batch_routes_forward_and_reject_unknown(self):
        from http.server import ThreadingHTTPServer
        import threading
        from http.client import HTTPConnection

        server = ThreadingHTTPServer(("127.0.0.1", 0), service.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)

        def post_json(path, payload):
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                conn.request("POST", path, body=json.dumps(payload).encode(),
                             headers={"Content-Type": "application/json"})
                resp = conn.getresponse()
                return resp.status, json.loads(resp.read().decode())
            finally:
                conn.close()

        with patch.object(service, "web", return_value={"ticket": "t-1", "slots": []}) as mock_web:
            for op in ("preview", "start", "status", "stop", "parking_preview"):
                code, body = post_json("/material/batch/" + op, {"action": "eject"})
                self.assertEqual(code, 200)
                self.assertEqual(body["ticket"], "t-1")
                mock_web.assert_called_with("material/batch/" + op, {"action": "eject"}, "POST")
            code, body = post_json("/material/batch/unknown_op", {"action": "eject"})
            self.assertEqual(code, 400)
            self.assertIn("Unknown material batch operation", body["error"])


if __name__ == "__main__":
    unittest.main()
