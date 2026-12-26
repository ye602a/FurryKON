"""Offline FurryKON × FPW Studio request and bridge contracts."""
import base64
from email.message import Message
import io
import json
import struct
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


class LiveViewHeaderTests(unittest.TestCase):
    @staticmethod
    def header(boxes, selected=0, count=None, size=1024, declared=None):
        hdr = bytearray(size)
        struct.pack_into(">I", hdr, 8, size if declared is None else declared)
        struct.pack_into(">2H", hdr, 0x10, 384, 256)
        hdr[0x29:0x2F] = bytes([0xab, 2, 3, len(boxes) if count is None else count, selected, 0xef])
        for i, (cx, cy, w, h) in enumerate(boxes):
            struct.pack_into(">4H", hdr, 0x30 + i * 8, w, h, cx, cy)
        return bytes(hdr)

    def record(self, headers):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with patch.dict(sys.modules, {"PIL": Mock()}), patch.object(sys, "path", sys.path.copy()):
            from studio import z5ii_fpw_studio as app
        recorder = app.AfTraceRecorder()
        with TemporaryDirectory() as tmp, patch.object(app, "REC_DIR", Path(tmp)):
            recorder.start("boxes")
            try:
                for hdr in headers:
                    recorder.record_frame(b"", hdr, ptp.parse_z5ii_lv_ex_header(hdr), {})
            finally:
                recorder.stop()
            rows = (recorder.session_dir / "af_trace.jsonl").read_text("utf-8").splitlines()
            summary = json.loads((recorder.session_dir / "session_summary.json").read_text("utf-8"))
            return [json.loads(row) for row in rows], summary

    def test_area_box_insertion_and_single_or_empty_outputs(self):
        eye, side, area = [80, 100, 10, 10], [120, 100, 10, 10], [160, 100, 60, 10]
        pair = self.header([eye, side])
        inserted = self.header([area, eye, side], 1)
        rows, summary = self.record([pair, inserted, pair])
        self.assertEqual([r["af_box_384_xywh"][0] for r in rows], [80, 80, 80])
        self.assertEqual([r["af_slot0_sensor_xywh"] for r in rows], [eye, area, eye])
        self.assertEqual([r["af_boxes_sensor_xywh"] for r in rows],
                         [[eye, side], [area, eye, side], [eye, side]])
        self.assertEqual([r["af_box_count"] for r in rows], [2, 3, 2])
        self.assertEqual([r["af_selected_idx"] for r in rows], [0, 1, 0])
        self.assertEqual(rows[1]["lv_af_flags_29_2e"], "ab02030301ef")
        self.assertEqual(ptp.parse_z5ii_lv_ex_header(inserted)["af_center_norm"], [0.2083, 0.3906])
        self.assertFalse(any(r["is_jump"] for r in rows))
        self.assertEqual(summary["jump_events"], 0)
        self.assertEqual(summary["selected_idx_nonzero_frames"], 1)

        rows, summary = self.record([self.header([side]), self.header([area]), self.header([])])
        self.assertEqual([r["af_box_sensor_xywh"] for r in rows], [side, area, [0]*4])
        self.assertEqual([r["af_box_count"] for r in rows], [1, 1, 0])
        for row in rows:
            self.assertEqual(row["af_selected_idx"], 0)
            self.assertNotIn("af_boxes_sensor_xywh", row)
        self.assertEqual(summary["jump_events"], 1)
        self.assertEqual(summary["drop_events"], 1)
        self.assertIsNone(ptp.parse_z5ii_lv_ex_header(self.header([]))["af_center_norm"])

    def test_sparse_slots_fallback_and_selected_grid(self):
        grid, eye, blank = [250, 100, 254, 286], [80, 100, 10, 10], [11, 12, 0, 20]
        rows, summary = self.record([
            self.header([blank, eye, grid], 2), self.header([eye, blank], 1),
            self.header([blank, eye], 9), self.header([eye], count=0),
            self.header([blank, [13, 14, 20, 0]], 1),
        ])
        self.assertEqual([r["af_box_sensor_xywh"] for r in rows], [grid, eye, eye, eye, [0]*4])
        self.assertEqual(rows[0]["af_boxes_sensor_xywh"], [eye, grid])
        self.assertEqual(rows[0]["af_slot0_sensor_xywh"], blank)
        self.assertEqual(summary["selected_idx_nonzero_frames"], 1)
        self.assertEqual(summary["fixed_grid_jumps"], 1)
        self.assertEqual(summary["jump_events"], 1)
        self.assertIsNone(ptp.parse_z5ii_lv_ex_header(self.header([blank], count=0))["af_center_norm"])
        no_sensor = bytearray(self.header([eye]))
        no_sensor[0x10:0x12] = bytes(2)
        self.assertIsNone(ptp.parse_z5ii_lv_ex_header(no_sensor)["af_center_norm"])

    def test_header_and_slot_bounds(self):
        parse = ptp.parse_z5ii_lv_ex_header
        for size in range(0x38):
            self.assertEqual(parse(bytes(size)), {"header_bytes": size})
        boxes = [[i, 100, 10, 10] for i in range(97)]
        for declared, actual, expected in ((0x3f, 1024, 1), (0xffffffff, 0x47, 2),
                                           (0x37, 0x48, 3), (1024, 1024, 96)):
            with self.subTest(declared=declared, actual=actual):
                hdr = self.header(boxes, expected, count=255, declared=declared)[:actual]
                meta = parse(hdr)
                self.assertEqual(meta["af_box_count"], 255)
                self.assertEqual(meta["af_boxes_sensor_xywh"], boxes[:expected])
                self.assertEqual(meta["af_box_sensor_xywh"], boxes[0])
        self.assertEqual(parse(self.header(boxes, 95))["af_box_sensor_xywh"], boxes[95])


class FocusModeTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(sys.modules, {"PIL": Mock()}), patch.object(sys, "path", sys.path.copy()):
            from studio import z5ii_fpw_studio
        self.app = z5ii_fpw_studio

    def test_focus_mode_write_readback_and_log(self):
        manager = self.app.StudioCameraManager(start_thread=False)
        manager.log = Mock()
        for mode, label in [(0, "0 (AF-S)"), (1, "1 (AF-C)"), (5, "5 (AF-A)"),
                            (4, "4 (MF)"), (9, "unknown(9)")]:
            with self.subTest(mode=mode):
                cam = Mock()
                cam.write.return_value = (0x2001, None)
                cam.read.side_effect = lambda op, pid: (0x2001, None, bytes([mode]) if pid == 0xD061 else b"")
                manager._handle_cmd(cam, "set_focus_mode", {"val": mode})
                cam.write.assert_called_once_with(0x943C, bytes([mode]), 0xD061)
                cam.read.assert_any_call(0x943B, 0xD061)
                self.assertEqual(manager.focus_mode, mode)
                self.assertIn(label, manager.log.call_args.args[0])

    def test_focus_mode_buttons_and_script(self):
        import re
        import shutil
        import subprocess

        html = self.app.HTML_PATH.read_text("utf-8")
        segment = html.split('id="fmode-seg">', 1)[1].split("</div>", 1)[0]
        buttons = re.findall(r'data-fmode="(\d+)">([^<]+)</button>', segment)
        self.assertEqual(buttons, [("0", "AF-S"), ("1", "AF-C"), ("5", "AF-A"), ("4", "MF")])
        if shutil.which("node"):
            scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
            self.assertTrue(scripts)
            for script in scripts:
                subprocess.run(["node", "--check"], input=script, encoding="utf-8", check=True)
            sync = re.search(r"function syncButtons\(\).*?\n}", html, re.S).group()
            harness = """
const buttons = [0, 1, 5, 4].map(mode => ({
  dataset: {fmode: String(mode)},
  classList: {toggle(name, on) {this.active = on;}}
}));
const document = {querySelectorAll: s => s === "#fmode-seg .seg-btn" ? buttons : []};
const subjTab = "photo", lastState = {};
let lastAutoExpandedAfm;
for (const mode of [0, 1, 5, 4, 9, null]) {
  lastState.focus_mode = mode;
  syncButtons();
  for (const b of buttons) {
    if (b.classList.active !== (Number(b.dataset.fmode) === mode)) throw Error(String(mode));
  }
}
"""
            subprocess.run(["node"], input=sync + harness, encoding="utf-8", check=True)

    def test_recorded_jump_diagnostics_and_original_metrics(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        app = self.app
        recorder = app.AfTraceRecorder()
        with TemporaryDirectory() as tmp, patch.object(app, "REC_DIR", Path(tmp)):
            recorder.start("sample")
            recorder.t0 = app.time.monotonic() - 60
            x = 1500
            for i in range(36):
                if i in (1, 2, 17, 33, 34):
                    x = 4500 if x == 1500 else 1500
                size = (254, 286) if i in (1, 2, 16) else (254, 285)
                box = [x, 2000, *size] if i != 35 else [0, 0, 0, 0]
                mode = [0, 1, 5, 4, 9, None][i % 6]
                recorder.record_frame(b"", b"", {"af_box_sensor_xywh": box}, {"focus_mode": mode})
            recorder.stop()
            summary = json.loads((recorder.session_dir / "session_summary.json").read_text("utf-8"))
            self.assertEqual(summary["jump_pairs_le_15f"], 3)
            self.assertEqual(summary["fixed_grid_jumps"], 3)
            self.assertEqual(summary["focus_mode_counts"], {
                "0 (AF-S)": 6, "1 (AF-C)": 6, "5 (AF-A)": 6, "4 (MF)": 6,
                "unknown(9)": 6, "unavailable": 6,
            })
            for key, expected in {
                "total_frames": 36, "locked_frames": 35, "lock_rate_pct": 97.2,
                "jump_events": 5, "jump_rate_per_min": round(300 / summary["duration_s"], 1),
                "drop_events": 1, "jump_threshold_384_px": 18, "max_jump_384_px": 190.47,
                "large_box_frames_ge25pct": 0, "edge_zone_frames_15pct": 0,
            }.items():
                self.assertEqual(summary[key], expected, key)
            recorder.start("empty")
            empty = recorder.stop()
            self.assertEqual(empty["jump_pairs_le_15f"], 0)
            self.assertEqual(empty["fixed_grid_jumps"], 0)
            self.assertEqual(empty["focus_mode_counts"], {})


class TraceStorageOptimizationTests(unittest.TestCase):
    @staticmethod
    def _make_jpeg(color: tuple[int, int, int]) -> bytes:
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (64, 48), color).save(buf, format="JPEG", quality=92)
        return buf.getvalue()

    def test_webp_dedup_raw_dedup_event_smart_and_export(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import importlib
        import re
        from PIL import Image

        # Fresh import with real PIL so WebP encoding & preview rendering are exercised end-to-end
        import studio as studio_pkg
        sys.modules.pop("studio.z5ii_fpw_studio", None)
        if hasattr(studio_pkg, "z5ii_fpw_studio"):
            delattr(studio_pkg, "z5ii_fpw_studio")
        app = importlib.import_module("studio.z5ii_fpw_studio")

        jpg_a = self._make_jpeg((180, 40, 30))
        jpg_b = self._make_jpeg((30, 140, 200))
        jpg_c = self._make_jpeg((40, 200, 90))

        # 1) webp_dedup (default): deduplicates consecutive frames + encodes unique frames as WebP + exports cleanly
        with TemporaryDirectory() as tmp:
            rec_root = Path(tmp) / "rec"
            exp_root = Path(tmp) / "exp"
            with patch.object(app, "REC_DIR", rec_root), patch.object(app, "EXPORT_TRACE_DIR", exp_root):
                rec = app.AfTraceRecorder()
                rec.start("dedup")
                rec.record_frame(jpg_a, b"", {"af_box_sensor_xywh": [1000, 1000, 100, 100]}, {"focus_mode": 1})
                rec.record_frame(jpg_a, b"", {"af_box_sensor_xywh": [1000, 1000, 100, 100]}, {"focus_mode": 1})
                rec.record_frame(jpg_b, b"", {"af_box_sensor_xywh": [4000, 1000, 100, 100]}, {"focus_mode": 1})
                rec.record_frame(jpg_b, b"", {"af_box_sensor_xywh": [4000, 1000, 100, 100]}, {"focus_mode": 1})
                summ = rec.stop()
                self.assertEqual(summ["storage_mode"], "webp_dedup")
                self.assertEqual(summ["total_frames"], 4)
                self.assertEqual(summ["unique_image_frames"], 2)
                self.assertEqual(summ["saved_image_frames"], 2)
                self.assertEqual(summ["dedup_skipped_frames"], 2)
                rows = [json.loads(ln) for ln in (rec.session_dir / "af_trace.jsonl").read_text("utf-8").splitlines()]
                self.assertEqual(len(rows), 4)
                self.assertFalse(rows[0]["is_duplicate_frame"])
                self.assertTrue(rows[1]["is_duplicate_frame"])
                self.assertEqual(rows[0]["frame_file"], rows[1]["frame_file"])
                self.assertEqual(rows[2]["frame_file"], rows[3]["frame_file"])
                self.assertTrue(rows[0]["frame_file"].endswith(".webp"))
                with Image.open(rec.session_dir / rows[0]["frame_file"]) as im:
                    self.assertEqual(im.size, (64, 48))
                self.assertEqual(len(list((rec.session_dir / "frames").iterdir())), 2)
                self.assertEqual(len(summ["preview_files"]), 1)

                ok, _ = rec.export_trace_bundle()
                self.assertTrue(ok)
                exported_frames = sorted((exp_root / rec.session_id / "key_frames").iterdir())
                self.assertEqual([p.suffix for p in exported_frames], [".webp", ".webp"])

                # 2) raw_dedup: preserves exact camera JPEG bytes while skipping consecutive duplicates
                rec.start("raw", storage_mode="raw_dedup")
                rec.record_frame(jpg_a, b"", {"af_box_sensor_xywh": [1000, 1000, 100, 100]}, {})
                rec.record_frame(jpg_a, b"", {"af_box_sensor_xywh": [1000, 1000, 100, 100]}, {})
                rec.record_frame(jpg_b, b"", {"af_box_sensor_xywh": [1020, 1000, 100, 100]}, {})
                raw_summ = rec.stop()
                self.assertEqual(raw_summ["storage_mode"], "raw_dedup")
                self.assertEqual(raw_summ["saved_image_frames"], 2)
                self.assertEqual(raw_summ["dedup_skipped_frames"], 1)
                self.assertEqual((rec.session_dir / "frames" / "f_000000.jpg").read_bytes(), jpg_a)
                self.assertEqual((rec.session_dir / "frames" / "f_000002.jpg").read_bytes(), jpg_b)

                # 3) event_smart: buffers calm frames, flushes pre-event ring on jump, saves post-event window
                times = iter([100.0, 100.05, 100.15, 100.25, 100.35, 102.00, 102.10, 102.20])
                with patch.object(app.time, "monotonic", side_effect=lambda: next(times, 102.30)):
                    rec.start("smart", storage_mode="event_smart")
                    # idx 0 (t=0.05): initial frame saved
                    rec.record_frame(jpg_a, b"", {"af_box_sensor_xywh": [1000, 1000, 100, 100]}, {})
                    # idx 1 (t=0.15): calm unique frame -> buffered in ring, not immediately saved
                    rec.record_frame(jpg_b, b"", {"af_box_sensor_xywh": [1010, 1000, 100, 100]}, {})
                    # idx 2 (t=0.25): jump -> flushes idx 1 from ring + saves idx 2
                    rec.record_frame(jpg_c, b"", {"af_box_sensor_xywh": [4200, 1000, 100, 100]}, {})
                    # idx 3 (t=0.35): within 1.0s post-event window -> saved
                    rec.record_frame(jpg_a, b"", {"af_box_sensor_xywh": [4210, 1000, 100, 100]}, {})
                    # idx 4 (t=2.00): calm past keepalive (0.5s) -> saved as keepalive
                    rec.record_frame(jpg_b, b"", {"af_box_sensor_xywh": [4210, 1000, 100, 100]}, {})
                    # idx 5 (t=2.10): calm within 0.5s keepalive -> buffered only, never saved
                    rec.record_frame(jpg_c, b"", {"af_box_sensor_xywh": [4210, 1000, 100, 100]}, {})
                    smart_summ = rec.stop()
                self.assertEqual(smart_summ["storage_mode"], "event_smart")
                self.assertEqual(smart_summ["total_frames"], 6)
                self.assertEqual(smart_summ["saved_image_frames"], 5)
                saved_names = sorted(p.name for p in (rec.session_dir / "frames").iterdir())
                self.assertEqual(saved_names, ["f_000000.jpg", "f_000001.jpg", "f_000002.jpg", "f_000003.jpg", "f_000004.jpg"])

        # 4) Reject invalid storage_mode in StudioCameraManager.enqueue and verify UI selector buttons
        mgr = app.StudioCameraManager(start_thread=False)
        self.assertFalse(mgr.enqueue("toggle_af_trace", {"tag": "bad", "storage_mode": "invalid_mode"})["ok"])
        self.assertFalse(mgr.trace_rec.active)
        html = app.HTML_PATH.read_text("utf-8")
        seg = html.split('id="trace-storage-row"', 1)[1].split("</div>", 1)[0]
        modes = re.findall(r'data-storage="([^"]+)"', seg)
        self.assertEqual(modes, ["webp_dedup", "event_smart", "raw_dedup"])

    def test_backpressure_keeps_all_jsonl_ordered_and_isolated_across_sessions(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import importlib
        import threading

        import studio as studio_pkg
        sys.modules.pop("studio.z5ii_fpw_studio", None)
        if hasattr(studio_pkg, "z5ii_fpw_studio"):
            delattr(studio_pkg, "z5ii_fpw_studio")
        app = importlib.import_module("studio.z5ii_fpw_studio")

        jpgs = [self._make_jpeg((i * 11 % 255, i * 29 % 255, i * 47 % 255)) for i in range(12)]

        # 1) Backpressure: saturated image queue must NEVER drop/reorder JSONL rows and must report exact counts
        with TemporaryDirectory() as tmp:
            rec_root = Path(tmp) / "rec"
            gate = threading.Event()
            entered = threading.Event()
            orig_loop = app.AfTraceRecorder._image_writer_loop

            def gated_loop(img_q):
                entered.set()
                gate.wait(timeout=3.0)
                orig_loop(img_q)

            with patch.object(app, "REC_DIR", rec_root), \
                 patch.object(app, "TRACE_IMAGE_QUEUE_MAX", 2), \
                 patch.object(app, "TRACE_IMAGE_WORKERS", 1), \
                 patch.object(app.AfTraceRecorder, "_image_writer_loop", staticmethod(gated_loop)):
                rec = app.AfTraceRecorder()
                rec.start("bp", storage_mode="webp_dedup")
                entered.wait(timeout=1.0)
                for i in range(10):
                    # Each unique frame followed by a duplicate -> 20 total frames, 10 unique
                    rec.record_frame(jpgs[i], b"", {"af_box_sensor_xywh": [1000 + i * 50, 1000, 100, 100]}, {"focus_mode": 1})
                    rec.record_frame(jpgs[i], b"", {"af_box_sensor_xywh": [1000 + i * 50, 1000, 100, 100]}, {"focus_mode": 1})
                gate.set()
                summ = rec.stop()
                rows = [json.loads(ln) for ln in (rec.session_dir / "af_trace.jsonl").read_text("utf-8").splitlines()]
                self.assertEqual(len(rows), 20)
                self.assertEqual([r["idx"] for r in rows], list(range(20)))
                self.assertEqual(summ["total_frames"], 20)
                self.assertEqual(summ["unique_image_frames"], 10)
                self.assertEqual(summ["dedup_skipped_frames"], 10)
                # Under backpressure, frames fall back to synchronous raw JPEG instead of being discarded
                self.assertEqual(summ["dropped_image_frames"], 0)
                self.assertGreater(summ["fallback_raw_frames"], 0)
                self.assertEqual(summ["saved_image_frames"], 10)
                disk_files = list((rec.session_dir / "frames").iterdir())
                self.assertEqual(len(disk_files), 10)
                for r in rows:
                    self.assertIsNotNone(r["frame_file"])
                    self.assertTrue((rec.session_dir / r["frame_file"]).exists(), r["frame_file"])

        # 2) Cross-session isolation: even if session 1 stop() times out with a stalled worker,
        # session 2 must never receive session 1 rows, never race on the new queue, and get a distinct dir
        with TemporaryDirectory() as tmp:
            rec_root = Path(tmp) / "rec"
            stall_gate = threading.Event()
            first_session_loop_started = threading.Event()
            call_num = {"n": 0}
            orig_loop = app.AfTraceRecorder._image_writer_loop

            def selective_stall_loop(img_q):
                call_num["n"] += 1
                if call_num["n"] == 1:
                    first_session_loop_started.set()
                    stall_gate.wait(timeout=3.0)
                orig_loop(img_q)

            with patch.object(app, "REC_DIR", rec_root), \
                 patch.object(app, "TRACE_IMAGE_WORKERS", 1), \
                 patch.object(app.AfTraceRecorder, "_image_writer_loop", staticmethod(selective_stall_loop)):
                rec = app.AfTraceRecorder()
                s1_id = rec.start("general", storage_mode="webp_dedup")
                first_session_loop_started.wait(timeout=1.0)
                for i in range(4):
                    rec.record_frame(jpgs[i], b"", {"af_box_sensor_xywh": [1000, 1000, 100, 100]}, {"focus_mode": 1})
                with patch.object(app, "TRACE_STOP_DRAIN_TIMEOUT_S", 0.05):
                    rec.stop()  # times out while worker 1 is still stalled on s1's local queue
                s1_dir = rec.session_dir

                s2_id = rec.start("general", storage_mode="webp_dedup")
                self.assertNotEqual(s2_id, s1_id)
                stall_gate.set()  # release s1's old worker WHILE s2 is actively recording!
                for i in range(6):
                    rec.record_frame(jpgs[i + 4], b"", {"af_box_sensor_xywh": [2000, 1000, 100, 100]}, {"focus_mode": 1})
                    rec.record_frame(jpgs[i + 4], b"", {"af_box_sensor_xywh": [2000, 1000, 100, 100]}, {"focus_mode": 1})
                s2_summ = rec.stop()
                s2_dir = rec.session_dir

                s2_rows = [json.loads(ln) for ln in (s2_dir / "af_trace.jsonl").read_text("utf-8").splitlines()]
                self.assertEqual(len(s2_rows), 12)
                self.assertEqual([r["idx"] for r in s2_rows], list(range(12)))
                self.assertEqual(s2_summ["saved_image_frames"], 6)
                self.assertEqual(s2_summ["dropped_image_frames"], 0)
                for r in s2_rows:
                    self.assertTrue((s2_dir / r["frame_file"]).exists())
                # Give s1's released daemon worker a moment to finish draining s1's own isolated queue
                s1_rows = [json.loads(ln) for ln in (s1_dir / "af_trace.jsonl").read_text("utf-8").splitlines()]
                self.assertEqual([r["idx"] for r in s1_rows], [0, 1, 2, 3])

        # 3) High-throughput multi-worker webp_dedup burst: 60 frames (30 unique + 30 dup), 0 drops, strict order
        with TemporaryDirectory() as tmp:
            rec_root = Path(tmp) / "rec"
            with patch.object(app, "REC_DIR", rec_root):
                rec = app.AfTraceRecorder()
                rec.start("burst", storage_mode="webp_dedup")
                for i in range(30):
                    j = jpgs[i % len(jpgs)] if i == 0 or (i % len(jpgs)) != ((i - 1) % len(jpgs)) else jpgs[(i + 1) % len(jpgs)]
                    rec.record_frame(j, b"", {"af_box_sensor_xywh": [1200, 1200, 120, 120]}, {"focus_mode": 1})
                    rec.record_frame(j, b"", {"af_box_sensor_xywh": [1200, 1200, 120, 120]}, {"focus_mode": 1})
                summ = rec.stop()
                rows = [json.loads(ln) for ln in (rec.session_dir / "af_trace.jsonl").read_text("utf-8").splitlines()]
                self.assertEqual(len(rows), 60)
                self.assertEqual([r["idx"] for r in rows], list(range(60)))
                self.assertEqual(summ["dropped_image_frames"], 0)
                self.assertEqual(summ["saved_image_frames"], 30)
                self.assertEqual(len(list((rec.session_dir / "frames").iterdir())), 30)
