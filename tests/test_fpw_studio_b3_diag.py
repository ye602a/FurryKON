"""Offline FKB3 v1/v2 wire, camera worker, CLI and localhost contracts."""
import base64
from contextlib import redirect_stdout
import http.client
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from studio import z5ii_ptp_companion as ptp

# The diagnostic path doesn't require the optional AF image renderer.
with patch.dict(sys.modules, {"PIL": Mock()}), patch.object(sys, "path", sys.path.copy()):
    from studio import z5ii_fpw_studio as app


SHA = "60467b53e0e0d4c9001206962cb16581cb69cef99ca94d9efbadeea310573134"
VERSION = "FurryKON v1.3.0-b3-ro"
TAG = "b3-abcdef12"


def vector(flags=5, events=5, free=0x123456789):
    raw = bytearray(4096)
    struct.pack_into("<4I", raw, 0, 0x33424B46, 1, 0x1000, flags)
    struct.pack_into("<Q", raw, 0x10, free)
    struct.pack_into("<4I", raw, 0x18, 11, 23, 1, 1)
    raw[0x28:0x2A] = bytes([1, 2])
    struct.pack_into("<II", raw, 0x2C, 42, 43)
    raw[0x34:0x34 + len(VERSION)] = VERSION.encode()
    raw[0x54:0x54 + len(TAG)] = TAG.encode()
    if flags & 1:
        struct.pack_into("<4I", raw, 0x80, 0x44534B46, 1, 7, 4)
        struct.pack_into("<4I", raw, 0x90, 0, 0, 0x0201, 12)
        struct.pack_into("<2I", raw, 0xA0, 101, 0xEEDC884B)
        raw[0xA8:0xC8] = bytes.fromhex(SHA)
        struct.pack_into("<4I", raw, 0xD0, events, 0, 0, 1)
        struct.pack_into("<4I", raw, 0xE0, 3, 3, 1540560, 0x80001003)
        for i in range(events):
            struct.pack_into("<4I", raw, 0x400 + (i % 64) * 16, i, i % 7, i % 14, 1000 + i)
    return bytes(raw)


def vector_v2(flags=0x0D, seq=42, end=42):
    raw = bytearray(vector(flags=flags))
    struct.pack_into("<I", raw, 4, 2)
    struct.pack_into("<32s24s", raw, 0x34, b"FurryKON v1.3.0-b4.0-ro", b"b40-abcdef12")
    if flags & 8:
        struct.pack_into("<4I", raw, 0x100, seq, 101, 102, 103)
        struct.pack_into("<4I", raw, 0x110, 104, 105, 106, 0x89ABCDEF)
        struct.pack_into("<4I", raw, 0x120, 0xA00B1350, 0xEEDC884B, 110, 111)
        struct.pack_into("<4I", raw, 0x130, 6, 11, 0x80000001, 115)
        struct.pack_into("<4I", raw, 0x140, 116, 117, 118, 119)
        struct.pack_into("<4I", raw, 0x150, 1, 0xAF, 122, 0x1E1)
        struct.pack_into("<4I", raw, 0x160, 124, 125, 126, 127)
        struct.pack_into("<4I", raw, 0x170, 128, 129, 130, end)
    return raw


