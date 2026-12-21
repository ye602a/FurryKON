#!/usr/bin/env python3
"""FurryKON × FPW Studio — High-FPS Local Server + Standalone Edge App Window for Nikon Z5II (C 1.20)."""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import pathlib
import queue
import shutil
import secrets
from urllib.parse import parse_qs, urlsplit
import struct
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image, ImageDraw

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
ROOT = SCRIPTS_DIR.parent
HTML_PATH = SCRIPTS_DIR / "fpw_studio_ui.html"
BADGE_PATH = SCRIPTS_DIR / "assets" / "fursona_badge.jpg"
CAP_DIR = SCRIPTS_DIR / "captures"
REC_DIR = SCRIPTS_DIR / "recordings"
EXPORT_TRACE_DIR = pathlib.Path(os.environ.get("FURRYKON_EXPORT_DIR", str(SCRIPTS_DIR / "exports")))

JUMP_THRESHOLD_384_PX = 18.0  # >=18 px jump in 384x256 space (~283 px on 6048 sensor) flags L/R eye jump

sys.path.insert(0, str(SCRIPTS_DIR))
from z5ii_ptp_companion import SUBJECT_MODES, Z5iiPtpClient, parse_z5ii_lv_ex_header


def fmt_shutter(raw_100us: int | None) -> str:
    if not raw_100us:
        return "--"
    if raw_100us == 0xFFFFFFFF:
        return "Bulb"
    sec = raw_100us / 10000.0
    if sec >= 0.4:
        return f"{sec:.1f}s"
    return f"1/{max(1, round(1.0 / sec))}s"


def fmt_fnumber(raw_cent: int | None) -> str:
    if not raw_cent:
        return "--"
    return f"f/{raw_cent / 100.0:.1f}"


