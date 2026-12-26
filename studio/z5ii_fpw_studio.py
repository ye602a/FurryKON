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
from collections import Counter, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image, ImageDraw

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
ROOT = SCRIPTS_DIR.parent
HTML_PATH = SCRIPTS_DIR / "fpw_studio_ui.html"
BADGE_PATH = SCRIPTS_DIR / "assets" / "fursona_badge.jpg"
CAP_DIR = SCRIPTS_DIR / "captures"
REC_DIR = SCRIPTS_DIR / "recordings"
EXPORT_TRACE_DIR = pathlib.Path(os.environ.get("FURRYKON_EXPORT_DIR", str(SCRIPTS_DIR / "exports")))

FOCUS_MODES = {0: "AF-S", 1: "AF-C", 5: "AF-A", 4: "MF"}
JUMP_THRESHOLD_384_PX = 18.0  # >=18 px jump in 384x256 space (~283 px on 6048 sensor) flags L/R eye jump
TRACE_STORAGE_MODES = ("webp_dedup", "event_smart", "raw_dedup")
DEFAULT_TRACE_STORAGE_MODE = "webp_dedup"
TRACE_WEBP_QUALITY = 82
TRACE_WEBP_METHOD = 0  # Fast libwebp preset (~70 fps/thread at 640x424 vs ~19 fps at method=4)
TRACE_IMAGE_WORKERS = 2
TRACE_IMAGE_QUEUE_MAX = 512
TRACE_STOP_DRAIN_TIMEOUT_S = 15.0
EVENT_SMART_KEEPALIVE_S = 0.5
EVENT_SMART_PRE_S = 1.0
EVENT_SMART_POST_S = 1.0
EVENT_SMART_RING_MAX = 45

sys.path.insert(0, str(SCRIPTS_DIR))
from z5ii_ptp_companion import (
    FK_KNOWN_PAYLOAD_DIGESTS, SUBJECT_MODES, Z5iiPtpClient, parse_fkb3_diag, parse_z5ii_lv_ex_header,
)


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


def focus_mode_label(mode: int | None) -> str:
    if mode is None:
        return "unavailable"
    return f"{mode} ({FOCUS_MODES[mode]})" if mode in FOCUS_MODES else f"unknown({mode})"