class WireTests(unittest.TestCase):
    def test_b41_transactions(self):
        for state, label, gate, pending, proof in (
                (7, "ACTIVE", 0, 0, 0xD3), (5, "SAFE", 0, 0, 0xCB),
                (8, "FAULT_ISOLATED", 6, 1, 0xC1)):
            raw = vector_v2()
            struct.pack_into("<32s24s", raw, 0x34, b"FurryKON v1.3.0-b4.1-rw", b"b41-abcdef12")
            struct.pack_into("<III", raw, 0x8C, state, 19 if pending else 0, int(state == 5))
            struct.pack_into("<I", raw, 0x130, gate)
            struct.pack_into("<4I", raw, 0x150, pending, 0xFFFFFFFF, 1540550, proof)
            snap = ptp.parse_fkb3_diag(raw)
            self.assertEqual(snap["state_name"], label)
            self.assertEqual(snap["b4"]["rollback_pending"], pending)
            self.assertNotIn("write_disabled_build", snap["b4"]["proof_flags_decoded"])

    def test_verified_snapshot(self):
        snap = ptp.parse_fkb3_diag(vector())
        expected = dict(
            magic="FKB3", version=1, size=4096, flags=5, fksd_present=True, pool_valid=True,
            changed_during_snapshot=False, project_version=VERSION, build_tag=TAG,
            pool0_tail_free_bytes=0x123456789, boot_step=11, dma_count=23, ready_754=1,
            mount_global_ready=1, mount_slot_a=1, mount_slot_b=2, slot_fsm_a=42, slot_fsm_b=43,
            fksd_magic="FKSD", fksd_version=1, boot_gen=7, state=4, state_name="VERIFIED_READONLY",
            last_err=0, last_err_name="OK", safe_latched=0, slot_states=0x0201,
            slot_state_a=1, slot_state_b=2, hook_hit_count=12, poll_count=101,
            verified_crc32=0xEEDC884B, verified_crc32_hex="0xEEDC884B", verified_sha256=SHA,
            known_payload="V3.3C", events=5, busy=0, activated=0, started=1, opened=3,
            closed=3, bytes_read=1540560, native_status=-2147479549, native_status_hex="0x80001003",
        )
        self.assertEqual({k: snap[k] for k in expected}, expected)
        self.assertFalse(snap["b4_present"])
        self.assertIsNone(snap["b4"])
        self.assertEqual(snap["ring"][-1], dict(poll=4, state=4, state_name="VERIFIED_READONLY",
                                                error=4, error_name="REQUEST", detail=1004))
        bad_digest = bytearray(vector())
        bad_digest[0xC7] ^= 1
        self.assertIsNone(ptp.parse_fkb3_diag(bad_digest)["known_payload"])
        struct.pack_into("<I", bad_digest, 0xA4, 0x2AD63642)
        bad_digest[0xA8:0xC8] = bytes.fromhex("922fc4c96e785ce42d807f032681f99a29a6f6a7a43b42dfa4ebb1450aac58ad")
        self.assertEqual(ptp.parse_fkb3_diag(bad_digest)["known_payload"], "V4.1")
        struct.pack_into("<I", bad_digest, 0xA4, 0xA00B1350)
        self.assertEqual(ptp.parse_fkb3_diag(bad_digest)["known_payload"], "stock")

    def test_flags_and_missing_observer(self):
        snap = ptp.parse_fkb3_diag(vector(flags=4))
        self.assertFalse(snap["fksd_present"])
        self.assertNotIn("state", snap)
        self.assertEqual(snap["ring"], [])
        self.assertEqual((snap["project_version"], snap["build_tag"]), (VERSION, TAG))
        snap = ptp.parse_fkb3_diag(vector(flags=3))
        self.assertTrue(snap["changed_during_snapshot"])
        self.assertFalse(snap["pool_valid"])

    def test_ring_chronology(self):
        for events in (0, 1, 63, 64, 70, 128):
            with self.subTest(events=events):
                snap = ptp.parse_fkb3_diag(vector(events=events))
                self.assertEqual([e["poll"] for e in snap["ring"]], list(range(events))[-64:])

    def test_malformed_and_unsanitized(self):
        for raw in (vector()[:-1], vector() + b"\0"):
            with self.assertRaises(ValueError):
                ptp.parse_fkb3_diag(raw)
        for offset in (0, 4, 8, 0x2A, 0x2B, 0x6C, 0x7F, 0x80, 0x84, 0xC8, 0xCF, 0x800, 0xFFF):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                raw = bytearray(vector())
                raw[offset] ^= 1
                ptp.parse_fkb3_diag(raw)
        for offset, length in ((0x34, 32), (0x54, 24)):
            for field in (b"\x7f", b"\xff", b"\n", b"x\0y", b"a" * length):
                with self.subTest(offset=offset, field=field), self.assertRaises(ValueError):
                    raw = bytearray(vector(flags=0))
                    raw[offset:offset + length] = field.ljust(length, b"\0")
                    ptp.parse_fkb3_diag(raw)
        with self.assertRaises(ValueError):
            ptp.parse_fkb3_diag(vector(flags=0)[:-1] + b"x")