class AfTraceRecorder:
    """High-FPS LiveView + 384x256 AF-box trajectory recorder for AF telemetry analysis and model evaluation."""

    def __init__(self) -> None:
        self.active = False
        self.session_id = ""
        self.tag = "general"
        self.session_dir: pathlib.Path | None = None
        self.frames_dir: pathlib.Path | None = None
        self._jsonl_fh = None
        self._write_q: queue.Queue = queue.Queue(maxsize=256)
        self._writer_thread: threading.Thread | None = None

        self.t0 = 0.0
        self.frame_idx = 0
        self.locked_frames = 0
        self.drop_events = 0
        self.jump_events = 0
        self.large_box_frames = 0
        self.edge_frames = 0
        self.max_jump_384 = 0.0
        self._prev_has_box = False
        self._prev_384: tuple[float, float, float, float] | None = None
        self._prev_jpg: bytes = b""
        self._prev_hdr_extra: str = ""
        self._notable_events: list[dict] = []
        self.last_completed_dir: pathlib.Path | None = None
        self.last_summary: dict | None = None

    def start(self, tag: str = "general") -> str:
        if self.active:
            self.stop()
        clean_tag = "".join(c for c in (tag or "general") if c.isalnum() or c in ("-", "_"))[:24] or "general"
        stamp = time.strftime("%Y%m%d_%H%M%S")
        self.session_id = f"rec_{stamp}_{clean_tag}"
        self.tag = clean_tag
        self.session_dir = REC_DIR / self.session_id
        self.frames_dir = self.session_dir / "frames"
        self.frames_dir.mkdir(parents=True, exist_ok=True)
        self._jsonl_fh = open(self.session_dir / "af_trace.jsonl", "w", encoding="utf-8", buffering=65536)

        self.t0 = time.monotonic()
        self.frame_idx = 0
        self.locked_frames = 0
        self.drop_events = 0
        self.jump_events = 0
        self.large_box_frames = 0
        self.edge_frames = 0
        self.max_jump_384 = 0.0
        self._prev_has_box = False
        self._prev_384 = None
        self._prev_jpg = b""
        self._prev_hdr_extra = ""
        self._notable_events = []
        self._write_q = queue.Queue(maxsize=256)
        self.active = True

        self._writer_thread = threading.Thread(target=self._writer_loop, daemon=True)
        self._writer_thread.start()
        return self.session_id

    def _writer_loop(self) -> None:
        while True:
            item = self._write_q.get()
            if item is None:
                break
            frame_path, jpg_bytes, json_line = item
            try:
                frame_path.write_bytes(jpg_bytes)
                if self._jsonl_fh is not None:
                    self._jsonl_fh.write(json_line + "\n")
            except Exception:
                pass

    def record_frame(self, jpg: bytes, hdr: bytes, meta: dict, tel: dict) -> dict:
        """Analyze frame metrics immediately; offload raw JPEG + JSONL write to background writer."""
        sw, sh = meta.get("sensor_wh", [6048, 4032])
        cx, cy, bw, bh = meta.get("af_box_sensor_xywh", [0, 0, 0, 0])
        has_box = bool(sw > 0 and sh > 0 and bw > 0 and bh > 0)

        nx = round(cx / sw, 5) if has_box else None
        ny = round(cy / sh, 5) if has_box else None
        x384 = round(cx / sw * 384.0, 2) if has_box else 0.0
        y384 = round(cy / sh * 256.0, 2) if has_box else 0.0
        w384 = round(bw / sw * 384.0, 2) if has_box else 0.0
        h384 = round(bh / sh * 256.0, 2) if has_box else 0.0

        dx384 = 0.0
        dy384 = 0.0
        dist384 = 0.0
        is_jump = False
        is_drop = False
        is_large = bool(has_box and (bw / sw >= 0.25 or bh / sh >= 0.25))
        is_edge = bool(has_box and (nx is not None and (nx <= 0.15 or nx >= 0.85)))

        if has_box:
            self.locked_frames += 1
            if is_large:
                self.large_box_frames += 1
            if is_edge:
                self.edge_frames += 1
            if self._prev_has_box and self._prev_384 is not None:
                dx384 = round(x384 - self._prev_384[0], 2)
                dy384 = round(y384 - self._prev_384[1], 2)
                dist384 = round(math.hypot(dx384, dy384), 2)
                if dist384 > self.max_jump_384:
                    self.max_jump_384 = dist384
                if dist384 >= JUMP_THRESHOLD_384_PX:
                    is_jump = True
                    self.jump_events += 1
        elif self._prev_has_box:
            is_drop = True
            self.drop_events += 1

        idx = self.frame_idx
        self.frame_idx += 1
        t_rel = round(time.monotonic() - self.t0, 4)
        rel_frame = f"frames/f_{idx:06d}.jpg"

        # Compact dump of non-zero bytes in 0x9428 header region [0x38..0x100] only when changed
        hdr_extra = ""
        if len(hdr) >= 0x40:
            tail = hdr[0x38:min(len(hdr), 0x100)]
            if any(tail):
                cur_hex = tail.hex()
                if cur_hex != self._prev_hdr_extra:
                    self._prev_hdr_extra = cur_hex
                    hdr_extra = cur_hex

        rec = {
            "idx": idx,
            "t_rel_s": t_rel,
            "ts_unix": round(time.time(), 4),
            "frame_file": rel_frame,
            "has_box": has_box,
            "sensor_wh": [sw, sh],
            "af_box_sensor_xywh": [cx, cy, bw, bh],
            "af_box_384_xywh": [x384, y384, w384, h384] if has_box else None,
            "dx_384": dx384,
            "dy_384": dy384,
            "dist_384": dist384,
            "is_jump": is_jump,
            "is_drop": is_drop,
            "is_large_box": is_large,
            "is_edge_zone": is_edge,
            "telemetry": tel,
        }
        if hdr_extra:
            rec["lv_hdr_0x38_0x100_hex"] = hdr_extra

        if (is_jump or is_drop) and len(self._notable_events) < 24:
            self._notable_events.append({
                "idx": idx,
                "t_rel_s": t_rel,
                "kind": "jump" if is_jump else "drop",
                "dist_384": dist384,
                "prev_384": list(self._prev_384) if self._prev_384 else None,
                "curr_384": [x384, y384, w384, h384] if has_box else None,
                "frame_file": rel_frame,
            })

        if self.frames_dir is not None:
            try:
                self._write_q.put_nowait((self.frames_dir / f"f_{idx:06d}.jpg", jpg, json.dumps(rec, ensure_ascii=False)))
            except queue.Full:
                pass

        self._prev_has_box = has_box
        self._prev_384 = (x384, y384, w384, h384) if has_box else None
        self._prev_jpg = jpg
        return {
            "has_box": has_box,
            "nx": nx,
            "ny": ny,
            "w384": w384,
            "h384": h384,
            "dist384": dist384,
            "is_jump": is_jump,
            "is_drop": is_drop,
        }

    def stop(self) -> dict | None:
        if not self.active:
            return self.last_summary
        self.active = False
        duration_s = max(0.001, round(time.monotonic() - self.t0, 3))
        if self._writer_thread is not None:
            self._write_q.put(None)
            self._writer_thread.join(timeout=5.0)
            self._writer_thread = None
        if self._jsonl_fh is not None:
            try:
                self._jsonl_fh.flush()
                self._jsonl_fh.close()
            except Exception:
                pass
            self._jsonl_fh = None

        sdir = self.session_dir
        if sdir is None:
            return None

        # Render up to 10 annotated jump/drop preview frames for fast human & training-side inspection
        prev_dir = sdir / "preview_events"
        rendered_previews: list[str] = []
        top_events = sorted(
            self._notable_events,
            key=lambda e: (0 if e["kind"] == "jump" else 1, -e["dist_384"]),
        )[:10]
        if top_events:
            prev_dir.mkdir(parents=True, exist_ok=True)
            for ev in top_events:
                src = sdir / ev["frame_file"]
                if not src.exists():
                    continue
                try:
                    im = Image.open(src).convert("RGB")
                    jw, jh = im.size
                    draw = ImageDraw.Draw(im)
                    if ev["prev_384"]:
                        px, py, pw, ph = ev["prev_384"]
                        p0 = ((px - pw / 2) / 384 * jw, (py - ph / 2) / 256 * jh)
                        p1 = ((px + pw / 2) / 384 * jw, (py + ph / 2) / 256 * jh)
                        draw.rectangle([p0[0], p0[1], p1[0], p1[1]], outline=(229, 169, 76), width=2)
                    if ev["curr_384"]:
                        cx, cy, cw, ch = ev["curr_384"]
                        c0 = ((cx - cw / 2) / 384 * jw, (cy - ch / 2) / 256 * jh)
                        c1 = ((cx + cw / 2) / 384 * jw, (cy + ch / 2) / 256 * jh)
                        draw.rectangle([c0[0], c0[1], c1[0], c1[1]], outline=(224, 68, 38), width=2)
                        if ev["prev_384"]:
                            draw.line(
                                [(ev["prev_384"][0] / 384 * jw, ev["prev_384"][1] / 256 * jh), (cx / 384 * jw, cy / 256 * jh)],
                                fill=(224, 68, 38),
                                width=2,
                            )
                    label = f"{ev['kind'].upper()} f#{ev['idx']} t={ev['t_rel_s']:.2f}s dist384={ev['dist_384']:.1f}px"
                    draw.rectangle([6, 6, 330, 26], fill=(14, 14, 16))
                    draw.text((12, 10), label, fill=(244, 242, 237))
                    out_name = f"{ev['kind']}_f{ev['idx']:06d}.jpg"
                    im.save(prev_dir / out_name, quality=90)
                    rendered_previews.append(f"preview_events/{out_name}")
                except Exception:
                    pass

        summary = {
            "session_id": self.session_id,
            "tag": self.tag,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "duration_s": duration_s,
            "total_frames": self.frame_idx,
            "avg_fps": round(self.frame_idx / duration_s, 2),
            "locked_frames": self.locked_frames,
            "lock_rate_pct": round(100.0 * self.locked_frames / max(1, self.frame_idx), 1),
            "jump_threshold_384_px": JUMP_THRESHOLD_384_PX,
            "jump_events": self.jump_events,
            "jump_rate_per_min": round(self.jump_events / (duration_s / 60.0), 1),
            "max_jump_384_px": round(self.max_jump_384, 2),
            "drop_events": self.drop_events,
            "large_box_frames_ge25pct": self.large_box_frames,
            "edge_zone_frames_15pct": self.edge_frames,
            "notable_events": top_events,
            "preview_files": rendered_previews,
            "session_dir": str(sdir),
        }
        (sdir / "session_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        self.last_completed_dir = sdir
        self.last_summary = summary
        return summary

    def export_trace_bundle(self) -> tuple[bool, str]:
        target_src = self.last_completed_dir
        if target_src is None or not target_src.exists():
            # Fallback to newest completed recording on disk
            if REC_DIR.exists():
                cands = sorted([p for p in REC_DIR.iterdir() if p.is_dir() and (p / "session_summary.json").exists()])
                if cands:
                    target_src = cands[-1]
        if target_src is None or not target_src.exists():
            return False, "暂无已完成的 AF 轨迹录制会话"
        dst = EXPORT_TRACE_DIR / target_src.name
        dst.mkdir(parents=True, exist_ok=True)
        # Copy summary, trace jsonl, preview events, and up to 80 evenly-spaced raw frames for model training
        for fn in ("session_summary.json", "af_trace.jsonl"):
            src_f = target_src / fn
            if src_f.exists():
                shutil.copy2(src_f, dst / fn)
        prev_src = target_src / "preview_events"
        if prev_src.exists():
            shutil.copytree(prev_src, dst / "preview_events", dirs_exist_ok=True)
        frames_src = target_src / "frames"
        if frames_src.exists():
            all_frames = sorted(frames_src.glob("f_*.jpg"))
            dst_frames = dst / "key_frames"
            dst_frames.mkdir(parents=True, exist_ok=True)
            step = max(1, len(all_frames) // 80)
            chosen = set(all_frames[::step])
            # Always include jump/drop frames + their immediate predecessor
            summary_path = target_src / "session_summary.json"
            if summary_path.exists():
                try:
                    summ = json.loads(summary_path.read_text(encoding="utf-8"))
                    for ev in summ.get("notable_events", []):
                        idx = int(ev.get("idx", -1))
                        for k in (idx - 1, idx):
                            if k >= 0:
                                fp = frames_src / f"f_{k:06d}.jpg"
                                if fp.exists():
                                    chosen.add(fp)
                except Exception:
                    pass
            for fp in sorted(chosen):
                shutil.copy2(fp, dst_frames / fp.name)
        return True, f"已同步至 exports/{target_src.name}"

    def status_dict(self) -> dict:
        return {
            "active": self.active,
            "session_id": self.session_id,
            "tag": self.tag,
            "frames": self.frame_idx,
            "locked_frames": self.locked_frames,
            "jump_events": self.jump_events,
            "drop_events": self.drop_events,
            "max_jump_384": round(self.max_jump_384, 1),
            "duration_s": round(time.monotonic() - self.t0, 1) if self.active else (self.last_summary["duration_s"] if self.last_summary else 0.0),
            "last_summary": self.last_summary,
        }


class StudioCameraManager:
    """Single-owner background thread for Nikon WPD PTP session (Z5II / Z8 / Z9 / Zf / Z6III / etc.) + MJPEG frame buffer."""

    def __init__(self, device_filter: str | None = None) -> None:
        self.device_filter = device_filter
        self.lock = threading.Lock()
        self.frame_cond = threading.Condition(self.lock)
        self.cmd_q: queue.Queue = queue.Queue()
        self.stop_evt = threading.Event()

        self.connected = False
        self.device_name = ""
        self.usb_pid = ""
        self.last_error = ""
        self.lv_active = False
        self.recording = False
        self.auto_sample = False
        self.sample_count = 0
        self.last_sample_ts = 0.0

        self.frame_seq = 0
        self.last_jpg = b""
        self.lv_meta: dict = {}
        self.fps = 0.0

        self.battery: int | None = None
        self.fnumber: int | None = None
        self.shutter: int | None = None
        self.iso: int | None = None
        self.photo_subject: int | None = None
        self.video_subject: int | None = None
        self.af_area_mode: int | None = None
        self.focus_mode: int | None = None
        self.logs: list[str] = []

        self.trace_rec = AfTraceRecorder()
        self.af_trail: deque = deque(maxlen=28)
        self.live_box_384: list[float] | None = None
        self._last_live_384: tuple[float, float] | None = None

        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def log(self, msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        with self.lock:
            self.logs.append(line)
            if len(self.logs) > 80:
                self.logs = self.logs[-80:]

    def _read_u8(self, cam: Z5iiPtpClient, pid: int) -> int | None:
        rc, _, d = cam.read(0x943B, pid)
        return d[0] if rc == 0x2001 and len(d) >= 1 else None

    def _read_u16(self, cam: Z5iiPtpClient, pid: int) -> int | None:
        rc, _, d = cam.read(0x943B, pid)
        return struct.unpack_from("<H", d, 0)[0] if rc == 0x2001 and len(d) >= 2 else None

    def _read_u32(self, cam: Z5iiPtpClient, pid: int) -> int | None:
        rc, _, d = cam.read(0x943B, pid)
        return struct.unpack_from("<I", d, 0)[0] if rc == 0x2001 and len(d) >= 4 else None

    def _poll_telemetry(self, cam: Z5iiPtpClient) -> None:
        bat = self._read_u8(cam, 0x5001)
        fn = self._read_u16(cam, 0x5007)
        sh = self._read_u32(cam, 0x500D)
        iso = self._read_u16(cam, 0x500F)
        ps = self._read_u8(cam, 0x0001D005)
        vs = self._read_u8(cam, 0x0001D006)
        afm = self._read_u16(cam, 0xD05D)
        fm = self._read_u8(cam, 0xD061)
        with self.lock:
            self.battery = bat
            self.fnumber = fn
            self.shutter = sh
            self.iso = iso
            self.photo_subject = ps
            self.video_subject = vs
            self.af_area_mode = afm
            self.focus_mode = fm

    def _save_snapshot(self, silent: bool = False) -> str | None:
        with self.lock:
            jpg = self.last_jpg
            meta = dict(self.lv_meta)
            tel = self._snapshot_telemetry_unlocked()
        if not jpg:
            if not silent:
                self.log("暂无 LiveView 帧可采样")
            return None
        CAP_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{int((time.time() % 1) * 1000):03d}"
        raw_p = CAP_DIR / f"z5ii_{stamp}_raw.jpg"
        af_p = CAP_DIR / f"z5ii_{stamp}_af.jpg"
        js_p = CAP_DIR / f"z5ii_{stamp}.json"
        raw_p.write_bytes(jpg)

        im = Image.open(io.BytesIO(jpg)).convert("RGB")
        sw, sh = meta.get("sensor_wh", [6048, 4032])
        cx, cy, bw, bh = meta.get("af_box_sensor_xywh", [0, 0, 0, 0])
        if sw > 0 and sh > 0 and bw > 0 and bh > 0:
            jw, jh = im.size
            x0, y0 = (cx - bw / 2) / sw * jw, (cy - bh / 2) / sh * jh
            x1, y1 = (cx + bw / 2) / sw * jw, (cy + bh / 2) / sh * jh
            ImageDraw.Draw(im).rectangle([x0, y0, x1, y1], outline=(76, 201, 132), width=2)
        im.save(af_p, quality=92)
        js_p.write_text(json.dumps({"timestamp": stamp, "meta": meta, "telemetry": tel}, indent=2, ensure_ascii=False), encoding="utf-8")
        with self.lock:
            self.sample_count += 1
        if not silent:
            self.log(f"已采样保存: {af_p.name}")
        return af_p.name

    def _snapshot_telemetry_unlocked(self) -> dict:
        return {
            "battery": self.battery,
            "fnumber": self.fnumber,
            "fnumber_str": fmt_fnumber(self.fnumber),
            "shutter": self.shutter,
            "shutter_str": fmt_shutter(self.shutter),
            "iso": self.iso,
            "photo_subject": self.photo_subject,
            "video_subject": self.video_subject,
            "af_area_mode": self.af_area_mode,
            "focus_mode": self.focus_mode,
        }

    def get_state(self) -> dict:
        with self.lock:
            st = {
                "connected": self.connected,
                "device_name": self.device_name,
                "usb_pid": self.usb_pid,
                "last_error": self.last_error,
                "lv_active": self.lv_active,
                "recording": self.recording,
                "auto_sample": self.auto_sample,
                "sample_count": self.sample_count,
                "fps": round(self.fps, 1),
                "lv_meta": self.lv_meta,
                "af_trail": list(self.af_trail),
                "live_box_384": self.live_box_384,
                "af_trace": self.trace_rec.status_dict(),
                "logs": list(self.logs[-30:]),
            }
            st.update(self._snapshot_telemetry_unlocked())
            return st

    def enqueue(self, action: str, payload: dict) -> dict:
        if action == "save_snapshot":
            fn = self._save_snapshot(silent=False)
            return {"ok": True, "toast": f"已保存 {fn}" if fn else "暂无画面"}
        if action == "set_auto_sample":
            with self.lock:
                self.auto_sample = bool(payload.get("enabled"))
            self.log(f"0.5s 连续采样 -> {'开启' if self.auto_sample else '关闭'}")
            return {"ok": True, "toast": "连续采样已开启" if self.auto_sample else "连续采样已停止"}
        if action == "toggle_af_trace":
            with self.lock:
                if not self.trace_rec.active:
                    tag = str(payload.get("tag") or "general")
                    sid = self.trace_rec.start(tag=tag)
                    self.af_trail.clear()
                    msg = f"开始录制 AF 轨迹: {sid}"
                    toast = f"⏺ 开始录制 ({tag})"
                else:
                    summ = self.trace_rec.stop()
                    if summ:
                        msg = (
                            f"AF 轨迹完成: {summ['total_frames']}帧 | 锁框{summ['lock_rate_pct']}% "
                            f"| 跳变{summ['jump_events']}次 | 丢框{summ['drop_events']}次"
                        )
                        toast = f"⏹ 已保存 {summ['total_frames']} 帧 (跳变 {summ['jump_events']})"
                    else:
                        msg = "AF 轨迹录制已停止"
                        toast = "录制已停止"
            self.log(msg)
            return {"ok": True, "toast": toast}
        if action == "export_af_trace":
            ok, msg = self.trace_rec.export_trace_bundle()
            self.log(msg)
            return {"ok": ok, "toast": msg}
        if action == "open_af_recordings":
            REC_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(REC_DIR))  # type: ignore[attr-defined]
            return {"ok": True, "toast": "已打开 AF 轨迹目录"}
        if action == "open_captures":
            CAP_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(CAP_DIR))  # type: ignore[attr-defined]
            return {"ok": True, "toast": "已打开采样目录"}
        self.cmd_q.put((action, payload))
        return {"ok": True}

    def _connect_and_start_lv(self) -> Z5iiPtpClient | None:
        try:
            flt_msg = f" (--device {self.device_filter})" if self.device_filter else ""
            self.log(f"正在连接 Nikon 相机 (Windows WPD){flt_msg}...")
            cam = Z5iiPtpClient(device_filter=self.device_filter)
            with self.lock:
                self.connected = True
                self.device_name = cam.hello.get("friendly_name") or "Nikon Camera"
                self.usb_pid = cam.hello.get("usb_pid", "")
                self.last_error = ""
            pid_tag = f" (04B0:{self.usb_pid})" if self.usb_pid else ""
            self.log(f"已连接 {self.device_name}{pid_tag}")
            self._poll_telemetry(cam)
            rc = 0
            for attempt in range(3):
                rc = cam.start_liveview()
                if rc == 0x2001:
                    break
                time.sleep(0.35)
            with self.lock:
                self.lv_active = (rc == 0x2001)
            self.log(f"StartLiveView (0x9201) -> {rc:#06x}")
            return cam
        except Exception as exc:
            with self.lock:
                self.connected = False
                self.lv_active = False
                self.last_error = str(exc)
            self.log(f"等待连接: {exc}")
            return None

    def _close_cam(self, cam: Z5iiPtpClient | None) -> None:
        if cam is None:
            return
        try:
            if self.recording:
                cam.nodata(0x920B)
            if self.lv_active:
                cam.stop_liveview()
        except Exception:
            pass
        cam.close()
        with self.lock:
            self.connected = False
            self.lv_active = False
            self.recording = False

    def _run(self) -> None:
        cam = self._connect_and_start_lv()
        last_tel = time.monotonic()
        fps_t0 = time.monotonic()
        fps_cnt = 0
        fail_streak = 0

        try:
            while not self.stop_evt.is_set():
                # Drain command queue
                while True:
                    try:
                        action, arg = self.cmd_q.get_nowait()
                    except queue.Empty:
                        break
                    if action == "reconnect":
                        self._close_cam(cam)
                        cam = self._connect_and_start_lv()
                        fail_streak = 0
                    elif cam is not None:
                        self._handle_cmd(cam, action, arg)

                if cam is None:
                    time.sleep(0.25)
                    continue

                if self.lv_active:
                    try:
                        rc, hdr, jpg = cam.get_liveview_frame(prefer_ex=True)
                        if rc == 0x2001 and jpg:
                            fail_streak = 0
                            fps_cnt += 1
                            now = time.monotonic()
                            if now - fps_t0 >= 0.7:
                                with self.lock:
                                    self.fps = fps_cnt / (now - fps_t0)
                                fps_cnt = 0
                                fps_t0 = now
                            meta = parse_z5ii_lv_ex_header(hdr)
                            with self.frame_cond:
                                self.last_jpg = jpg
                                self.lv_meta = meta
                                self.frame_seq += 1
                                tel_snap = self._snapshot_telemetry_unlocked()
                                sw, sh = meta.get("sensor_wh", [6048, 4032])
                                cx, cy, bw, bh = meta.get("af_box_sensor_xywh", [0, 0, 0, 0])
                                if sw > 0 and sh > 0 and bw > 0 and bh > 0:
                                    x384 = round(cx / sw * 384.0, 1)
                                    y384 = round(cy / sh * 256.0, 1)
                                    w384 = round(bw / sw * 384.0, 1)
                                    h384 = round(bh / sh * 256.0, 1)
                                    self.live_box_384 = [x384, y384, w384, h384]
                                    is_j = False
                                    if self._last_live_384 is not None:
                                        if math.hypot(x384 - self._last_live_384[0], y384 - self._last_live_384[1]) >= JUMP_THRESHOLD_384_PX:
                                            is_j = True
                                    self._last_live_384 = (x384, y384)
                                    self.af_trail.append([round(cx / sw, 4), round(cy / sh, 4), 1 if is_j else 0])
                                else:
                                    self.live_box_384 = None
                                    self._last_live_384 = None
                                if self.trace_rec.active:
                                    self.trace_rec.record_frame(jpg, hdr, meta, tel_snap)
                                self.frame_cond.notify_all()
                            if self.auto_sample and (now - self.last_sample_ts >= 0.5):
                                self.last_sample_ts = now
                                self._save_snapshot(silent=True)
                        else:
                            fail_streak += 1
                            if fail_streak > 40:
                                raise RuntimeError(f"LiveView stream lost (rc={rc:#x})")
                            time.sleep(0.03)
                    except Exception as exc:
                        self.log(f"相机断开或进入休眠: {exc}")
                        with self.lock:
                            self.last_error = str(exc)
                        self._close_cam(cam)
                        cam = None
                        continue
                else:
                    time.sleep(0.04)

                if cam is not None and (time.monotonic() - last_tel >= 1.0):
                    try:
                        self._poll_telemetry(cam)
                    except Exception:
                        pass
                    last_tel = time.monotonic()

                time.sleep(0.008)
        finally:
            self._close_cam(cam)

    def _handle_cmd(self, cam: Z5iiPtpClient, action: str, arg: dict) -> None:
        try:
            if action == "set_subject":
                prop = 0x0001D006 if arg.get("video") else 0x0001D005
                val = int(arg["val"])
                rc = cam.set_prop_ex_u8(prop, val)
                self._poll_telemetry(cam)
                self.log(f"主体检测({'视频' if arg.get('video') else '照片'}) -> {SUBJECT_MODES.get(val, val)} | rc={rc:#06x}")

            elif action == "set_af_area_mode":
                val = int(arg["val"])
                rc, _ = cam.write(0x943C, struct.pack("<H", val), 0xD05D)
                self._poll_telemetry(cam)
                self.log(f"AF 区域模式 (0xD05D) -> {val:#06x} | rc={rc:#06x}")

            elif action == "set_focus_mode":
                val = int(arg["val"])
                rc, _ = cam.write(0x943C, bytes([val & 0xFF]), 0xD061)
                self._poll_telemetry(cam)
                self.log(f"对焦模式 (0xD061) -> {val} | rc={rc:#06x}")

            elif action == "af_move":
                tx, ty = int(arg["x"]), int(arg["y"])
                rc = cam.change_af_area(tx, ty)
                msg = f"移动 AF -> ({tx}, {ty}) | rc={rc:#06x}"
                if arg.get("drive") and rc == 0x2001:
                    rc_d = cam.af_drive()
                    cam.device_ready(1.5)
                    msg += f" + AF-ON {rc_d:#06x}"
                self.log(msg)

            elif action == "af_drive":
                rc = cam.af_drive()
                cam.device_ready(1.5)
                self.log(f"AF-ON 合焦 (0x90C1) -> {rc:#06x}")

            elif action == "cancel_af":
                rc = cam.cancel_af()
                self.log(f"取消 AF (0x9206) -> {rc:#06x}")

            elif action == "capture_card":
                rc, _ = cam.nodata(0x9207, 0xFFFFFFFF, 0x00000000)
                if rc != 0x2001:
                    rc, _ = cam.nodata(0x9207)
                cam.device_ready(3.0)
                self.log(f"拍照存卡 (0x9207) -> {rc:#06x}")

            elif action == "toggle_rec":
                if not self.recording:
                    rc, _ = cam.nodata(0x920A)
                    if rc == 0x2001:
                        with self.lock:
                            self.recording = True
                    self.log(f"开始录像 (0x920A) -> {rc:#06x}")
                else:
                    rc, _ = cam.nodata(0x920B)
                    if rc == 0x2001:
                        with self.lock:
                            self.recording = False
                    self.log(f"停止录像 (0x920B) -> {rc:#06x}")

            elif action == "toggle_lv":
                if not self.lv_active:
                    rc = cam.start_liveview()
                    with self.lock:
                        self.lv_active = (rc == 0x2001)
                    self.log(f"启动 LiveView -> {rc:#06x}")
                else:
                    rc = cam.stop_liveview()
                    with self.lock:
                        self.lv_active = False
                    self.log(f"停止 LiveView -> {rc:#06x}")
        except Exception as exc:
            self.log(f"指令 {action} 异常: {exc}")

    def shutdown(self) -> None:
        if self.trace_rec.active:
            self.trace_rec.stop()
        self.stop_evt.set()
        with self.frame_cond:
            self.frame_cond.notify_all()
        self.thread.join(timeout=3.0)


def make_handler(mgr: StudioCameraManager, shutdown_cb):
    token = secrets.token_urlsafe(32)
    template = HTML_PATH.read_bytes()
    demo_image = (SCRIPTS_DIR / "assets" / "demo_liveview_z5ii.jpg").read_bytes()
    badge_bytes = BADGE_PATH.read_bytes() if BADGE_PATH.exists() else b""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _json(self, obj: dict, status: int = 200) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _local_request(self):
            authority = f"127.0.0.1:{self.server.server_port}"
            if self.headers.get_all("Host") != [authority]:
                return False
            origin = "http://" + authority
            for value in self.headers.get_all("Origin", []):
                if value != origin:
                    return False
            for value in self.headers.get_all("Referer", []):
                if value != origin and not value.startswith(origin + "/"):
                    return False
            return True

        def do_GET(self) -> None:
            if not self._local_request():
                return self.send_error(403)
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                demo = mgr is None or "1" in parse_qs(urlsplit(self.path).query).get("demo", [])
                html_bytes = template.replace(b"__FPW_TOKEN__", b"" if demo else token.encode("ascii"))
                self.send_response(200)
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
            elif path in ("/assets/fursona_badge.jpg", "/assets/demo_liveview_z5ii.jpg"):
                image_bytes = badge_bytes if path.endswith("badge.jpg") else demo_image
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(image_bytes)))
                self.end_headers()
                self.wfile.write(image_bytes)
            elif mgr is None:
                self.send_error(403)
            elif path == "/api/state":
                self._json(mgr.get_state())
            elif path == "/stream.mjpeg":
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                last_seq = -1
                try:
                    while not mgr.stop_evt.is_set():
                        with mgr.frame_cond:
                            mgr.frame_cond.wait_for(
                                lambda: (mgr.last_jpg and mgr.frame_seq != last_seq) or mgr.stop_evt.is_set(),
                                timeout=1.0,
                            )
                            if mgr.stop_evt.is_set():
                                break
                            if mgr.frame_seq == last_seq or not mgr.last_jpg:
                                continue
                            last_seq = mgr.frame_seq
                            jpg = mgr.last_jpg
                        part = (
                            b"--frame\r\n"
                            b"Content-Type: image/jpeg\r\n"
                            + f"Content-Length: {len(jpg)}\r\n\r\n".encode("ascii")
                            + jpg
                            + b"\r\n"
                        )
                        self.wfile.write(part)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    pass
            else:
                self.send_error(404)

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            if path not in ("/api/cmd", "/api/window_closed"):
                return self.send_error(404)
            tokens = self.headers.get_all("X-FPW-Token", [])
            if (mgr is None or not self._local_request() or len(tokens) != 1
                    or not secrets.compare_digest(tokens[0].encode(), token.encode())):
                return self.send_error(403)
            lengths = self.headers.get_all("Content-Length", [])
            if ("Transfer-Encoding" in self.headers or len(lengths) != 1
                    or not lengths[0].isascii() or not lengths[0].isdecimal()):
                return self.send_error(400)
            if len(lengths[0]) > 5 or int(lengths[0]) > 8192:
                return self.send_error(413)
            if self.headers.get_content_type() != "application/json":
                return self.send_error(415)
            try:
                size = int(lengths[0])
                body = self.rfile.read(size)
                if len(body) != size:
                    return self.send_error(400)
                req = json.loads(body.decode("utf-8"))
            except (ValueError, RecursionError):
                return self.send_error(400)
            if not isinstance(req, dict):
                return self.send_error(400)
            if path == "/api/window_closed":
                self._json({"ok": True})
                threading.Timer(0.25, shutdown_cb).start()
                return
            act = req.pop("action", None)
            if not isinstance(act, str) or act not in {
                "reconnect", "save_snapshot", "set_auto_sample", "toggle_af_trace",
                "export_af_trace", "open_af_recordings", "open_captures", "set_subject",
                "set_af_area_mode", "set_focus_mode", "af_move", "af_drive", "cancel_af",
                "capture_card", "toggle_rec", "toggle_lv",
            }:
                return self.send_error(400)
            self._json(mgr.enqueue(act, req))

    return Handler


