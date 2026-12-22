#!/usr/bin/env python3
"""FurryKON Companion — Nikon Z5II (C 1.20) USB PTP Controller (Zero-Driver-Swap via Windows WPD).

Live-verified on Nikon Z5II C 1.20 (VID:PID 04B0:0456, stock Windows WPD driver):
  - Photo/Video Subject Detection read/write: 0x0001D005 / 0x0001D006 (6 = Furry / Airplanes slot)
  - Extended LiveView streaming (~88 FPS throughput): 0x9201 / 0x9428 (1024B header + JPEG) / 0x9202
  - Sensor-space (6048x4032) AF-box positioning: 0x9205 ChangeAfArea + 0x90C1 AfDrive + 0x9206 CancelAf
  - Extended AF properties: 0x0001D014 (NoSubject AF), 0x0001D03E (MF SubjectDet), 0x0001D046/47 (WideAF C1/C2)
"""
from __future__ import annotations

import argparse
import base64
import json
import pathlib
import struct
import subprocess
import time

BRIDGE_EXE = pathlib.Path(__file__).resolve().parent / "bridge" / "Z5iiPtpBridge.exe"

SUBJECT_MODES = {
    0: "off",
    1: "auto",
    2: "people",
    3: "animal",
    4: "vehicle",
    5: "birds",
    6: "furry",
}
SUBJECT_NAME_TO_ID = {v: k for k, v in SUBJECT_MODES.items()}
SUBJECT_NAME_TO_ID.update({"airplanes": 6, "plane": 6, "fursuit": 6, "fursuitaf": 6})