class V2WireTests(unittest.TestCase):
    def test_telemetry_layout_and_decoding(self):
        snap = ptp.parse_fkb3_diag(vector_v2())
        self.assertEqual((snap["version"], snap["flags"], snap["boot_gen"]), (2, 13, 7))
        self.assertTrue(snap["b4_present"])
        self.assertEqual(snap["b4"], dict(
            snapshot_seq=42, boot_gen=101, config_gen=102, media_gen=103,
            live_gen=104, commit_count=105, rollback_count=106, live_754_crc32=0x89ABCDEF,
            rom_crc32=0xA00B1350, candidate_crc32=0xEEDC884B, quiesce_waits=110, blocked_submits=111,
            gate_state=6, transition_reason=11, pending_mask=0x80000001, inflight_peak=115,
            last_gate_us=116, max_gate_us=117, last_copy_us=118, last_verify_us=119,
            rollback_pending=1, last_failure_offset=0xAF, bytes_written=122, proof_flags=0x1E1,
            submit_754=124, complete_754=125, first_new_job_seq=126, last_retired_seq=127,
            dma754_hits=128, reset_count=129, alias_faults=130, snapshot_seq_end=42,
            snapshot_consistent=True, gate_state_name="FAULT_ISOLATED", transition_reason_name="VERIFY_FAIL",
            live_754_crc32_hex="0x89ABCDEF", rom_crc32_hex="0xA00B1350", candidate_crc32_hex="0xEEDC884B",
            pending_mask_hex="0x80000001", proof_flags_hex="0x000001E1", last_failure_offset_hex="0x000000AF",
            proof_flags_decoded=["staged_valid", "observer_gap", "skeleton_verified", "rom_verified",
                                 "write_disabled_build"],
        ))

    def test_optional_blocks_and_unknown_enums(self):
        raw = vector_v2(flags=8)
        struct.pack_into("<2I", raw, 0x130, 7, 13)
        struct.pack_into("<I", raw, 0x15C, 0x8000001E)
        snap = ptp.parse_fkb3_diag(raw)
        self.assertFalse(snap["fksd_present"])
        b4 = snap["b4"]
        self.assertEqual(b4["gate_state_name"], "UNKNOWN(7)")
        self.assertEqual(b4["transition_reason_name"], "UNKNOWN(13)")
        self.assertEqual(b4["proof_flags_decoded"],
                         ["live_readback_valid", "same_bytes", "base_restored", "job_after_publish"])
        self.assertIsNone(ptp.parse_fkb3_diag(vector_v2(flags=5))["b4"])

    def test_racing_snapshot_still_decodes(self):
        for seq, end in ((42, 44), (43, 43), (43, 44)):
            with self.subTest(seq=seq, end=end):
                b4 = ptp.parse_fkb3_diag(vector_v2(seq=seq, end=end))["b4"]
                self.assertFalse(b4["snapshot_consistent"])
                self.assertEqual((b4["snapshot_seq"], b4["snapshot_seq_end"]), (seq, end))

    def test_reserved_ranges_and_versions(self):
        for version in (0, 3):
            raw = bytearray(vector())
            struct.pack_into("<I", raw, 4, version)
            with self.subTest(version=version), self.assertRaises(ValueError):
                ptp.parse_fkb3_diag(raw)
        for offset in (0x2A, 0x2B, 0x6C, 0x7F, 0xC8, 0xCF, 0xF0, 0xFF, 0x180, 0x3FF, 0x800, 0xFFF):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                raw = vector_v2(flags=8)
                raw[offset] = 1
                ptp.parse_fkb3_diag(raw)
        for offset in (0xF0, 0xFF, 0x100, 0x17F, 0x180, 0x3FF):
            with self.subTest(v1_offset=offset), self.assertRaises(ValueError):
                raw = bytearray(vector())
                raw[offset] = 1
                ptp.parse_fkb3_diag(raw)

    def test_extended_errors(self):
        for code, name in enumerate(("SKELETON_MISMATCH", "FP16_INVALID", "ROM_MISMATCH", "BUSY_IPU"), 14):
            with self.subTest(code=code):
                raw = vector_v2()
                struct.pack_into("<I", raw, 0x90, code)
                struct.pack_into("<I", raw, 0x408, code)
                if code == 17:
                    struct.pack_into("<I", raw, 0x40C, (1 << 4) | (2 << 9) | (3 << 16) | (1 << 31))
                snap = ptp.parse_fkb3_diag(raw)
                self.assertEqual(snap["last_err_name"], name)
                self.assertEqual(snap["ring"][0]["error_name"], name)
                if code == 17:
                    self.assertEqual(
                        snap["ring"][0]["quiet_diag_decoded"],
                        ["q_efc0", "service=2", "gate_res=3", "unhealthy"],
                    )

    def test_stock_requires_both_digests_in_v2(self):
        raw = vector_v2()
        struct.pack_into("<I", raw, 0xA4, 0xA00B1350)
        self.assertIsNone(ptp.parse_fkb3_diag(raw)["known_payload"])
        raw[0xA8:0xC8] = bytes.fromhex("66a34f2456804699256b3c9d79da3bb241e2d5b617877b18948c37bdd898d32d")
        self.assertEqual(ptp.parse_fkb3_diag(raw)["known_payload"], "stock")
        raw[0xA4] ^= 1
        self.assertIsNone(ptp.parse_fkb3_diag(raw)["known_payload"])