def find_edge() -> str | None:
    for p in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ):
        if pathlib.Path(p).exists():
            return p
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--demo", action="store_true", help="Offline preview without a camera session")
    ap.add_argument("--device", type=str, default=None, help="Select a specific Nikon camera by model name or USB PID (required only when multiple Nikon cameras are connected)")
    ap.add_argument("--list-devices", action="store_true", help="List connected Nikon WPD cameras (VID_04B0) and exit")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-browser", action="store_true", help="Run server only without launching desktop app window")
    ap.add_argument("--browser", action="store_true", help="Force legacy external browser window instead of native pywebview")
    args = ap.parse_args()

    if args.list_devices:
        print(json.dumps(Z5iiPtpClient.list_devices(), indent=2, ensure_ascii=False))
        return

    mgr = None if args.demo else StudioCameraManager(device_filter=args.device)
    srv_box: list[ThreadingHTTPServer] = []

    def stop_all() -> None:
        if srv_box:
            threading.Thread(target=srv_box[0].shutdown, daemon=True).start()

    srv = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(mgr, stop_all))
    srv_box.append(srv)
    url = f"http://127.0.0.1:{srv.server_port}/" + ("?demo=1" if args.demo else "")
    print(f"FurryKON x FPW Studio running at {url}", flush=True)

    # Prefer true native Windows WebView2 window via pywebview (single-process, zero browser-shell races)
    use_native = (not args.no_browser) and (not args.browser)
    webview_mod = None
    if use_native:
        try:
            import webview as webview_mod  # type: ignore
        except Exception:
            webview_mod = None

    if webview_mod is not None:
        srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
        srv_thread.start()
        try:
            webview_mod.create_window(
                "FurryKON × FPW Studio — Nikon Z",
                url,
                width=1360,
                height=840,
                min_size=(1040, 680),
                background_color="#0f1117",
            )
            webview_mod.start(gui="edgechromium")
        except KeyboardInterrupt:
            pass
        finally:
            stop_all()
            if mgr is not None:
                mgr.shutdown()
            srv.server_close()
        return

    if not args.no_browser:
        browser = find_edge()
        profile_dir = ROOT / "work" / "edge_app_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        if browser:
            subprocess.Popen(
                [
                    browser,
                    f"--app={url}",
                    "--window-size=1360,840",
                    f"--user-data-dir={profile_dir}",
                    "--disable-features=TranslateUI",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            import webbrowser
            webbrowser.open(url)

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if mgr is not None:
            mgr.shutdown()
        srv.server_close()


if __name__ == "__main__":
    main()