class Z5iiPtpClient:
    @staticmethod
    def list_devices(bridge_exe: pathlib.Path = BRIDGE_EXE) -> list[dict]:
        res = subprocess.run(
            [str(bridge_exe), "list"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if not res.stdout.strip():
            raise RuntimeError(f"Bridge list failed: {res.stderr.strip()}")
        data = json.loads(res.stdout.splitlines()[0])
        if not data.get("ok"):
            raise RuntimeError(f"Bridge list failed: {data}")
        return list(data.get("devices", []))

    def __init__(self, bridge_exe: pathlib.Path = BRIDGE_EXE, device_filter: str | None = None) -> None:
        argv = [str(bridge_exe)]
        if device_filter:
            enc = base64.b64encode(device_filter.encode("utf-8")).decode("ascii")
            argv.extend(["--device-b64", enc])
        argv.append("serve")
        self.proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        hello_line = self.proc.stdout.readline()  # type: ignore[union-attr]
        if not hello_line:
            err = self.proc.stderr.read() if self.proc.stderr else ""
            raise RuntimeError(f"Bridge failed to start: {err}")
        self.hello = json.loads(hello_line)
        if not self.hello.get("ok"):
            raise RuntimeError(f"Bridge open failed: {self.hello}")

        if self.hello.get("bridge_protocol") != 3:
            self.close()
            raise RuntimeError("Outdated PTP bridge. Rebuild with studio/bridge/build_bridge.ps1.")
        if "vid_04b0" not in self.hello.get("device_id", "").lower():
            self.close()
            raise RuntimeError("Bridge device is not a Nikon camera (VID_04B0)")

    def _cmd(self, line: str) -> dict:
        if self.proc.stdin is None or self.proc.stdout is None:
            raise RuntimeError("Bridge pipes are not available")
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()
        resp = self.proc.stdout.readline()
        if not resp:
            raise RuntimeError("Bridge closed unexpectedly")
        result = json.loads(resp)
        if not result.get("ok"):
            raise RuntimeError(f"Bridge command failed: {result}")
        return result

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.write("quit\n")
                self.proc.stdin.flush()
            self.proc.wait(timeout=3)
        except Exception:
            self.proc.kill()

    def __enter__(self) -> "Z5iiPtpClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def opcodes(self) -> list[int]:
        r = self._cmd("opcodes")
        return [int(x, 16) for x in r["opcodes"]]

    def nodata(self, opcode: int, *params: int) -> tuple[int, list[int]]:
        pstr = " ".join(f"0x{p:X}" for p in params)
        r = self._cmd(f"nodata 0x{opcode:04X} {pstr}".strip())
        return int(r["resp"], 16), [int(x, 16) for x in r["params"]]

    def read(self, opcode: int, *params: int, out_file: pathlib.Path | None = None) -> tuple[int, list[int], bytes]:
        pstr = " ".join(f"0x{p:X}" for p in params)
        extra = ""
        if out_file is not None:
            encoded = base64.b64encode(str(out_file.resolve()).encode("utf-8")).decode("ascii")
            extra = f" --out-b64 {encoded}"
        r = self._cmd(f"read 0x{opcode:04X} {pstr}{extra}".strip())
        data = b"" if out_file is not None else base64.b64decode(r["data_b64"])
        return int(r["resp"], 16), [int(x, 16) for x in r["params"]], data

    def write(self, opcode: int, payload: bytes, *params: int) -> tuple[int, list[int]]:
        pstr = " ".join(f"0x{p:X}" for p in params)
        r = self._cmd(f"write 0x{opcode:04X} {payload.hex()} {pstr}".strip())
        return int(r["resp"], 16), [int(x, 16) for x in r["params"]]

    def get_prop_ex_desc(self, prop_id: int) -> dict:
        rc, _, data = self.read(0x943A, prop_id)
        if rc != 0x2001 or len(data) < 7:
            return {"ok": False, "resp": hex(rc), "raw_hex": data.hex()}
        pid, dtype, getset = struct.unpack_from("<IHB", data, 0)
        info = {"ok": True, "prop": hex(pid), "dtype": hex(dtype), "writable": bool(getset & 1), "raw_len": len(data)}
        if dtype == 0x0002 and len(data) >= 10:
            factory, current, form = struct.unpack_from("<BBB", data, 7)
            info.update({"factory": factory, "current": current, "form": form})
            if form == 2 and len(data) >= 12:
                cnt = struct.unpack_from("<H", data, 10)[0]
                info["enum"] = list(data[12 : 12 + cnt])
        return info

    def get_prop_ex_u8(self, prop_id: int) -> int:
        rc, _, data = self.read(0x943B, prop_id)
        if rc != 0x2001 or len(data) < 1:
            raise RuntimeError(f"GetDevicePropValueEx({prop_id:#x}) failed: resp={rc:#x}")
        return data[0]

    def set_prop_ex_u8(self, prop_id: int, val: int) -> int:
        rc, _ = self.write(0x943C, bytes([val & 0xFF]), prop_id)
        return rc

    def device_ready(self, timeout_s: float = 3.0) -> bool:
        t0 = time.time()
        while time.time() - t0 < timeout_s:
            rc, _ = self.nodata(0x90C8)
            if rc == 0x2001:
                return True
            time.sleep(0.05)
        return False

    def start_liveview(self) -> int:
        rc, _ = self.nodata(0x9201)
        if rc == 0x2001:
            self.device_ready(3.0)
        return rc

    def stop_liveview(self) -> int:
        rc, _ = self.nodata(0x9202)
        if rc == 0x2001:
            self.device_ready(2.0)
        return rc

    def get_liveview_frame(self, prefer_ex: bool = True) -> tuple[int, bytes, bytes]:
        op = 0x9428 if prefer_ex else 0x9203
        rc, _, data = self.read(op)
        if rc != 0x2001 and prefer_ex:
            rc, _, data = self.read(0x9203)
        if rc != 0x2001 or not data:
            return rc, b"", b""
        soi = data.find(b"\xFF\xD8\xFF")
        if soi == -1:
            return rc, data, b""
        return rc, data[:soi], data[soi:]

    def change_af_area(self, x_sensor: int, y_sensor: int) -> int:
        rc, _ = self.nodata(0x9205, int(x_sensor), int(y_sensor))
        return rc

    def af_drive(self) -> int:
        rc, _ = self.nodata(0x90C1)
        return rc

    def cancel_af(self) -> int:
        rc, _ = self.nodata(0x9206)
        return rc


def parse_z5ii_lv_ex_header(hdr: bytes) -> dict:
    """Decode live-verified Nikon Z5II 0x9428 (1024 B) GetLiveViewImageEx header."""
    if len(hdr) < 0x38:
        return {"header_bytes": len(hdr)}
    ver_maj, ver_min = struct.unpack_from(">2H", hdr, 0x00)
    hdr_len, jpg_len = struct.unpack_from(">2I", hdr, 0x08)
    sensor_w, sensor_h = struct.unpack_from(">2H", hdr, 0x10)
    lv_w, lv_h = struct.unpack_from(">2H", hdr, 0x14)
    disp_cx, disp_cy = struct.unpack_from(">2H", hdr, 0x18)
    jpg_w, jpg_h = struct.unpack_from(">2H", hdr, 0x1C)
    count, selected_idx = hdr[0x2C], hdr[0x2D]
    avail = min(len(hdr), hdr_len if hdr_len >= 0x38 else len(hdr))
    max_slots = min(96, max(0, (avail - 0x30) // 8))
    # Read slot zero even on older headers without a reported count.
    slots = []
    for k in range(max(1, min(count, max_slots))):
        w, h, cx, cy = struct.unpack_from(">4H", hdr, 0x30 + 8 * k)
        slots.append([cx, cy, w, h])
    # Index the wire order before removing empty slots.
    boxes = [box for box in slots if box[2] and box[3]]
    selected = slots[selected_idx] if selected_idx < min(count, len(slots)) else None
    selected_valid = bool(selected and selected[2] and selected[3])
    primary = selected if selected_valid else (boxes[0] if boxes else [0, 0, 0, 0])
    cx, cy, w, h = primary
    center = None
    if sensor_w and sensor_h and w and h:
        center = [round(cx / sensor_w, 4), round(cy / sensor_h, 4)]
    return {
        "version": [ver_maj, ver_min],
        "header_bytes": hdr_len,
        "jpeg_bytes": jpg_len,
        "sensor_wh": [sensor_w, sensor_h],
        "lv_area_wh": [lv_w, lv_h],
        "disp_center_xy": [disp_cx, disp_cy],
        "jpeg_wh": [jpg_w, jpg_h],
        "af_box_sensor_xywh": primary,
        "af_center_norm": center,
        "af_slot0_sensor_xywh": slots[0],
        "af_box_count": count,
        "af_selected_idx": selected_idx,
        "af_selected_idx_valid": selected_valid,
        "af_boxes_sensor_xywh": boxes if count else [],
        "lv_af_flags_29_2e": hdr[0x29:0x2F].hex(),
    }


def draw_af_overlay(jpg_bytes: bytes, meta: dict, out_path: pathlib.Path) -> None:
    import io
    from PIL import Image, ImageDraw

    im = Image.open(io.BytesIO(jpg_bytes)).convert("RGB")
    sw, sh = meta.get("sensor_wh", [6048, 4032])
    cx, cy, bw, bh = meta.get("af_box_sensor_xywh", [0, 0, 0, 0])
    if sw > 0 and sh > 0 and bw > 0 and bh > 0:
        jw, jh = im.size
        sx, sy = jw / sw, jh / sh
        x0 = (cx - bw / 2) * sx
        y0 = (cy - bh / 2) * sy
        x1 = (cx + bw / 2) * sx
        y1 = (cy + bh / 2) * sy
        d = ImageDraw.Draw(im)
        d.rectangle([x0, y0, x1, y1], outline=(0, 255, 160), width=2)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, quality=92)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Read Z5II connection and Subject Detection / Extended AF states")

    p_sub = sub.add_parser("subject", help="Get or set Photo/Video subject detection mode")
    p_sub.add_argument("--video", action="store_true")
    p_sub.add_argument("--set", type=str, default=None, help="0..6 or off|auto|people|animal|vehicle|birds|furry")

    p_af = sub.add_parser("af-move", help="Move AF box in LiveView (normalized 0..1 or sensor px 6048x4032)")
    p_af.add_argument("x", type=float)
    p_af.add_argument("y", type=float)
    p_af.add_argument("--drive", action="store_true", help="Also trigger 0x90C1 AF Drive after moving")

    p_snap = sub.add_parser("snapshot-lv", help="Capture a LiveView JPEG frame (+ optional AF box overlay)")
    p_snap.add_argument("--out", type=pathlib.Path, required=True)
    p_snap.add_argument("--draw-af", action="store_true")

    p_bench = sub.add_parser("benchmark", help="Measure LiveView streaming FPS via 0x9428")
    p_bench.add_argument("--frames", type=int, default=30)

    args = ap.parse_args()

    with Z5iiPtpClient() as cam:
        if args.cmd == "status":
            p_sub_val = cam.get_prop_ex_u8(0x0001D005)
            v_sub_val = cam.get_prop_ex_u8(0x0001D006)
            no_sub = cam.get_prop_ex_u8(0x0001D014)
            mf_sub = cam.get_prop_ex_u8(0x0001D03E)
            ops = cam.opcodes()
            out = {
                "device": cam.hello,
                "vendor_opcode_count": len(ops),
                "photo_subject_detection": {"id": p_sub_val, "name": SUBJECT_MODES.get(p_sub_val, "unknown")},
                "video_subject_detection": {"id": v_sub_val, "name": SUBJECT_MODES.get(v_sub_val, "unknown")},
                "no_subject_af_behavior": no_sub,
                "photo_mf_subject_detection": mf_sub,
            }
            print(json.dumps(out, indent=2, ensure_ascii=False))

        elif args.cmd == "subject":
            prop = 0x0001D006 if args.video else 0x0001D005
            if args.set is not None:
                val = int(args.set) if args.set.isdigit() else SUBJECT_NAME_TO_ID[args.set.lower()]
                rc = cam.set_prop_ex_u8(prop, val)
                cur = cam.get_prop_ex_u8(prop)
                print(json.dumps({"prop": hex(prop), "set": val, "resp": hex(rc), "readback": cur, "name": SUBJECT_MODES.get(cur)}, ensure_ascii=False))
            else:
                cur = cam.get_prop_ex_u8(prop)
                print(json.dumps({"prop": hex(prop), "current": cur, "name": SUBJECT_MODES.get(cur)}, ensure_ascii=False))

        elif args.cmd == "af-move":
            rc = cam.start_liveview()
            if rc != 0x2001:
                raise RuntimeError(f"StartLiveView failed: {rc:#x}")
            try:
                time.sleep(0.15)
                _, h0, _ = cam.get_liveview_frame(True)
                m0 = parse_z5ii_lv_ex_header(h0)
                sw, sh = m0.get("sensor_wh", [6048, 4032])
                tx = round(args.x * sw) if 0.0 <= args.x <= 1.0 and 0.0 <= args.y <= 1.0 else round(args.x)
                ty = round(args.y * sh) if 0.0 <= args.x <= 1.0 and 0.0 <= args.y <= 1.0 else round(args.y)
                rc_mv = cam.change_af_area(tx, ty)
                rc_dr = None
                if args.drive and rc_mv == 0x2001:
                    rc_dr = cam.af_drive()
                    cam.device_ready(2.0)
                time.sleep(0.12)
                _, h1, _ = cam.get_liveview_frame(True)
                m1 = parse_z5ii_lv_ex_header(h1)
                print(json.dumps({"target_sensor_xy": [tx, ty], "move_resp": hex(rc_mv), "drive_resp": hex(rc_dr) if rc_dr is not None else None, "liveview_meta": m1}, indent=2, ensure_ascii=False))
            finally:
                cam.stop_liveview()

        elif args.cmd == "snapshot-lv":
            rc = cam.start_liveview()
            if rc != 0x2001:
                raise RuntimeError(f"StartLiveView failed: {rc:#x}")
            try:
                time.sleep(0.2)
                _, hdr, jpg = cam.get_liveview_frame(True)
                meta = parse_z5ii_lv_ex_header(hdr)
                if args.draw_af and jpg:
                    draw_af_overlay(jpg, meta, args.out)
                elif jpg:
                    args.out.parent.mkdir(parents=True, exist_ok=True)
                    args.out.write_bytes(jpg)
                print(json.dumps({"saved": str(args.out), "jpeg_bytes": len(jpg), "meta": meta}, indent=2, ensure_ascii=False))
            finally:
                cam.stop_liveview()

        elif args.cmd == "benchmark":
            rc = cam.start_liveview()
            if rc != 0x2001:
                raise RuntimeError(f"StartLiveView failed: {rc:#x}")
            try:
                time.sleep(0.15)
                t0 = time.perf_counter()
                ok = 0
                total_b = 0
                for _ in range(args.frames):
                    rc_f, _, jpg = cam.get_liveview_frame(True)
                    if rc_f == 0x2001 and jpg:
                        ok += 1
                        total_b += len(jpg)
                dt = time.perf_counter() - t0
                print(json.dumps({"frames_ok": ok, "requested": args.frames, "elapsed_s": round(dt, 3), "fps": round(ok / dt, 1), "avg_jpeg_bytes": round(total_b / ok) if ok else 0}, indent=2))
            finally:
                cam.stop_liveview()


if __name__ == "__main__":
    main()
