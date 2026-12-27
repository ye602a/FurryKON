# Z5II C 1.20 B4-0 observer and Stage B4-2 gated 754 SD hot-loader

**Stage B4-2 (`FurryKON v1.4.0-sd-rw` / `b41-04593ae2`; live-verified on physical Nikon Z5II `C 1.20` since `b41-137e72a7`)**
delivers 142–169 ms LiveView gated hot-swap & auto ROM rollback, live-verified zero-write Noop SAFE exit,
explicit `FAULT_ISOLATED (8)` on post-commit unhealthy IPU/DMA/reset events, and `REQ='3'` arbitrary
same-skeleton custom model loading (always keep your verified stock EG backup and `SAFE.FLAG` ready).
Original FurryKON code dual-licensed under [CC BY-NC-SA 4.0](../../LICENSE) or [PolyForm-Noncommercial-1.0.0](LICENSE-DUAL.md) (both with [EXCEPTIONS.md](../../EXCEPTIONS.md)).
No third-party loader code, firmware image, vendor model or card data is included.

## Build and inspect

Run from the repository root with a local verified stock input and a private
output directory. Windows builds consume the checked-in little-endian word
manifest without invoking a compiler.

```sh
# Build Z5II firmware with Stage B4-2 live SD 754 hot-loader (--with-sd-hotload alias)
python -B furrykon_cli.py build-z5ii --p0 "$STOCK_P0" --out-dir "$PRIVATE_OUT" --with-sd-hotload

# Validate and stage an exFAT SD card pack (auto picks REQ='1' for V3.3C/Stock, REQ='3' for custom V4/Kiger)
python -B furrykon_cli.py prepare-z5ii-sd --z8m1 "$MODEL_Z8M1" --out-dir "$SD_ROOT"

# Or build B4-0 read-only observer only (zero 754 writes)
python -B furrykon_cli.py build-z5ii --eg "$STOCK_EG" --out-dir "$PRIVATE_OUT" --with-sd-loader-ro
```

Both loader options are off by default. The third command above (`--with-sd-loader-ro`) selects B4-0. It adds the SD and IPU observers and FKB3 v2 endpoint to the selected Z5II
profile, including model-only if explicitly requested. The underlying profile
still makes its normal offline edits. The observer never changes the installed
model, RANK or card. It does not issue writes to the 754 slot at
`0xA013CC000`, create files, load executable code from a card, or close IPU
admission. The B4-0 build requires `FK_SD_ENABLE_754_WRITE=0`.
Only a hosted test build can include the commit/rollback simulator.
The existing CLI still uses the historical filename suffix `sd-ro-b2`.
Use the on-device version and build tag to identify the firmware.

### Stage B4-2 opt-in (`--with-sd-hotload` / `--with-sd-loader-b41`)

Use `--with-sd-hotload` (or `--with-sd-loader-b41`) in place of `--with-sd-loader-ro` for the
`sd-b41` plugin (49 units on `z5ii-full`). Duplicate or conflicting switches fail. Stage B4-2 uses
`FK_SD_ENABLE_754_WRITE=1` and the same card layout as B4-0, with exactly
one request byte plus EOF. ASCII `1` accepts an exact live match without
writing (or swaps an allowlisted model). ASCII `2` forces the full transaction
even on a match (allowlisted models). ASCII `3` accepts any custom Z8M1 model
that passes full header/payload CRC-32, 10,614 B exact structural skeleton
verification (111,806 fixed bytes), and all 714,372 mutable FP16 checks
(zero NaN/Inf/subnormal). The installed ROM body is the recovery source
(builder refuses incompatible custom ROM bases other than stock Airplane or V3.3C).

The worker checks a 4 MiB Pool 0 tail floor before staging 1,540,608 bytes.
It validates the complete candidate, closes the file and rescans both drives.
The worker holds no filesystem or allocator locks across the gate. Staging
is released on every return, including retries. No full model stays allocated.
A retry reads and validates the file again.

At AE28, the first of the paired 9518/9528 checks never reserves. A successful
final check reserves in the low bits of one word, with CLOSED in bit 31.
A closed producer returns native not-ready. AAE0 null or AB84 return ends
the reservation. The A300 wrapper covers the service through its return.
No completion, recovery or IRQ path waits for the worker. Atomic retries in
these wrappers are limited to 32. Lost accounting permanently disqualifies
this boot. In an open, disqualified epoch the worker replaces the invalid
count with a retired sentinel (bit 30), which cannot satisfy the drain test.