class ClientTests(unittest.TestCase):
    def test_response_and_transport(self):
        client = object.__new__(ptp.Z5iiPtpClient)
        client._cmd = Mock()
        for rc, status in ((0x2001, "ok"), (0x2005, "unsupported"), (0x200F, "denied_by_camera_mode"),
                           (0x2019, "observer_busy"), (0x201D, "invalid_param"), (0x2003, "no_session"),
                           (0x80004005, "transport_error")):
            with self.subTest(rc=rc):
                client._cmd.return_value = dict(ok=True, resp=hex(rc), params=[], total=4096,
                                                data_b64=base64.b64encode(vector()) if rc == 0x2001 else "!")
                result = client.read_fk_sd_diag()
                client._cmd.assert_called_with("read 0x94F0 0x464B5344")
                self.assertEqual(ptp.classify_fkb3_ptp_response(rc), status)
                self.assertEqual((result["ok"], result["status"], result["resp"]), (rc == 0x2001, status, rc))
                self.assertEqual("snapshot" in result, rc == 0x2001)
        for data in (vector()[:-1], vector() + b"x", bytes(4096), vector()[:-1] + b"x"):
            client._cmd.return_value = dict(ok=True, resp="0x2001", total=4096, data_b64=base64.b64encode(data))
            self.assertEqual(client.read_fk_sd_diag()["status"], "invalid_payload")
        client._cmd.side_effect = RuntimeError("COM HRESULT with private bridge reply")
        result = client.read_fk_sd_diag()
        self.assertEqual(result["status"], "transport_error")
        self.assertNotIn("private", json.dumps(result))

    def run_cli(self, raw, *args):
        output = io.StringIO()
        with patch.object(sys, "argv", ["companion", "sd-diag", *args]), redirect_stdout(output), \
                patch.object(ptp.Z5iiPtpClient, "__init__", return_value=None), \
                patch.object(ptp.Z5iiPtpClient, "close"), \
                patch.object(ptp.Z5iiPtpClient, "read", return_value=(0x2001, [], raw)) as read:
            ptp.main()
        read.assert_called_once_with(0x94F0, 0x464B5344)
        return output.getvalue()

    def test_cli_json(self):
        self.assertEqual(json.loads(self.run_cli(vector(), "--json"))["snapshot"]["build_tag"], TAG)
        result = json.loads(self.run_cli(vector_v2(end=44), "--json"))
        self.assertTrue(result["ok"])
        self.assertFalse(result["snapshot"]["b4"]["snapshot_consistent"])

    def test_cli_summary(self):
        self.assertIn("FKB3 v1 " + VERSION, self.run_cli(vector()))
        summary = self.run_cli(vector_v2())
        for label in ("FKB3 v2", "B4-0 CONSISTENT", "FAULT_ISOLATED", "VERIFY_FAIL",
                      "observer_gap", "native 0x80001003", "Gate last/max: 116/117 us",
                      "commits/rollbacks/pending: 105/106/1", "Last event:"):
            self.assertIn(label, summary)
        self.assertIn("INCONSISTENT (exclude from verdict)", self.run_cli(vector_v2(end=44)))

        raw_b42 = vector_v2()
        struct.pack_into("<32s24s", raw_b42, 0x34, b"FurryKON v1.4.0-sd-rw", b"b41-04593ae2")
        struct.pack_into("<II", raw_b42, 0x400 + 4 * 16 + 8, 17, (1 << 4) | (1 << 31))
        summary_b42 = self.run_cli(raw_b42)
        self.assertIn("B4-2 CONSISTENT", summary_b42)
        self.assertIn("quiet_diag=[q_efc0, unhealthy]", summary_b42)

    def test_cli_missing_bridge_exits_nonzero(self):
        output = io.StringIO()
        missing = Path("__definitely_missing_Z5iiPtpBridge__.exe")
        with patch.object(sys, "argv", ["companion", "sd-diag"]), redirect_stdout(output), \
                patch.object(ptp, "BRIDGE_EXE", missing), \
                patch.object(ptp.Z5iiPtpClient, "__init__", side_effect=FileNotFoundError("missing")):
            with self.assertRaises(SystemExit) as cm:
                ptp.main()
        self.assertEqual(cm.exception.code, 1)
        self.assertIn("build_bridge.ps1", output.getvalue())


