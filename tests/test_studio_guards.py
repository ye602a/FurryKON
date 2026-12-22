"""Offline FurryKON × FPW Studio request and bridge contracts."""
import base64
from email.message import Message
import io
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from studio import z5ii_ptp_companion as ptp


class BridgeTests(unittest.TestCase):
    def test_unsupported_bridge_and_device_close_before_commands(self):
        for protocol, device, reason in ((2, "VID_04B0", "Outdated"), (3, "VID_0000", "VID_04B0")):
            with patch.object(ptp.subprocess, "Popen") as spawn:
                proc = spawn.return_value
                proc.stdout.readline.return_value = json.dumps(
                    dict(ok=True, bridge_protocol=protocol, device_id=device))
                with self.assertRaisesRegex(RuntimeError, reason):
                    ptp.Z5iiPtpClient()
                proc.stdin.write.assert_called_once_with("quit\n")
                proc.wait.assert_called_once()

    def test_cross_model_filter_and_command_failure(self):
        with patch.object(ptp.subprocess, "Popen") as spawn:
            proc = spawn.return_value
            proc.stdout.readline.side_effect = [
                json.dumps(dict(ok=True, bridge_protocol=3, device_id="vid_04b0&pid_0001")),
                json.dumps(dict(ok=False)),
            ]
            with ptp.Z5iiPtpClient(device_filter="测试 1") as client:
                argv = spawn.call_args.args[0]
                self.assertEqual(argv[1], "--device-b64")
                self.assertEqual(base64.b64decode(argv[2]).decode(), "测试 1")
                with self.assertRaisesRegex(RuntimeError, "Bridge command failed"):
                    client.opcodes()