class AfTraceRecorder:
    """High-FPS LiveView + 384x256 AF-box trajectory recorder for AF telemetry analysis and model evaluation."""

    def __init__(self) -> None:
        self.active = False
        self.session_id = ""
        self.tag = "general"
        self.storage_mode = DEFAULT_TRACE_STORAGE_MODE
        self.session_dir: pathlib.Path | None = None
        self.frames_dir: pathlib.Path | None = None
        self._jsonl_fh = None
        self._write_q: queue.Queue | None = None
        self._writer_threads: list[threading.Thread] = []

        self.t0 = 0.0
        self.frame_idx = 0
        self.locked_frames = 0
        self.drop_events = 0
        self.jump_events = 0
        self._reset_diagnostics()
        self.large_box_frames = 0
        self.edge_frames = 0
        self.max_jump_384 = 0.0
        self._prev_has_box = False
        self._prev_384: tuple[float, float, float, float] | None = None
        self._prev_jpg: bytes = b""
        self._last_saved_rel: str | None = None
        self._webp_supported = False
        self._ring_buf: deque[tuple[float, pathlib.Path, bytes]] = deque(maxlen=EVENT_SMART_RING_MAX)
        self._event_until_t = -1.0
        self._last_keepalive_t = -1e9
        self.unique_image_frames = 0
        self.saved_image_frames = 0
        self.dropped_image_frames = 0
        self.fallback_raw_frames = 0
        self.dedup_skipped_frames = 0
        self._prev_hdr_extra: str = ""
        self._notable_events: list[dict] = []
        self.last_completed_dir: pathlib.Path | None = None
        self.last_summary: dict | None = None

    @staticmethod
    def _probe_webp_support() -> bool:
        try:
            probe = Image.new("RGB", (1, 1))
            buf = io.BytesIO()
            probe.save(buf, format="WEBP", quality=80)
            data = buf.getvalue()
            return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
        except Exception:
            return False

    def _reset_diagnostics(self) -> None:
        self._last_jump_idx: int | None = None
        self._prev_fixed_grid = False
        self.jump_pairs_le_15f = 0
        self.fixed_grid_jumps = 0
        self.selected_idx_nonzero_frames = 0
        self.focus_mode_counts: Counter[int | None] = Counter()

    def start(self, tag: str = "general", storage_mode: str = DEFAULT_TRACE_STORAGE_MODE) -> str:
        if storage_mode not in TRACE_STORAGE_MODES:
            raise ValueError(f"Unsupported storage_mode: {storage_mode}")
        if self.active:
            self.stop()
        clean_tag = "".join(c for c in (tag or "general") if c.isalnum() or c in ("-", "_"))[:24] or "general"
        stamp = time.strftime("%Y%m%d_%H%M%S")
        base_session_id = f"rec_{stamp}_{clean_tag}"
        session_id = base_session_id
        suffix = 2
        while (REC_DIR / session_id).exists():
            session_id = f"{base_session_id}_{suffix:02d}"
            suffix += 1
        self.session_id = session_id
        self.tag = clean_tag
        self.storage_mode = storage_mode
        self._webp_supported = (storage_mode == "webp_dedup") and self._probe_webp_support()
        self.session_dir = REC_DIR / self.session_id
        self.frames_dir = self.session_dir / "frames"
        self.frames_dir.mkdir(parents=True, exist_ok=True)
        self._jsonl_fh = open(self.session_dir / "af_trace.jsonl", "w", encoding="utf-8", buffering=65536)

        self.t0 = time.monotonic()
        self.frame_idx = 0
        self.locked_frames = 0
        self.drop_events = 0
        self.jump_events = 0
        self._reset_diagnostics()
        self.large_box_frames = 0
        self.edge_frames = 0
        self.max_jump_384 = 0.0
        self._prev_has_box = False
        self._prev_384 = None
        self._prev_jpg = b""
        self._last_saved_rel = None
        self._ring_buf.clear()
        self._event_until_t = -1.0
        self._last_keepalive_t = -1e9
        self.unique_image_frames = 0
        self.saved_image_frames = 0
        self.dropped_image_frames = 0
        self.fallback_raw_frames = 0
        self.dedup_skipped_frames = 0
        self._prev_hdr_extra = ""
        self._notable_events = []
        img_q: queue.Queue = queue.Queue(maxsize=TRACE_IMAGE_QUEUE_MAX)
        self._write_q = img_q
        self.active = True

        worker_count = TRACE_IMAGE_WORKERS if self._webp_supported else 1
        self._writer_threads = []
        for idx_w in range(worker_count):
            th = threading.Thread(
                target=self._image_writer_loop,
                args=(img_q,),
                name=f"trace-img-{self.session_id}-{idx_w}",
                daemon=True,
            )
            th.start()
            self._writer_threads.append(th)
        return self.session_id

    @staticmethod
    def _image_writer_loop(img_q: queue.Queue) -> None:
        while True:
            item = img_q.get()
            if item is None:
                break
            frame_path, jpg_bytes, encode_webp = item
            try:
                if frame_path is not None and jpg_bytes is not None:
                    if encode_webp:
                        with Image.open(io.BytesIO(jpg_bytes)) as im:
                            im.save(
                                frame_path,
                                format="WEBP",
                                quality=TRACE_WEBP_QUALITY,
                                method=TRACE_WEBP_METHOD,
                            )
                    else:
                        frame_path.write_bytes(jpg_bytes)
            except Exception:
                pass

    def _enqueue_image(
        self,
        frame_path: pathlib.Path | None,
        jpg_bytes: bytes | None,
        encode_webp: bool,
    ) -> bool:
        img_q = self._write_q
        if img_q is None or frame_path is None or jpg_bytes is None:
            return False
        try:
            img_q.put_nowait((frame_path, jpg_bytes, encode_webp))
            return True
        except queue.Full:
            return False

    def _save_image_no_drop(
        self,
        idx: int,
        jpg_bytes: bytes | None,
        *,
        encode_webp: bool,
    ) -> str | None:
        """Enqueue image write; if queue is saturated, fall back to direct raw JPEG write so frames are never dropped."""
        if self.frames_dir is None or jpg_bytes is None:
            return None
        ext = "webp" if encode_webp else "jpg"
        rel = f"frames/f_{idx:06d}.{ext}"
        target = self.frames_dir / f"f_{idx:06d}.{ext}"
        if self._enqueue_image(target, jpg_bytes, encode_webp):
            self.saved_image_frames += 1
            return rel
        # Backpressure fallback: write exact raw JPEG synchronously rather than discarding captured data
        fb_rel = f"frames/f_{idx:06d}.jpg"
        fb_path = self.frames_dir / f"f_{idx:06d}.jpg"
        try:
            fb_path.write_bytes(jpg_bytes)
            self.saved_image_frames += 1
            self.fallback_raw_frames += 1
            return fb_rel
        except OSError:
            self.dropped_image_frames += 1
            return None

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
        selected_idx = meta.get("af_selected_idx", 0)
        if selected_idx > 0 and meta.get("af_selected_idx_valid"):
            self.selected_idx_nonzero_frames += 1
        fixed_grid = bw == 254 and bh == 286
        if is_jump:
            if self._last_jump_idx is not None and idx - self._last_jump_idx <= 15:
                self.jump_pairs_le_15f += 1
            self._last_jump_idx = idx
            if self._prev_fixed_grid or fixed_grid:
                self.fixed_grid_jumps += 1
        self._prev_fixed_grid = fixed_grid
        self.focus_mode_counts[tel.get("focus_mode")] += 1
        self.frame_idx += 1
        t_rel = round(time.monotonic() - self.t0, 4)

        is_dup = bool(jpg and jpg == self._prev_jpg)
        write_path: pathlib.Path | None = None
        write_bytes: bytes | None = None
        encode_webp = False
        rel_frame: str | None = None

        if is_dup:
            self.dedup_skipped_frames += 1
            rel_frame = self._last_saved_rel
        else:
            if jpg:
                self.unique_image_frames += 1
            if self.storage_mode == "webp_dedup":
                encode_webp = bool(jpg) and self._webp_supported
                if self.frames_dir is not None:
                    rel_frame = self._save_image_no_drop(idx, jpg, encode_webp=encode_webp)
                    self._last_saved_rel = rel_frame
                else:
                    ext = "webp" if encode_webp else "jpg"
                    rel_frame = f"frames/f_{idx:06d}.{ext}"
                    self._last_saved_rel = rel_frame
            elif self.storage_mode == "raw_dedup":
                if self.frames_dir is not None:
                    rel_frame = self._save_image_no_drop(idx, jpg, encode_webp=False)
                    self._last_saved_rel = rel_frame
                else:
                    rel_frame = f"frames/f_{idx:06d}.jpg"
                    self._last_saved_rel = rel_frame
            else:  # event_smart: 1s pre/post ring buffer + 0.5s keepalive raw JPEG
                if is_jump or is_drop:
                    self._event_until_t = max(self._event_until_t, t_rel + EVENT_SMART_POST_S)
                    cutoff = t_rel - EVENT_SMART_PRE_S
                    while self._ring_buf:
                        bt, bpath, bjpg = self._ring_buf.popleft()
                        if bt >= cutoff:
                            if self._enqueue_image(bpath, bjpg, False):
                                self.saved_image_frames += 1
                            else:
                                try:
                                    bpath.write_bytes(bjpg)
                                    self.saved_image_frames += 1
                                    self.fallback_raw_frames += 1
                                except OSError:
                                    self.dropped_image_frames += 1
                should_save = (
                    idx == 0
                    or is_jump
                    or is_drop
                    or t_rel <= self._event_until_t
                    or (t_rel - self._last_keepalive_t) >= EVENT_SMART_KEEPALIVE_S
                )
                if should_save:
                    if self.frames_dir is not None:
                        rel_frame = self._save_image_no_drop(idx, jpg, encode_webp=False)
                        self._last_saved_rel = rel_frame
                    else:
                        rel_frame = f"frames/f_{idx:06d}.jpg"
                        self._last_saved_rel = rel_frame
                    self._last_keepalive_t = t_rel
                else:
                    rel_frame = None
                    if self.frames_dir is not None and jpg:
                        self._ring_buf.append((t_rel, self.frames_dir / f"f_{idx:06d}.jpg", jpg))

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
            "is_duplicate_frame": is_dup,
            "has_box": has_box,
            "sensor_wh": [sw, sh],
            "af_box_sensor_xywh": [cx, cy, bw, bh],
            "af_slot0_sensor_xywh": meta.get("af_slot0_sensor_xywh", [cx, cy, bw, bh]),
            "af_box_count": meta.get("af_box_count", 0),
            "af_selected_idx": selected_idx,
            "lv_af_flags_29_2e": meta.get("lv_af_flags_29_2e", ""),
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
        boxes = meta.get("af_boxes_sensor_xywh", [])
        if len(boxes) > 1:
            rec["af_boxes_sensor_xywh"] = boxes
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

        # Always write JSONL synchronously on the single recorder thread:
        # guarantees zero dropped telemetry rows, strict idx ordering, and zero cross-session bleed.
        if self._jsonl_fh is not None:
            self._jsonl_fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

        self._prev_has_box = has_box
        self._prev_384 = (x384, y384, w384, h384) if has_box else None
        if jpg:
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
        if self._jsonl_fh is not None:
            try:
                self._jsonl_fh.flush()
                self._jsonl_fh.close()
            except Exception:
                pass
            self._jsonl_fh = None

        img_q = self._write_q
        threads = list(self._writer_threads)
        self._write_q = None
        self._writer_threads = []
        if img_q is not None and threads:
            deadline = time.monotonic() + TRACE_STOP_DRAIN_TIMEOUT_S
            for _ in threads:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    break
                try:
                    img_q.put(None, timeout=rem)
                except queue.Full:
                    break
            for th in threads:
                rem = max(0.0, deadline - time.monotonic())
                th.join(timeout=rem)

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
                rel = ev.get("frame_file")
                if not rel:
                    continue
                src = sdir / rel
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
            "storage_mode": self.storage_mode,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "duration_s": duration_s,
            "total_frames": self.frame_idx,
            "unique_image_frames": self.unique_image_frames,
            "saved_image_frames": self.saved_image_frames,
            "dropped_image_frames": self.dropped_image_frames,
            "fallback_raw_frames": self.fallback_raw_frames,
            "dedup_skipped_frames": self.dedup_skipped_frames,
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
            "jump_pairs_le_15f": self.jump_pairs_le_15f,
            "fixed_grid_jumps": self.fixed_grid_jumps,
            "selected_idx_nonzero_frames": self.selected_idx_nonzero_frames,
            "focus_mode_counts": {focus_mode_label(k): v for k, v in self.focus_mode_counts.items()},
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
            all_frames = sorted(
                p for p in frames_src.iterdir()
                if p.is_file() and p.name.startswith("f_") and p.suffix.lower() in (".webp", ".jpg")
            )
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
                        rel = ev.get("frame_file")
                        if rel:
                            efp = target_src / rel
                            if efp.exists():
                                chosen.add(efp)
                        idx = int(ev.get("idx", -1))
                        for k in (idx - 1, idx):
                            if k >= 0:
                                for ext in ("webp", "jpg"):
                                    fp = frames_src / f"f_{k:06d}.{ext}"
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
            "storage_mode": self.storage_mode,
            "frames": self.frame_idx,
            "saved_frames": self.saved_image_frames,
            "dropped_frames": self.dropped_image_frames,
            "dedup_skipped": self.dedup_skipped_frames,
            "locked_frames": self.locked_frames,
            "jump_events": self.jump_events,
            "drop_events": self.drop_events,
            "max_jump_384": round(self.max_jump_384, 1),
            "duration_s": round(time.monotonic() - self.t0, 1) if self.active else (self.last_summary["duration_s"] if self.last_summary else 0.0),
            "last_summary": self.last_summary,
        }