Drain requires two stable samples across a yield within 120 ticks and
120 ms when a counter is available. It checks the observer, reservations,
service activity, five empty queue heads, `EFC0` (empty or up to two Nikon boot
`cmd=5, len=0xa8, assoc=NULL` descriptors only), 16 service free nodes,
126..128 stable driver free nodes (`drv_free + boot_nodes <= 128`), and IRQ
indices. On `BUSY_IPU (17)` (including the final publish re-check), `ring.detail`
carries a non-zero 32-bit `quiet()` diagnostic bitmap (`bits 0..8` queue checks,
`9..15` service count, `16..27` reservations, `28..31` pending/count/seq/healthy)
and the worker backs off 4 polls (~2 s) while still polling flags/request/unplug
so PTP status queries stay responsive. Only the NC body at
`[0xA013CC0B0, 0xA01544276)` is written. After DSB SY, all bytes are compared
and CRC32 is computed on the actual 64-bit NC DRAM readback (plus the 6-byte
tail). Header hashes, boot state and quiescence must still match.

ACTIVE (7) polls flags, health and the exact request without rereading the model.
If post-commit `observer_gap`, unexpected 754 DMA, or IPU reset makes the live
baseline unhealthy, the worker immediately clears `live_readback_valid` /
`job_after_publish` and enters `FAULT_ISOLATED (8)` (gate state 6, rollback
pending, `detail` bit 31 set) instead of silently remaining `ACTIVE`.
I/O loss (including 0x80005011), a changed request or mount, or a safety
flag latches SAFE immediately only when `live_gen == 0`, the observer is healthy,
and a live 64-bit `nc_equals_rom()` check confirms the slot still matches ROM;
otherwise it requests full ROM restoration. Busy rollback remains visible and
retries without card access. SAFE is latched only after successful ROM restoration.
A failed write keeps admission closed through recovery. Failed recovery
parks the registered worker in FAULT_ISOLATED (8), with gate state 6,
rollback pending and SAFE clear. Errors 17, 18 and 19 indicate IPU busy, staging
failure and readback failure.

### Rebuilding both images

Replace `--verify-source` with `--write` to regenerate both images and update
their pinned cave sizes and digests with LLVM 21 on Linux or WSL2.
The verification command rebuilds in a temporary directory without publishing.
Both links (`0x401D0000` and `0x40196000`) must produce identical templates. The build
checks ELF entry, sections, symbols, writable storage and relocations. It also
checks all 32 vector saves and restores against their stack slots in the
linked entry disassembly and looks for both cache maintenance instructions. It records
both ELF digests, source digests and the flat image digest.

```sh
cd z5ii/sd_loader
python3 -B build_sd_loader.py --verify-source
gcc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
  -fno-sanitize-recover=all -DFK_SD_HOST_SIM -Isrc src/fk_sd_loader.c \
  src/fk_ptp.c tests/test_fk_sd_loader.c -o "$PRIVATE_OUT/observer-test"
"$PRIVATE_OUT/observer-test"
gcc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
  -fno-sanitize-recover=all -DFK_SD_HOST_SIM -Isrc tests/test_quiesce.c \
  -o "$PRIVATE_OUT/quiesce-test"
"$PRIVATE_OUT/quiesce-test"
python3 -B skeleton.py "$PRIVATE_REFERENCE"
```

Compile both GCC commands again with `-DFK_SD_ENABLE_754_WRITE=1` to run
the gated path. The default macro value is zero. The observer test optionally accepts three private files in order, V3.3C and
stock Z8M1 containers and a 0x180000-byte native stock slot. The original
undo-buffer test is host-only. The separate concurrency test explores
two jobs, interleaved admission, service, IRQ, protocol reply and recovery
hazards. It tests a single staging buffer with ROM rollback, including
isolation on failed restore. This finite model assumes exclusive ownership
during the mock copy and a true device completion signal.

### Structural reference

`skeleton.py` takes a private P0, payload or 64-byte-prefixed payload,
pins its payload SHA-256 and imports the project parser. It checks the fixed
intervals against an independent byte mask derived from physical tensor lanes.
Use `--write` to regenerate only the 1,769 structural triples in
`src/fk_spans.inc`. Their packed LE u16 representation is 10,614 bytes,
SHA-256 `7d6a5d53ab4832ce3d9425b9fe5ddbb2acf0d0a75eaeebdbff57d0ea2a8bdf20`.
Each row repeats a skip and a fixed length in halfwords. The table covers
5,658 fixed intervals (111,806 bytes) and 5,748 parameter intervals
(1,428,744 bytes). Adjacent mutable intervals may form one skip.