class RequestTests(unittest.TestCase):
    def test_only_authorized_local_json_commands_are_dispatched(self):
        # Load the HTTP handler without requiring the optional image renderer.
        with patch.dict(sys.modules, {"PIL": Mock()}), patch.object(sys, "path", sys.path.copy()):
            from studio import z5ii_fpw_studio as app
            manager = Mock()
            with patch.object(app.secrets, "token_urlsafe", return_value="fixture"):
                handler = app.make_handler(manager, Mock())
        local = "127.0.0.1:1234"
        body = b'{"action":"toggle_lv"}'
        headers = {"Host": local, "X-FPW-Token": "fixture", "Content-Length": str(len(body)),
                   "Content-Type": "application/json", "Origin": "http://" + local}
        for name, value, status in (
            ("Host", "example.invalid", 403), ("Origin", "null", 403),
            ("Referer", "http://" + local + ".invalid/", 403),
            ("X-FPW-Token", None, 403), ("X-FPW-Token", "wrong", 403),
            ("X-FPW-Token", ["fixture", "fixture"], 403),
            ("Content-Length", ["22", "22"], 400), ("Transfer-Encoding", "chunked", 400),
            ("Content-Length", "8193", 413), ("Content-Type", "text/plain", 415),
            ("Host", local, 200),
        ):
            with self.subTest(name=name, value=value):
                request = object.__new__(handler)
                request.server = SimpleNamespace(server_port=1234)
                request.path = "/api/cmd"
                request.headers = Message()
                for key, item in (headers | {name: value}).items():
                    if item is not None:
                        for v in item if isinstance(item, list) else [item]:
                            request.headers[key] = v
                request.rfile = io.BytesIO(body)
                request.send_error = Mock()
                request._json = Mock()
                manager.reset_mock()
                request.do_POST()
                if status == 200:
                    request.send_error.assert_not_called()
                    manager.enqueue.assert_called_once_with("toggle_lv", {})
                else:
                    request.send_error.assert_called_once_with(status)
                    manager.enqueue.assert_not_called()

    def test_auto_connect_and_multi_camera_picker_contracts(self):
        with patch.dict(sys.modules, {"PIL": Mock()}), patch.object(sys, "path", sys.path.copy()):
            from studio import z5ii_fpw_studio as app
            mgr = app.StudioCameraManager(start_thread=False)

            devs_two = mgr._normalize_devices([
                {"friendly_name": "Z5_2", "usb_pid": "0456", "device_id": "vid_04b0&pid_0456"},
                {"friendly_name": "Z 8", "usb_pid": "044D", "device_id": "vid_04b0&pid_044d"},
            ])
            # 0 cameras -> calm standby
            self.assertEqual(mgr._choose_connect_target([], True), (None, False))
            self.assertFalse(mgr.multi_device_prompt)
            # 1 camera -> zero-click auto-connect
            self.assertEqual(mgr._choose_connect_target([devs_two[0]], True), ("0456", True))
            self.assertFalse(mgr.multi_device_prompt)
            # 2+ cameras without filter -> MUST prompt instead of grabbing the first body (U10)
            self.assertEqual(mgr._choose_connect_target(devs_two, True), (None, False))
            self.assertTrue(mgr.multi_device_prompt)
            # Explicit filter selects uniquely
            mgr.device_filter = "044D"
            self.assertEqual(mgr._choose_connect_target(devs_two, True), ("044D", True))
            self.assertFalse(mgr.multi_device_prompt)
            # select_device input validation & strict bool validation
            self.assertFalse(mgr.enqueue("select_device", {"device": "x" * 129})["ok"])
            self.assertFalse(mgr.enqueue("select_device", {"device": 123})["ok"])
            self.assertTrue(mgr.enqueue("select_device", {"device": "0456"})["ok"])
            self.assertFalse(mgr.enqueue("set_auto_connect", {"enabled": "false"})["ok"])
            self.assertTrue(mgr.auto_connect)
            self.assertFalse(mgr.enqueue("set_auto_sample", {"enabled": "false"})["ok"])
            self.assertFalse(mgr.auto_sample)
            self.assertTrue(mgr.enqueue("set_auto_connect", {"enabled": False})["ok"])
            self.assertFalse(mgr.auto_connect)
            self.assertTrue(mgr.enqueue("clear_logs", {})["ok"])
            self.assertEqual(mgr.logs, [])

    def test_disconnect_clears_state_and_connect_failure_closes_bridge(self):
        with patch.dict(sys.modules, {"PIL": Mock()}), patch.object(sys, "path", sys.path.copy()):
            from studio import z5ii_fpw_studio as app
            mgr = app.StudioCameraManager(start_thread=False)
            # Partial connect failure after Z5iiPtpClient() succeeds MUST close the bridge
            fake_cam = Mock()
            fake_cam.hello = {"friendly_name": "Z5_2", "usb_pid": "0456", "device_id": "vid_04b0&pid_0456"}
            fake_cam.read.side_effect = RuntimeError("usb dropped during telemetry")
            with patch.object(app, "Z5iiPtpClient", return_value=fake_cam):
                self.assertIsNone(mgr._connect_and_start_lv("0456"))
            fake_cam.close.assert_called_once()
            self.assertFalse(mgr.connected)

            # _close_cam must stop active AF trace and purge stale frame/telemetry state
            mgr.connected = True
            mgr.lv_active = True
            mgr.last_jpg = b"old-jpeg"
            mgr.lv_meta = {"sensor_wh": [6048, 4032]}
            mgr.device_id = "vid_04b0&pid_0456"
            mgr.af_trail.append([0.5, 0.5, 0])
            mgr.battery = 88
            mgr.trace_rec.active = True
            mgr.trace_rec.stop = Mock()
            mgr._close_cam(fake_cam)
            mgr.trace_rec.stop.assert_called_once()
            self.assertEqual(mgr.last_jpg, b"")
            self.assertEqual(mgr.lv_meta, {})
            self.assertEqual(mgr.device_id, "")
            self.assertEqual(len(mgr.af_trail), 0)
            self.assertIsNone(mgr.battery)

            # _close_cam must survive trace_rec.stop() OSError and STILL close cam + purge stale state
            err_cam = Mock()
            mgr.connected = True
            mgr.lv_active = True
            mgr.last_jpg = b"old-jpeg-2"
            mgr.trace_rec.active = True
            mgr.trace_rec.stop = Mock(side_effect=OSError("disk full"))
            mgr._close_cam(err_cam)
            err_cam.close.assert_called_once()
            self.assertFalse(mgr.connected)
            self.assertFalse(mgr.trace_rec.active)
            self.assertEqual(mgr.last_jpg, b"")

            # Telemetry disconnect while LV is paused must close cam instead of staying connected forever
            paused_cam = Mock()
            paused_cam.read.side_effect = BrokenPipeError("bridge gone")
            mgr.connected = True
            mgr.lv_active = False
            mgr.lv_wanted = False
            mgr.auto_connect = False
            mgr.stop_evt.clear()
            with patch.object(mgr, "_attempt_auto_connect", return_value=paused_cam):
                orig_close2 = mgr._close_cam
                def _close_paused(c):
                    orig_close2(c)
                    mgr.stop_evt.set()
                with patch.object(mgr, "_close_cam", side_effect=_close_paused) as close_spy2, \
                     patch.object(app.time, "monotonic", side_effect=[0.0, 0.0, 2.0, 2.1, 2.2]):
                    mgr._run()
                self.assertGreaterEqual(close_spy2.call_count, 1)

            # Periodic LV auto-retry exception must NOT kill the camera worker loop
            mgr.stop_evt.clear()
            boom_cam = Mock()
            boom_cam.start_liveview.side_effect = RuntimeError("pipe closed")
            boom_cam.device_ready.return_value = True
            mgr.lv_active = False
            mgr.lv_wanted = True
            mgr.auto_connect = False
            mgr._last_lv_retry_ts = 0.0
            with patch.object(mgr, "_attempt_auto_connect", return_value=boom_cam):
                orig_close = mgr._close_cam
                def _close_and_stop(c):
                    orig_close(c)
                    mgr.stop_evt.set()
                with patch.object(mgr, "_close_cam", side_effect=_close_and_stop) as close_spy:
                    mgr._run()
                self.assertGreaterEqual(close_spy.call_count, 1)

    def test_frontend_switch_keeps_stream_until_state_confirms(self):
        from pathlib import Path
        import re

        html = (Path(__file__).resolve().parents[1] / "studio" / "fpw_studio_ui.html").read_text("utf-8")
        for fn in ("triggerReconnect", "selectCamera"):
            m = re.search(rf"function {fn}\([^)]*\)\s*\{{(.*?)\n\}}", html, re.S)
            self.assertIsNotNone(m, fn)
            body = m.group(1)
            self.assertNotIn("removeAttribute", body, f"{fn} must not clear lvImg src before backend confirms")
            self.assertNotIn(".src =", body, f"{fn} must not reset lvImg src before backend confirms")
        self.assertIn("(st.stream_epoch || 0) > lastAttachedEpoch", html)
        self.assertIn("async function pollLoop()", html)

    def test_new_camera_actions_authorized_and_unknown_rejected(self):
        with patch.dict(sys.modules, {"PIL": Mock()}), patch.object(sys, "path", sys.path.copy()):
            from studio import z5ii_fpw_studio as app
            manager = Mock()
            with patch.object(app.secrets, "token_urlsafe", return_value="fixture"):
                handler = app.make_handler(manager, Mock())
        local = "127.0.0.1:1234"
        for action, expect_ok in (
            ("select_device", True),
            ("refresh_devices", True),
            ("set_auto_connect", True),
            ("clear_logs", True),
            ("shell_exec", False),
        ):
            payload = {"action": action, "device": "0456"} if action == "select_device" else {"action": action}
            body = json.dumps(payload).encode("utf-8")
            request = object.__new__(handler)
            request.server = SimpleNamespace(server_port=1234)
            request.path = "/api/cmd"
            request.headers = Message()
            for k, v in {
                "Host": local,
                "X-FPW-Token": "fixture",
                "Content-Length": str(len(body)),
                "Content-Type": "application/json",
                "Origin": "http://" + local,
            }.items():
                request.headers[k] = v
            request.rfile = io.BytesIO(body)
            request.send_error = Mock()
            request._json = Mock()
            manager.reset_mock()
            request.do_POST()
            if expect_ok:
                request.send_error.assert_not_called()
                manager.enqueue.assert_called_once()
            else:
                request.send_error.assert_called_once_with(400)
                manager.enqueue.assert_not_called()