def demo_sd_diag(sample: int) -> dict:
    """Use the same decoder for offline preview and live snapshots."""
    raw = bytearray(4096)
    digest = FK_KNOWN_PAYLOAD_DIGESTS["V3.3C"]
    free = (48 - sample % 4) * 1024**2
    struct.pack_into("<4sIIIQ4I2B2x2I", raw, 0, b"FKB3", 2, 4096, 0x0D, free, 8, 32, 1, 1, 1, 0, 4, 0)
    struct.pack_into("<32s24s", raw, 0x34, b"FurryKON v1.3.0-b4.0-ro", b"b40-demo")
    struct.pack_into("<4s9I32s", raw, 0x80, b"FKSD", 1, 3, 4, 0, 0, 1, 1, 84 + sample,
                     digest["crc32"], bytes.fromhex(digest["sha256"]))
    struct.pack_into("<7Ii", raw, 0xD0, 5, 0, 0, 1, 2, 2, 1540560, 0)
    # Read-only observation: a verified candidate is staged, live 754 remains stock.
    seq = 2 * (84 + sample)
    submitted = 1680 + 40 * sample
    stock = FK_KNOWN_PAYLOAD_DIGESTS["stock"]["crc32"]
    struct.pack_into("<32I", raw, 0x100,
                     seq, 3, 1, 1, 0, 0, 0, stock,
                     stock, digest["crc32"], 0, 0, 1, 2, 1, 3,
                     0, 0, 0, 12840, 0, 0, 0, 0x1C3,
                     submitted, submitted - 1, 0, submitted - 1, 0, 0, 0, seq)
    for state, poll in enumerate((0, 1, 7, 8, 10)):
        struct.pack_into("<4I", raw, 0x400 + 16 * state, poll, state, 0, digest["crc32"] if state == 4 else 0)
    return parse_fkb3_diag(raw)