## Registration and ownership

The builder prechecks the BL at `0x40D6DE54` and B at `0x40803F68`, reserves a 64 KiB RX span
(preferred Unit 29) with 64 zero bytes on each side in stock and parent,
and checks seven B4-0 or ten B4-1 Unit 201 sites in both inputs before edits.
Placement binds each trampoline return and the two PTP callbacks. The image
uses LLVM `-Oz` and fixes the PTP entry at +0x5000 (B4-1 +0x7000). The boot entry preserves the BL link, live registers,
flags and enabled vector state. The tail branch to the original task exit
uses the dead AAPCS64 scratch register IP0. No fixed BSS is allocated.

The boot exit site ran once per tested cold boot. It serializes registration.
A bounded scan of the native task registry checks 64-byte-aligned Pool 0
controls for FKSD, version and matching ID before allocating. This also
suppressed a forced second entry in a disposable guest. This guard assumes
serialized calls, and does not cover concurrent boot tasks or warm restarts.
A failed allocation returns directly to the exit path. A nonpositive create
ID releases the original allocation. A positive ID requires matching descriptor
and registry entries before start. Never release a potentially registered
control. The wrapper's return value cannot confirm execution. Check
`started` and increasing `poll_count` independently.

The task uses processor selector 1, priority 40 and a separate 16 KiB native
stack. The boot task never waits for media or hashes files. FKSDRO sleeps
500 RTOS ticks before every poll and one tick per 16 KiB of payload.
The observer retains its allocation for the boot, including terminal states.
An active B4-1 delay failure requests rollback. B4-0 stops observation.

### B4-0 IPU observation limits

All seven trampolines are assembly only. They use 96 aligned stack bytes,
restore scratch registers and NZCV, never touch SIMD, and replay the original
instruction or tail-branch to the original BL target. The native task
registry lookup is bounded to 768 entries. Only the published, aligned
FKSDRO page in the General pool is eligible. A single exclusive attempt
serializes updates. Contention latches a gap and immediately returns.

| C 1.20 site | Observation |
| --- | --- |
| 40C9AE28 | Check LR minus four against ten known checks in nine callers, including both serial checks. Unknown calls continue and latch a gap. |
| 40C9A87C / 40C9A8C8 | After the event 4/8 driver call, accept a successful A01C producer node, callback 40C8A318, descriptor size A8, index 9 at +1C. |
| 40C9A4B4 | After native association, retire the tracked node serial before callback dispatch. |
| 40C9BC90 / 40C9B940 | Count nonempty native DMA calls targeting the start of the 754 slot after registration. |
| 40C9A694 | Count recovery, invalidate associations and latch a gap. No synthetic completions. |

The pending mask uses the sixteen service-node indices. Compare time-stamped
PTP samples with unchanged submit, completion, reset and DMA counts, a
zero mask and no gap to look for candidate idle periods. `quiesce_waits`
counts polls observing pending work. These observations exclude pre-registration
activity and do not establish device retirement, full producer coverage,
cache coherency or safe ownership. Native descriptor lifetime and mapping
remain hardware assumptions. No code blocks or rejects a submit.

## B4-0 card and state contract

1. BASE → WAIT. Each sample checks global readiness and both dynamic
   volume entries at `0xA04C59740` (stride `0xE0`). Cross-check each +0x70
   status byte with the native query by table index. Empty requires 0 and
   `0x80001003`, mounted requires 1 and success. Only mounted entries need
   a unique, NUL-terminated `A:` or `B:` at +0x10. Invalid or duplicate names
   latch SAFE/MOUNT. Both empty yield another delay.
   Before verification, global not-ready or a change between polls restarts
   the wait for two consistent samples of a nonempty pair. Unknown or
   conflicting slot states still latch SAFE. Any change during a scan or
   read, or after verification, including loss of global readiness, latches
   SAFE. Polling cannot distinguish an empty slot from every
   possible physical insertion in progress, or detect swaps between samples.
