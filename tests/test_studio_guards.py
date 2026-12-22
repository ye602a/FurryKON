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