class StudioCameraManager:
    """Single-owner background thread for Nikon WPD PTP session (Z5II / Z8 / Z9 / Zf / Z6III / etc.) + MJPEG frame buffer."""

    def __init__(self, device_filter: str | None = None, *, start_thread: bool = True, demo: bool = False) -> None:
        self.device_filter = device_filter
        self.lock = threading.Lock()
        self.frame_cond = threading.Condition(self.lock)
        self.cmd_q: queue.Queue = queue.Queue()
        self.stop_evt = threading.Event()
        self.demo = demo
        self.camera_session = 0
        self._sd_pending: threading.Event | None = None
        self._reset_sd_diag()

        self.connected = False
        self.connecting = False
        self.auto_connect = True
        self.device_name = ""
        self.usb_pid = ""
        self.device_id = ""
        self.last_error = ""
        self.available_devices: list[dict] = []
        self.multi_device_prompt = False
        self.lv_active = False
        self.lv_wanted = True
        self.has_frame = False
        self.stream_epoch = 0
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
        self._last_scan_sig: tuple | None = None
        self._last_scan_err: str = ""
        self._last_probe_ts: float = 0.0
        self._last_lv_retry_ts: float = 0.0

        self.thread: threading.Thread | None = None
        if start_thread and not demo:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def _reset_sd_diag(self, *, keep_data: bool = False) -> None:
        if self._sd_pending is not None:
            self._sd_pending.set()
            self._sd_pending = None
        if keep_data and hasattr(self, "_sd") and self._sd.get("snapshot") is not None:
            return
        self._sd = dict(demo=self.demo, ok=False, status="idle", error=None, resp=None,
                        snapshot=None, sample_count=0, pool0_min_free_bytes=None, timeline=[])
        self._sd_device_id = ""

    def _update_sd_diag(self, result: dict) -> None:
        # Caller holds self.lock. Keep the last valid snapshot & timeline across failed probes / reconnects.
        if self.device_id and getattr(self, "_sd_device_id", "") and self._sd_device_id != self.device_id:
            self._reset_sd_diag(keep_data=False)
        prev_snap = self._sd.get("snapshot")
        self._sd.update(result)
        if not result.get("ok") and prev_snap is not None and self._sd.get("snapshot") is None:
            self._sd["snapshot"] = prev_snap
        if result["ok"]:
            self._sd["sample_count"] += 1
            now_ts = time.time()
            self._sd["sample_time"] = now_ts
            if self.device_id:
                self._sd_device_id = self.device_id
            snap = result["snapshot"]
            b4 = snap.get("b4")
            if snap["pool_valid"] and not snap["changed_during_snapshot"] and (not b4 or b4["snapshot_consistent"]):
                free = snap["pool0_tail_free_bytes"]
                low = self._sd["pool0_min_free_bytes"]
                self._sd["pool0_min_free_bytes"] = free if low is None else min(low, free)
            entry = {
                "ts": round(now_ts, 3),
                "sample": self._sd["sample_count"],
                "version": snap["version"],
                "changed_during_snapshot": snap["changed_during_snapshot"],
                "pool0_tail_free_bytes": snap.get("pool0_tail_free_bytes"),
                "dma_count": snap.get("dma_count"),
                "ready_754": snap.get("ready_754"),
                "boot_step": snap.get("boot_step"),
                "state_name": snap.get("state_name"),
                "last_err_name": snap.get("last_err_name"),
                "mount_slot_a": snap.get("mount_slot_a"),
                "mount_slot_b": snap.get("mount_slot_b"),
                "slot_fsm_a": snap.get("slot_fsm_a"),
                "slot_fsm_b": snap.get("slot_fsm_b"),
            }
            if b4:
                entry["b4"] = b4
            tl = self._sd.setdefault("timeline", [])
            tl.append(entry)
            if len(tl) > 2000:
                del tl[:-2000]
            if not self.demo:
                try:
                    REC_DIR.mkdir(parents=True, exist_ok=True)
                    with (REC_DIR / "fkb3_diag_history.jsonl").open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
                except OSError:
                    pass

    def get_sd_diag(self) -> dict:
        with self.lock:
            state = dict(self._sd, pending=self._sd_pending is not None)
            if not self.demo and not self.connected:
                state.update(ok=False, status="disconnected")
            return state

    def poll_sd_diag(self) -> dict:
        # One pending slot, including the in-flight read. Never let polls pile up
        # behind a capture, nor allow a poll to follow a camera switch.
        done = None
        with self.lock:
            if self.demo:
                self._update_sd_diag(dict(ok=True, status="ok", error=None, resp=0x2001,
                                          snapshot=demo_sd_diag(self._sd["sample_count"])))
            elif self.connected and self._sd_pending is None:
                if self.recording or self.trace_rec.active or self.auto_sample:
                    self._sd.update(ok=False, status="capture_busy", error=None, resp=None)
                else:
                    done = self._sd_pending = threading.Event()
        if done is not None:
            done.wait(0.2)  # HTTP thread only. Slower probes return pending, then GET the result.
        return self.get_sd_diag()

    def _service_sd_diag(self, cam: Z5iiPtpClient) -> None:
        with self.lock:
            done = self._sd_pending
            if done is None:
                return
            busy = self.recording or self.trace_rec.active or self.auto_sample
        if busy:
            result = dict(ok=False, status="capture_busy", error=None, resp=None)
        else:
            try:
                result = cam.read_fk_sd_diag()
            except Exception as exc:
                result = dict(ok=False, status="transport_error", error=type(exc).__name__, resp=None)
        with self.lock:
            previous = self._sd["snapshot"]
            self._update_sd_diag(result)
            self._sd_pending = None
            done.set()
        if result["ok"]:
            snap = result["snapshot"]
            if not previous or any(snap[k] != previous[k] for k in ("project_version", "build_tag")):
                self.log(f"FKB3 0x94F0 {snap['project_version']} · {snap['build_tag']}")
        elif result.get("error"):
            self.log(f"FKB3 0x94F0 {result['status']} · {result['error']}")

    def export_sd_diag(self) -> dict:
        report = self.get_sd_diag()
        if report["snapshot"] is None:
            return dict(ok=False, error="no_snapshot")
        stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{time.time_ns() % 1000000000:09d}"
        path = EXPORT_TRACE_DIR / f"fkb3_diag_{stamp}.json"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        except OSError as exc:
            return dict(ok=False, error=str(exc))
        return dict(ok=True, path=str(path.resolve()))

    def log(self, msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        with self.lock:
            self.logs.append(line)
            if len(self.logs) > 200:
                self.logs = self.logs[-200:]
        if self.thread is not None:
            try:
                REC_DIR.mkdir(parents=True, exist_ok=True)
                with (REC_DIR / "studio_session.log").open("a", encoding="utf-8") as fh:
                    fh.write(f"{time.strftime('%Y-%m-%d')} {line}\n")
            except OSError:
                pass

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
                "camera_session": self.camera_session,
                "connecting": self.connecting,
                "auto_connect": self.auto_connect,
                "device_name": self.device_name,
                "usb_pid": self.usb_pid,
                "device_id": self.device_id,
                "device_filter": self.device_filter or "",
                "available_devices": [dict(d) for d in self.available_devices],
                "multi_device_prompt": self.multi_device_prompt,
                "last_error": self.last_error,
                "lv_active": self.lv_active,
                "lv_wanted": self.lv_wanted,
                "has_frame": self.has_frame,
                "stream_epoch": self.stream_epoch,
                "recording": self.recording,
                "auto_sample": self.auto_sample,
                "sample_count": self.sample_count,
                "fps": round(self.fps, 1),
                "lv_meta": self.lv_meta,
                "af_trail": list(self.af_trail),
                "live_box_384": self.live_box_384,
                "af_trace": self.trace_rec.status_dict(),
                "logs": list(self.logs[-40:]),
            }
            st.update(self._snapshot_telemetry_unlocked())
            return st

    def enqueue(self, action: str, payload: dict) -> dict:
        if action == "save_snapshot":
            fn = self._save_snapshot(silent=False)
            return {"ok": True, "toast": f"已保存 {fn}" if fn else "暂无画面"}
        if action == "set_auto_sample":
            raw_en = payload.get("enabled")
            if not isinstance(raw_en, bool):
                return {"ok": False, "toast": "无效开关参数"}
            with self.lock:
                self.auto_sample = raw_en
            self.log(f"0.5s 连续采样 -> {'开启' if self.auto_sample else '关闭'}")
            return {"ok": True, "toast": "连续采样已开启" if self.auto_sample else "连续采样已停止"}
        if action == "set_auto_connect":
            raw_en = payload.get("enabled")
            if not isinstance(raw_en, bool):
                return {"ok": False, "toast": "无效开关参数"}
            with self.lock:
                self.auto_connect = raw_en
            self.log(f"自动重连 -> {'开启' if raw_en else '关闭'}")
            if raw_en:
                self.cmd_q.put(("refresh_devices", {"quiet": True}))
            return {"ok": True, "toast": "已开启自动连接" if raw_en else "已暂停自动连接"}
        if action == "clear_logs":
            with self.lock:
                self.logs.clear()
            return {"ok": True, "toast": "日志已清空"}
        if action == "toggle_af_trace":
            with self.lock:
                if not self.trace_rec.active:
                    tag = str(payload.get("tag") or "general")
                    raw_sm = payload.get("storage_mode", DEFAULT_TRACE_STORAGE_MODE)
                    if not isinstance(raw_sm, str) or raw_sm not in TRACE_STORAGE_MODES:
                        return {"ok": False, "toast": "无效存储档位"}
                    sid = self.trace_rec.start(tag=tag, storage_mode=raw_sm)
                    self.af_trail.clear()
                    msg = f"开始录制 AF 轨迹: {sid} [{raw_sm}]"
                    toast = f"⏺ 开始录制 ({tag})"
                else:
                    summ = self.trace_rec.stop()
                    if summ:
                        msg = (
                            f"AF 轨迹完成: {summ['total_frames']}帧 (存图{summ.get('saved_image_frames', 0)}/去重{summ.get('dedup_skipped_frames', 0)}) | 锁框{summ['lock_rate_pct']}% "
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
        if action == "select_device":
            dev = payload.get("device", "")
            if not isinstance(dev, str) or len(dev) > 128:
                return {"ok": False, "toast": "无效设备参数"}
            self.cmd_q.put((action, {"device": dev.strip()}))
            return {"ok": True, "toast": f"正在连接 {dev.strip()}" if dev.strip() else "正在自动连接相机"}
        self.cmd_q.put((action, payload))
        return {"ok": True}

    @staticmethod
    def _normalize_devices(raw_devices: list[dict]) -> list[dict]:
        pids = [str(d.get("usb_pid") or "").strip() for d in raw_devices]
        pid_counts: dict[str, int] = {}
        for p in pids:
            if p:
                pid_counts[p.lower()] = pid_counts.get(p.lower(), 0) + 1
        out: list[dict] = []
        for idx, d in enumerate(raw_devices):
            name = str(d.get("friendly_name") or d.get("name") or f"Nikon Camera #{idx + 1}").strip()
            pid = str(d.get("usb_pid") or "").strip()
            did = str(d.get("device_id") or "").strip()
            # Prefer unique USB PID, else unique device_id, else friendly_name
            if pid and pid_counts.get(pid.lower(), 0) == 1:
                sel = pid
            elif did:
                sel = did
            else:
                sel = name
            out.append({
                "friendly_name": name,
                "usb_pid": pid,
                "device_id": did,
                "select_key": sel,
            })
        return out

    def _scan_devices(self, quiet: bool = False) -> tuple[list[dict], bool]:
        """Return (normalized_devices, scan_succeeded)."""
        try:
            raw = Z5iiPtpClient.list_devices()
            devices = self._normalize_devices(raw)
            sig = tuple((d["friendly_name"], d["usb_pid"], d["device_id"]) for d in devices)
            with self.lock:
                self.available_devices = devices
                if not self.connected and not devices:
                    self.multi_device_prompt = False
            if not quiet or sig != self._last_scan_sig:
                self._last_scan_sig = sig
                self._last_scan_err = ""
                if devices:
                    summary = ", ".join(
                        f"{d['friendly_name']} ({d['usb_pid']})" if d["usb_pid"] else d["friendly_name"]
                        for d in devices
                    )
                    self.log(f"检测到 {len(devices)} 台 Nikon 相机: {summary}")
                elif not quiet:
                    self.log("未检测到已唤醒的 Nikon 相机 (VID_04B0)")
            return devices, True
        except Exception as exc:
            err = str(exc)
            if not quiet or err != self._last_scan_err:
                self._last_scan_err = err
                self.log(f"设备枚举提示: {err}")
            return [], False

    def _choose_connect_target(self, devices: list[dict], scan_ok: bool) -> tuple[str | None, bool]:
        """Pick connection filter safely: auto-connect on 1 camera, prompt on >=2 cameras unless filtered."""
        flt = (self.device_filter or "").strip()
        if flt:
            if scan_ok and devices:
                needle = flt.lower()
                matches = [
                    d for d in devices
                    if needle in d["friendly_name"].lower()
                    or (d["usb_pid"] and needle in d["usb_pid"].lower())
                    or (d["device_id"] and needle in d["device_id"].lower())
                    or needle == d["select_key"].lower()
                ]
                if len(matches) == 1:
                    with self.lock:
                        self.multi_device_prompt = False
                    return matches[0]["select_key"], True
                if len(matches) == 0:
                    with self.lock:
                        self.multi_device_prompt = len(devices) >= 2
                        self.last_error = f"未找到匹配「{flt}」的相机"
                    return None, False
                with self.lock:
                    self.multi_device_prompt = True
                    self.last_error = f"多台相机匹配「{flt}」，请在界面中直接点选"
                return None, False
            if scan_ok and not devices:
                with self.lock:
                    self.multi_device_prompt = False
                    self.last_error = "等待相机开机或轻按半快门唤醒（USB-C 已接入后将自动连接）"
                return None, False
            # list_devices failed (e.g. older test mock); allow direct attempt with explicit filter
            return flt, True

        if not scan_ok:
            return None, True  # Fallback to direct Z5iiPtpClient() attempt
        if len(devices) == 0:
            with self.lock:
                self.multi_device_prompt = False
                self.last_error = "等待相机开机或轻按半快门唤醒（USB-C 已接入后将自动连接）"
            return None, False
        if len(devices) == 1:
            with self.lock:
                self.multi_device_prompt = False
            return devices[0]["select_key"], True

        # Multi-camera safety (U10): never blindly open the first body; prompt 1-click choice in UI
        with self.lock:
            self.multi_device_prompt = True
            self.last_error = f"同时检测到 {len(devices)} 台 Nikon 相机，请点击下方对应机身一键连接"
        return None, False

    def _start_liveview_with_retry(self, cam: Z5iiPtpClient, attempts: int = 6) -> int:
        try:
            cam.device_ready(1.5)
        except Exception:
            pass
        rc = 0
        for attempt in range(attempts):
            if self.stop_evt.is_set():
                break
            rc = cam.start_liveview()
            if rc == 0x2001:
                return rc
            time.sleep(0.25 + 0.08 * attempt)
        return rc

    def _connect_and_start_lv(self, target_filter: str | None = None) -> Z5iiPtpClient | None:
        eff_filter = target_filter if target_filter is not None else self.device_filter
        cam: Z5iiPtpClient | None = None
        with self.lock:
            self.connecting = True
        try:
            flt_msg = f" ({eff_filter})" if eff_filter else ""
            self.log(f"正在连接 Nikon 相机 (Windows WPD){flt_msg}...")
            cam = Z5iiPtpClient(device_filter=eff_filter or None)
            with self.lock:
                self.camera_session += 1
                self.connected = True
                self.connecting = False
                self.multi_device_prompt = False
                self.device_name = cam.hello.get("friendly_name") or "Nikon Camera"
                self.usb_pid = cam.hello.get("usb_pid", "")
                self.device_id = cam.hello.get("device_id", "")
                if self.device_id and getattr(self, "_sd_device_id", "") and self._sd_device_id != self.device_id:
                    self._reset_sd_diag(keep_data=False)
                elif hasattr(self, "_sd") and self._sd.get("ok"):
                    self._sd["ok"] = False
                    self._sd["status"] = "idle"
                self.last_error = ""
                self.has_frame = False
            pid_tag = f" (04B0:{self.usb_pid})" if self.usb_pid else ""
            self.log(f"已连接 {self.device_name}{pid_tag}")
            self._poll_telemetry(cam)
            rc = 0
            if self.lv_wanted:
                rc = self._start_liveview_with_retry(cam, attempts=6)
            with self.lock:
                self.lv_active = (rc == 0x2001)
                self._last_lv_retry_ts = time.monotonic()
            self.log(f"StartLiveView (0x9201) -> {rc:#06x}")
            return cam
        except Exception as exc:
            if cam is not None:
                self._close_cam(cam)
            with self.lock:
                self.connected = False
                self.connecting = False
                self.lv_active = False
                self.has_frame = False
                self.last_error = str(exc)
            self.log(f"等待连接: {exc}")
            return None

    def _close_cam(self, cam: Z5iiPtpClient | None) -> None:
        stopped_trace = False
        trace_err: str | None = None
        if self.trace_rec.active:
            try:
                self.trace_rec.stop()
                stopped_trace = True
            except Exception as exc:
                self.trace_rec.active = False
                trace_err = str(exc)
        if cam is not None:
            try:
                if self.recording:
                    cam.nodata(0x920B)
                if self.lv_active:
                    cam.stop_liveview()
            except Exception:
                pass
            try:
                cam.close()
            except Exception:
                pass
        with self.frame_cond:
            self.connected = False
            self._reset_sd_diag(keep_data=True)
            self.connecting = False
            self.lv_active = False
            self.has_frame = False
            self.recording = False
            self.fps = 0.0
            self.device_name = ""
            self.usb_pid = ""
            self.device_id = ""
            self.last_jpg = b""
            self.lv_meta = {}
            self.af_trail.clear()
            self.live_box_384 = None
            self._last_live_384 = None
            self.battery = None
            self.fnumber = None
            self.shutter = None
            self.iso = None
            self.photo_subject = None
            self.video_subject = None
            self.af_area_mode = None
            self.focus_mode = None
            self.frame_cond.notify_all()
        if trace_err:
            self.log(f"结束 AF 轨迹保存失败（已安全释放相机连接）: {trace_err}")
        elif stopped_trace:
            self.log("断开/切换相机前已自动结束并保存当前 AF 轨迹录制")

    def _attempt_auto_connect(self, *, quiet: bool) -> Z5iiPtpClient | None:
        self._last_probe_ts = time.monotonic()
        devices, scan_ok = self._scan_devices(quiet=quiet)
        target, should_connect = self._choose_connect_target(devices, scan_ok)
        if not should_connect:
            return None
        return self._connect_and_start_lv(target_filter=target)

    def _run(self) -> None:
        cam = self._attempt_auto_connect(quiet=False)
        last_tel = time.monotonic()
        fps_t0 = time.monotonic()
        fps_cnt = 0
        fail_streak = 0
        tel_fail_streak = 0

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
                        with self.lock:
                            self.lv_wanted = True
                            self.multi_device_prompt = False
                        cam = self._attempt_auto_connect(quiet=False)
                        fail_streak = 0
                    elif action == "select_device":
                        dev = str(arg.get("device") or "").strip()
                        self._close_cam(cam)
                        with self.lock:
                            self.device_filter = dev or None
                            self.auto_connect = True
                            self.lv_wanted = True
                            self.multi_device_prompt = False
                        cam = self._attempt_auto_connect(quiet=False)
                        fail_streak = 0
                    elif action == "refresh_devices":
                        quiet = bool(arg.get("quiet"))
                        devices, scan_ok = self._scan_devices(quiet=quiet)
                        if cam is None and self.auto_connect:
                            target, should_connect = self._choose_connect_target(devices, scan_ok)
                            if should_connect:
                                cam = self._connect_and_start_lv(target_filter=target)
                                fail_streak = 0
                    elif cam is not None:
                        self._handle_cmd(cam, action, arg)

                if cam is None:
                    now = time.monotonic()
                    if self.auto_connect and (now - self._last_probe_ts >= 1.8):
                        cam = self._attempt_auto_connect(quiet=True)
                        fail_streak = 0
                    else:
                        time.sleep(0.15)
                    continue

                if self._sd_pending is not None:
                    self._service_sd_diag(cam)

                if not self.lv_active and self.lv_wanted:
                    now = time.monotonic()
                    if now - self._last_lv_retry_ts >= 2.0:
                        self._last_lv_retry_ts = now
                        try:
                            rc = self._start_liveview_with_retry(cam, attempts=2)
                        except Exception as exc:
                            self.log(f"LiveView 自动恢复异常，准备重连: {exc}")
                            with self.lock:
                                self.last_error = str(exc)
                            self._close_cam(cam)
                            cam = None
                            continue
                        if rc == 0x2001:
                            with self.lock:
                                self.lv_active = True
                                self.has_frame = False
                            self.log("LiveView 已自动恢复 (0x9201 -> 0x2001)")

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
                                first_frame = not self.has_frame
                                self.last_jpg = jpg
                                self.lv_meta = meta
                                self.frame_seq += 1
                                self.has_frame = True
                                if first_frame:
                                    self.stream_epoch += 1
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
                        tel_fail_streak = 0
                    except Exception as exc:
                        tel_fail_streak += 1
                        if not self.lv_active or tel_fail_streak >= 2:
                            self.log(f"相机遥测连接中断，准备重连: {exc}")
                            with self.lock:
                                self.last_error = str(exc)
                            self._close_cam(cam)
                            cam = None
                            tel_fail_streak = 0
                            last_tel = time.monotonic()
                            continue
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
                self.log(f"对焦模式 (0xD061) -> {focus_mode_label(val)} | rc={rc:#06x}")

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
                    with self.lock:
                        self.lv_wanted = True
                    rc = self._start_liveview_with_retry(cam, attempts=4)
                    with self.lock:
                        self.lv_active = (rc == 0x2001)
                        if self.lv_active:
                            self.has_frame = False
                        self._last_lv_retry_ts = time.monotonic()
                    self.log(f"启动 LiveView -> {rc:#06x}")
                else:
                    rc = cam.stop_liveview()
                    with self.frame_cond:
                        self.lv_wanted = False
                        self.lv_active = False
                        self.has_frame = False
                        self.last_jpg = b""
                        self.fps = 0.0
                        self.frame_cond.notify_all()
                    self.log(f"停止 LiveView -> {rc:#06x}")
        except Exception as exc:
            self.log(f"指令 {action} 异常: {exc}")

    def shutdown(self) -> None:
        if self.trace_rec.active:
            self.trace_rec.stop()
        self.stop_evt.set()
        with self.frame_cond:
            self.frame_cond.notify_all()
        if self.thread is not None:
            self.thread.join(timeout=3.0)


def make_handler(mgr: StudioCameraManager | None, shutdown_cb):
    token = secrets.token_urlsafe(32)
    diag = mgr if mgr is not None else StudioCameraManager(demo=True)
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
                html_bytes = html_bytes.replace(b"__SD_DEMO_TOKEN__", token.encode("ascii") if mgr is None else b"")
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
            elif path == "/api/sd_diag":
                self._json(diag.get_sd_diag())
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
                with mgr.lock:
                    pinned_epoch = mgr.stream_epoch
                try:
                    while not mgr.stop_evt.is_set():
                        with mgr.frame_cond:
                            mgr.frame_cond.wait_for(
                                lambda: (
                                    mgr.stop_evt.is_set()
                                    or not mgr.connected
                                    or not mgr.lv_active
                                    or (pinned_epoch and mgr.stream_epoch != pinned_epoch)
                                    or (mgr.last_jpg and mgr.frame_seq != last_seq)
                                ),
                                timeout=1.0,
                            )
                            if mgr.stop_evt.is_set() or not mgr.connected or not mgr.lv_active:
                                break
                            if pinned_epoch and mgr.stream_epoch != pinned_epoch:
                                break
                            if mgr.frame_seq == last_seq or not mgr.last_jpg:
                                continue
                            if not pinned_epoch:
                                pinned_epoch = mgr.stream_epoch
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
            sd_request = path in ("/api/sd_diag/poll", "/api/sd_diag/export")
            if not sd_request and path not in ("/api/cmd", "/api/window_closed"):
                return self.send_error(404)
            tokens = self.headers.get_all("X-FPW-Token", [])
            if ((mgr is None and not sd_request) or not self._local_request() or len(tokens) != 1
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
            if path == "/api/sd_diag/poll":
                return self._json(diag.poll_sd_diag())
            if path == "/api/sd_diag/export":
                return self._json(diag.export_sd_diag())
            if path == "/api/window_closed":
                self._json({"ok": True})
                threading.Timer(0.25, shutdown_cb).start()
                return
            act = req.pop("action", None)
            if not isinstance(act, str) or act not in {
                "reconnect", "select_device", "refresh_devices", "set_auto_connect", "clear_logs",
                "save_snapshot", "set_auto_sample", "toggle_af_trace",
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
    print(f"FurryKON × FPW Studio running at {url}", flush=True)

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