2. SCAN. On each ready drive (logical 0 = A, 1 = B) check `SAFE.FLAG` in the
   root, `FWEXT`, `FENESTRA` and `FURRYKON`. Even an empty marker on either
   drive latches SAFE for both. Only the C 1.20 directory lookup miss
   `0x80000010` counts as absent (confirmed on physical Z5II `C 1.20` exFAT
   media; a FAT32 card in either slot fails 8.3 lookup on 4-char `.FLAG` with
   `0x80001001` and safely latches `SAFE`). Open uses flags and attributes zero.
   Handle zero is valid. Each successful open has exactly one close attempt.
3. Require exactly one `FURRYKON/Z5II.REQ` containing one ASCII `1`, followed
   by EOF. No request returns to WAIT. Malformed or competing requests,
   ambiguous I/O and mount changes latch SAFE. A missing model or invalid
   container ends this boot's observation as REJECTED.
4. READ the same drive's `FWEXT/PCNNP754.BIN`. Require 1,540,614 bytes,
   a 64-byte Z8M1 header with little-endian version 1, slot 4, flags 0,
   length `0x1781C6`, payload CRC32, reserved zero, offset `0xB0`, tag 754,
   24 zero bytes and CRC32 over the first 60 bytes. Accumulate positive
   short reads, reject zero progress and trailing bytes. Check payload
   CRC32 and SHA-256 for either stock Airplane or V3.3C, close, then repeat both drives' safety
   and request checks before publishing VERIFIED_READONLY. Verification
   happens at most once per boot. Subsequent safety scans can still latch SAFE.

The ROM reference starts at 0x425F00B0. Pin the preceding 176-byte header
SHA-256 and require a known CRC32 and SHA-256 pair for the installed body.
Stream the candidate through the same comparator as `fk_validate_skeleton`.
Fixed bytes must match ROM. Mutable halfwords must be normal finite FP16
or signed zero. Keep the first failing byte offset (halfword start for
invalid FP16, UINT32_MAX if absent), and finish computing the candidate CRC.
A bad container CRC takes precedence. With valid CRC, errors 14, 15 and
16 indicate fixed mismatch, invalid FP16 and bad ROM respectively. Error
17 is reserved for IPU busy. An unknown SHA with valid structure sets
`skeleton_verified` and ends in REJECTED/SHA. Only known pairs can reach
VERIFIED_READONLY. No candidate is staged for publication.

### Read buffer and DMA

The first 448 payload bytes complete the header sector. Then read 752 full
2 KiB chunks from sector boundaries and a 6-byte tail. After a short read,
complete that chunk with requests below 512 bytes. Yield at each crossed
16 KiB threshold. Before every read, including request and EOF probes, clean
and invalidate all 2 KiB (`dc civac`, `dsb sy`). On return, even on error,
invalidate only (`dc ivac`, `dsb sy`) before consuming data. This assumes
synchronous completion and the firmware's partial-sector CPU copy path
cleaning its writes. The EL1 code uses CTR_EL0.DminLine with a maximum
stride of 64 bytes. Host tests check order. QEMU cannot prove physical
SD DMA coherency.

## RAM diagnostics and remaining gates

The `0x1800` allocation aligns the 4 KiB page and its +0x800 buffer to 2 KiB.
The page starts at the native task
control pointer and carries the following offsets. Read snapshots while the
guest is stopped. The worker owns the SD status and ring. IPU counters have a separate sequence.

| Offset | Field |
| --- | --- |
| 0x000 / 0x040 | Native control and writable descriptor |
| 0x080 | FKSD, version, boot-local generation, state, error, SAFE latch |
| 0x098 | Logical drive mask (A bit 0, B bit 8), hook count for this registration, polls, verified CRC32 |
| 0x0A8 / 0x0C8 | Verified SHA-256 and original allocation pointer |
| 0x0D0 | Events, busy, verified once, started, opens, close attempts, payload bytes, native status |
| 0x100 / 0x200 | Paths, header and candidate digests / SHA workspace |
| 0x280 / 0x300 | Worker telemetry and private IPU counters, projected separately |
| 0x400 | 64 circular records of four u32 fields (poll, state, error, detail) |
| 0x800 | 2 KiB read buffer |

Verification appends CRC32 and eight little-endian digest words to the
ring. On HEADER_CRC failure, event detail contains the computed header
CRC32. On PAYLOAD_CRC or SHA failure it contains the computed payload CRC32.
Verified fields remain zero on rejection and survive wraparound on success. State and error values
are defined in [fk_sd_loader.h](src/fk_sd_loader.h).

## FKB3 v2 protocol

