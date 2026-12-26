# Z5II C 1.20 SD observer and B3.1 read-only PTP diagnostics

Experimental, **offline and QEMU only**. Do not flash. Original FurryKON code under
[CC BY-NC-SA 4.0](../../LICENSE) and [EXCEPTIONS.md](../../EXCEPTIONS.md).
No third-party loader code, firmware image, vendor model or card data is included.

## Build and inspect

Run from the repository root with a local verified stock input and a private
output directory. Windows builds consume the checked-in little-endian word
manifest without invoking a compiler.

```sh
python -B furrykon_cli.py build-z5ii --eg "$STOCK_EG" --out-dir "$PRIVATE_OUT" --with-sd-loader-ro
```

The switch is off by default. It adds the B2 observer and B3 endpoint to the selected Z5II
profile, including model-only if explicitly requested. The underlying profile
still makes its normal offline edits. The observer never changes the installed
model, RANK or card. It does not issue writes to the 754 slot at
`0xA013CC000`, create files, load executable code from a card, or install an
event hook. The firmware build requires `FK_SD_ENABLE_754_WRITE=0`.
Only a hosted test build can include the commit/rollback simulator.

Replace `--verify-source` with `--write` to regenerate the image and update
its pinned cave size and digest with LLVM 21 on Linux or WSL2.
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
```

The test executable optionally accepts two additional local files in order,
a v3.3c Z8M1 container and a stock payload rewrapped as Z8M1. Only the first
is on the target allowlist. The host simulator takes separate slot, payload,
trusted header digest and undo buffers. It changes only the half-open interval
`[0xB0, 0x178276)` in a mock `0x180000` slot and restores it on cancellation
or verification failure. It does not simulate device quiescence.

## Registration and ownership

The builder prechecks the BL at `0x40D6DE54` and B at `0x40803F68`, reserves a 64 KiB RX span
(preferred Unit 29) with 64 zero bytes on each side in stock and parent,
and writes the image and the two branch instructions. B3.1 uses LLVM `-Oz`
to keep the PTP entry at +0x1600. The boot entry preserves the BL link, live registers,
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
A delay error stops observation. No busy fallback is used.

## Card and state contract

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
   `0x80000010` counts as absent. This mapping is based on static analysis,
   pending real-media confirmation. Open uses flags and attributes zero.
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
   CRC32 and full v3.3c SHA-256, close, then repeat both drives' safety
   and request checks before publishing VERIFIED_READONLY. Verification
   happens at most once per boot. Subsequent safety scans can still latch SAFE.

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
guest is stopped. The counters and ring are single-writer diagnostics.

| Offset | Field |
| --- | --- |
| 0x000 / 0x040 | Native control and writable descriptor |
| 0x080 | FKSD, version, boot-local generation, state, error, SAFE latch |
| 0x098 | Logical drive mask (A bit 0, B bit 8), hook count for this registration, polls, verified CRC32 |
| 0x0A8 / 0x0C8 | Verified SHA-256 and original allocation pointer |
| 0x0D0 | Events, busy, verified once, started, opens, close attempts, payload bytes, native status |
| 0x100 / 0x200 | Paths, header and candidate digests / SHA workspace |
| 0x400 | 64 circular records of four u32 fields (poll, state, error, detail) |
| 0x800 | 2 KiB read buffer |

Verification appends CRC32 and eight little-endian digest words to the
ring. On HEADER_CRC failure, event detail contains the computed header
CRC32. On PAYLOAD_CRC or SHA failure it contains the computed payload CRC32.
Verified fields remain zero on rejection and survive wraparound on success. State and error values
are defined in [fk_sd_loader.h](src/fk_sd_loader.h).

## B3 protocol

The ordinary-command lookup at cave +0x1600 returns a resident descriptor at
+0x1640 only for `0x94F0`. The builder fills that row's +0x28 and +0x30 callback
pointers after placement. The template digest covers zero placeholders.
The build report also records the actual cave digest, callback addresses and
build tag. Other commands tail-call the original lookup. Native session checks,
dynamic policy and command enumeration are unchanged. A mode may deny this
unadvertised operation.

Send a 16-byte PTP command (type 1) with one u32 parameter `0x464B5344`.
The Data-In body is exactly 4,096 little-endian bytes. All gaps are zero.

| Offset | FKB3 v1 field |
| --- | --- |
| 0x00 | Four u32 values, magic `0x33424B46`, version 1, length 4096, flags |
| 0x10 | u64 General pool tail bytes, valid only with bit 2 |
| 0x18 | Four u32 values, boot step, DMA count, 754 ready, mount ready |
| 0x28 / 0x2C | Raw table[0] and table[1] status bytes, two zero bytes, then physical slot FSMs |
| 0x34 / 0x54 | Project version (32 bytes) and build tag (24 bytes), NUL-terminated ASCII with zero padding |
| 0x80–0xC7 / 0xD0–0xEF / 0x400–0x7FF | Corresponding control fields and ring above, only with bit 0 |

The legacy `mount_slot_a` and `mount_slot_b` fields at +0x28 and +0x29
retain raw mount order. Slot 2 alone can show 1,0 there and 0,1 in the
canonical A/B bytes at +0x98 and +0x99.

The tag is `b3-` plus the first eight hex digits of SHA-256 over compact,
sorted JSON of the normalized source digests. Missing or ambiguous registration
clears bit 0 while retaining version and live telemetry. The original allocation
pointer, task structures, scratch space and card data stay private. A second
sample is attempted after a change. Discard a sample with bit 1 set. These
checks cannot guarantee an atomic snapshot. Persistent busy returns `0x2019`,
bad parameters `0x201D`, and buffer or transmit failure `0x2007`.

Real USB transfers, Windows driver forwarding, camera mode compatibility,
physical dual-card and removal tests, confirmed native error semantics,
camera lifecycle, task capacity, latency, stack and heap use remain unverified.
B4 remains closed pending verified producer exclusion, full device drain,
window bounds, cache visibility, forced rebinding, recovery and independent
hardware acceptance. A matching digest alone cannot prove device use.