class StudioTests(unittest.TestCase):
    def test_b4_history_and_disconnected_export(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "REC_DIR", Path(tmp)), \
                patch.object(app, "EXPORT_TRACE_DIR", Path(tmp)):
            mgr = app.StudioCameraManager(start_thread=False)
            mgr.connected = True
            cam = Mock()
            expected = []
            for end, free in ((42, 300), (44, 1)):
                raw = vector_v2(end=end)
                struct.pack_into("<Q", raw, 0x10, free)
                snap = ptp.parse_fkb3_diag(raw)
                expected.append(snap["b4"])
                mgr._sd_pending = threading.Event()
                cam.read_fk_sd_diag.return_value = dict(ok=True, status="ok", resp=0x2001, error=None, snapshot=snap)
                mgr._service_sd_diag(cam)
            mgr._close_cam(None)
            state = mgr.get_sd_diag()
            self.assertEqual(state["status"], "disconnected")
            self.assertEqual(state["pool0_min_free_bytes"], 300)
            self.assertEqual(state["snapshot"]["b4"], expected[-1])
            self.assertFalse(state["snapshot"]["b4"]["snapshot_consistent"])
            history = (Path(tmp) / "fkb3_diag_history.jsonl").read_text(encoding="utf-8")
            entries = [json.loads(line) for line in history.splitlines()]
            self.assertEqual([e["b4"] for e in entries], expected)
            report = json.loads(Path(mgr.export_sd_diag()["path"]).read_text(encoding="utf-8"))
            self.assertEqual(report["timeline"], entries)
            self.assertEqual(report["snapshot"]["b4"], expected[-1])

    def test_watermark_busy_transport_and_disconnect(self):
        with tempfile.TemporaryDirectory() as rec_tmp, patch.object(app, "REC_DIR", Path(rec_tmp)):
            mgr = app.StudioCameraManager(start_thread=False)
            self.assertEqual(mgr.poll_sd_diag()["status"], "disconnected")
            mgr.connected = mgr.lv_active = True
            mgr.device_id = "cam-A"
            cam = Mock()
            for obj, attr in ((mgr, "recording"), (mgr, "auto_sample"), (mgr.trace_rec, "active")):
                with patch.object(obj, attr, True):
                    self.assertEqual(mgr.poll_sd_diag()["status"], "capture_busy")
                    self.assertIsNone(mgr._sd_pending)
            self.assertTrue(mgr.poll_sd_diag()["pending"])
            self.assertTrue(mgr.poll_sd_diag()["pending"])
            with patch.object(mgr, "recording", True):
                mgr._service_sd_diag(cam)
            cam.read_fk_sd_diag.assert_not_called()
            for free, flags in ((300, 5), (100, 5), (0, 1), (200, 4)):
                mgr._sd_pending = threading.Event()
                cam.read_fk_sd_diag.return_value = dict(ok=True, status="ok", error=None, resp=0x2001,
                                                       snapshot=ptp.parse_fkb3_diag(vector(flags=flags, free=free)))
                mgr._service_sd_diag(cam)
            for error in (dict(ok=False, status="denied_by_camera_mode", resp=0x200F, error="0x200F"),
                          OSError("HRESULT")):
                mgr._sd_pending = threading.Event()
                cam.read_fk_sd_diag.side_effect = [error]
                mgr._service_sd_diag(cam)
            state = mgr.get_sd_diag()
            self.assertEqual(state["pool0_min_free_bytes"], 100)
            self.assertEqual(state["sample_count"], 4)
            self.assertEqual(state["snapshot"]["pool0_tail_free_bytes"], 200)
            self.assertEqual(state["status"], "transport_error")
            self.assertTrue(mgr.connected and mgr.lv_active)
            self.assertTrue(any("0x200F" in line for line in mgr.logs))
            self.assertTrue(any(TAG in line for line in mgr.logs))
            cam.close.assert_not_called()
            # Same-camera disconnect preserves collected B3 snapshot, watermark, and JSONL history
            mgr._close_cam(None)
            after_dc = mgr.get_sd_diag()
            self.assertEqual(after_dc["status"], "disconnected")
            self.assertEqual(after_dc["pool0_min_free_bytes"], 100)
            self.assertEqual(after_dc["sample_count"], 4)
            self.assertIsNotNone(after_dc["snapshot"])
            hist_lines = (Path(rec_tmp) / "fkb3_diag_history.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(hist_lines), 4)
            # Switching to a different camera device_id resets watermark and sample_count cleanly
            mgr.connected = True
            mgr.device_id = "cam-B"
            mgr._sd_pending = threading.Event()
            cam.read_fk_sd_diag.side_effect = None
            cam.read_fk_sd_diag.return_value = dict(ok=True, status="ok", error=None, resp=0x2001,
                                                   snapshot=ptp.parse_fkb3_diag(vector(flags=5, free=500)))
            mgr._service_sd_diag(cam)
            switched = mgr.get_sd_diag()
            self.assertEqual(switched["pool0_min_free_bytes"], 500)
            self.assertEqual(switched["sample_count"], 1)

    def test_camera_thread_serialization(self):
        with tempfile.TemporaryDirectory() as rec_tmp, patch.object(app, "REC_DIR", Path(rec_tmp)):
            mgr = app.StudioCameraManager(start_thread=False)
            cam = Mock()
            mgr.connected = mgr.lv_active = True
            mgr._attempt_auto_connect = Mock(return_value=cam)
            frames = threading.Event()
            owners = set()

            def frame(**kwargs):
                owners.add(threading.get_ident())
                frames.set()
                return 0x2001, bytes(1024), b"jpeg"

            def read():
                owners.add(threading.get_ident())
                return dict(ok=True, status="ok", error=None, resp=0x2001, snapshot=ptp.parse_fkb3_diag(vector()))

            cam.get_liveview_frame.side_effect = frame
            cam.read_fk_sd_diag.side_effect = read
            mgr.thread = threading.Thread(target=mgr._run, daemon=True)
            mgr.thread.start()
            try:
                self.assertTrue(frames.wait(2))
                cam.read_fk_sd_diag.assert_not_called()
                self.assertTrue(mgr.poll_sd_diag()["ok"])
                cam.read_fk_sd_diag.assert_called_once_with()
                self.assertEqual(owners, {mgr.thread.ident})
                cam.nodata.assert_not_called()
                cam.stop_liveview.assert_not_called()
            finally:
                mgr.shutdown()

    def test_http_demo_and_json_export(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "EXPORT_TRACE_DIR", Path(tmp)), \
                patch.object(app.secrets, "token_urlsafe", return_value="fixture"), \
                patch.object(app, "Z5iiPtpClient") as camera, \
                app.ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(None, Mock())) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()

            def request(path, method="GET", token="fixture", expected=200):
                conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                try:
                    conn.request(method, path, "{}" if method == "POST" else None,
                                 {"Content-Type": "application/json", "X-FPW-Token": token})
                    response = conn.getresponse()
                    self.assertEqual(response.status, expected)
                    if expected == 200:
                        return json.loads(response.read())
                finally:
                    conn.close()

            try:
                base = "/api/sd_diag"
                self.assertEqual(request(base)["sample_count"], 0)
                request(base + "/poll", "POST", "wrong", 403)
                request("/api/cmd", "POST", expected=403)
                self.assertFalse(request(base + "/export", "POST")["ok"])
                for count in range(1, 6):
                    result = request(base + "/poll", "POST")
                    self.assertEqual(result["sample_count"], count)
                self.assertEqual(result, request(base))
                self.assertTrue(result["demo"])
                self.assertEqual(result["pool0_min_free_bytes"], 45 * 1024**2)
                self.assertEqual(result["snapshot"]["state_name"], "VERIFIED_READONLY")
                self.assertEqual(result["snapshot"]["known_payload"], "V3.3C")
                self.assertEqual(result["snapshot"]["version"], 2)
                self.assertEqual(result["snapshot"]["project_version"], "FurryKON v1.4.0-sd-ro")
                self.assertEqual(result["snapshot"]["build_tag"], "b40-demo")
                b4 = result["snapshot"]["b4"]
                self.assertTrue(b4["snapshot_consistent"])
                self.assertEqual(b4["gate_state_name"], "OBSERVING")
                self.assertIn("write_disabled_build", b4["proof_flags_decoded"])
                self.assertEqual(b4["bytes_written"], 0)
                self.assertEqual(b4["live_754_crc32"], b4["rom_crc32"])
                self.assertEqual(b4["candidate_crc32"], result["snapshot"]["verified_crc32"])
                self.assertTrue(result["snapshot"]["ring"])
                path = Path(request(base + "/export", "POST")["path"])
                self.assertEqual(path.parent, Path(tmp).resolve())
                self.assertTrue(path.match("fkb3_diag_*.json"))
                report = path.read_text(encoding="utf-8")
                self.assertEqual(json.loads(report), result)
                self.assertNotIn("data_b64", report)
                self.assertNotIn('"raw"', report)
                camera.assert_not_called()
            finally:
                server.shutdown()
                worker.join(2)