The ordinary-command lookup at cave +0x5000 (B4-1 +0x7000) returns a resident
descriptor 64 bytes later only for `0x94F0`. The builder fills that row's +0x28 and +0x30 callback
pointers after placement. The template digest covers zero placeholders.
The build report also records the actual cave digest, callback addresses and
build tag. Other commands tail-call the original lookup. Native session checks,
dynamic policy and command enumeration are unchanged. A mode may deny this
unadvertised operation.

Send a 16-byte PTP command (type 1) with one u32 parameter `0x464B5344`.
The Data-In body is exactly 4,096 little-endian bytes. All gaps are zero.

| Offset | FKB3 v2 field |
| --- | --- |
| 0x00 | Four u32 values, magic `0x33424B46`, version 2, length 4096, flags |
| 0x10 | u64 General pool tail bytes, valid only with bit 2 |
| 0x18 | Four u32 values, boot step, DMA count, 754 ready, mount ready |
| 0x28 / 0x2C | Raw table[0] and table[1] status bytes, two zero bytes, then physical slot FSMs |
| 0x34 / 0x54 | Project version (32 bytes) and build tag (24 bytes), NUL-terminated ASCII with zero padding |
| 0x80–0xC7 / 0xD0–0xEF / 0x400–0x7FF | Corresponding control fields and ring above, only with bit 0 |
| 0x100 | snapshot_seq, boot_gen, config_gen, media_gen |
| 0x110 | live_gen, commit_count, rollback_count, live_754_crc32 |
| 0x120 | rom_crc32, candidate_crc32, quiesce_waits, blocked_submits |
| 0x130 | gate_state, transition_reason, pending_mask, inflight_peak |
| 0x140 | last_gate_us, max_gate_us, last_copy_us, last_verify_us |
| 0x150 | rollback_pending, last_failure_offset, bytes_written, proof_flags |
| 0x160 | submit_754, complete_754, first_new_job_seq, last_retired_seq |
| 0x170 | dma754_hits, reset_count, alias_faults, snapshot_seq_end |

Header flags are present, changed, pool-valid and v2 telemetry (bits 0–3).
The extension contains 32 little-endian u32 values. Require equal even
sequence words and discard changed samples. The worker and IPU sequences
are both checked around projection. The wire sequence sums both generations.
B4-0 always sets proof bit 8 (write disabled). Bits 5, 6 and 7 are observer
gap, skeleton verified and ROM verified. B4-0 leaves bits 0–4 clear. Its live CRC,
commit, gate duration and copy fields remain zero. Verification time sums
ROM checks and payload processing, excluding VFS calls and explicit yields.
The EL1 counter frequency must be nonzero for a timing result.

The legacy `mount_slot_a` and `mount_slot_b` fields at +0x28 and +0x29
retain raw mount order. Slot 2 alone can show 1,0 there and 0,1 in the
canonical A/B bytes at +0x98 and +0x99.

B4-1 clears bit 8. Bits 0–4 indicate successful staging, valid live
readback, initial byte equality, base restoration and a post-publication
job. Staging proof records validation history, independent of buffer lifetime.
Use rollback_pending and gate state to interpret ACTIVE during recovery.

The tag is `b40-` or `b41-` plus the first eight hex digits of SHA-256 over compact,
sorted JSON of the normalized source digests. Missing or ambiguous registration
clears bit 0 while retaining version and live telemetry. The original allocation
pointer, task structures, scratch space and card data stay private. A second
sample is attempted after a change. Discard a sample with bit 1 set. These
checks cannot guarantee an atomic snapshot. Persistent busy returns `0x2019`,
bad parameters `0x201D`, and buffer or transmit failure `0x2007`.

**Physical Z5II `C 1.20` verification scope**: Single-card exFAT hot-loading
(REQ=`1`/`2`/`3`, Stock Airplane ↔ V3.3C ↔ arbitrary same-skeleton custom model),
142–169 ms LiveView gated writes and hot-eject ROM rollbacks, zero-write Noop
SAFE exit, Pool 0 watermark stability, and Windows WPD `0x94F0` FKB3 v2
diagnostics have been verified on physical Nikon Z5II `C 1.20` hardware.
Simultaneous dual-card stress, sleep/resume cycles, non-exFAT dual-slot edge
cases (keep all inserted cards exFAT or leave the second slot empty), and
firmware versions other than exact `C 1.20` remain outside the verified matrix.
