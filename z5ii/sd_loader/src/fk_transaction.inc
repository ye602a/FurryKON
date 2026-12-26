/* FurryKON | CC BY-NC-SA 4.0 with EXCEPTIONS.md
 * B4-1 worker only. No filesystem or allocator calls while CLOSED. */
#define LOAD(field) __atomic_load_n(&(field), __ATOMIC_ACQUIRE)
#define CLOSED (1u << 31)
/* 0..768 reservations in a usable epoch. Bit 30 marks permanently
 * discarded accounting, never a valid empty snapshot. Only the worker
 * can retire a tainted epoch and it can never reopen an isolated gate. */
#define RETIRED (1u << 30)
#ifdef FK_SD_HOST_SIM
#define ROM_BODY fk_test_rom
#define NC_BODY (fk_test_slot + FK_HEADER)
#else
#define ROM_BODY ((const uint8_t *)0x425f00b0)
#define NC_BODY ((uint8_t *)0xa013cc0b0)
#endif

static int headers_ok(void)
{
#ifdef FK_SD_HOST_SIM
    if (fk_test_digest) return equal(fk_test_slot, ROM_BODY - FK_HEADER, FK_HEADER);
#endif
    return valid_header(ROM_BODY) && valid_header(NC_BODY);
}

/* Only a known base or an exact candidate is a valid starting slot. */
static int compare_live(struct fk_control *c)
{
    if (!fk_boot_ready() || !headers_ok()) return -1;
    int same = equal(NC_BODY, c->staging_raw, FK_PAYLOAD);
    if (!same && !equal(NC_BODY, ROM_BODY, FK_PAYLOAD)) return -1;
    if (same) {
        c->telemetry.live_754_crc32 = fk_crc32(NC_BODY, FK_PAYLOAD);
        if (c->telemetry.live_754_crc32 != c->candidate_crc) return -1;
        c->telemetry.proof_flags |= FK_SAME_BYTES;
    }
    return same;
}

#ifndef FK_SD_HOST_SIM
static int empty_head(uintptr_t address)
{
    const volatile uintptr_t *head = (const volatile uintptr_t *)address;
    return head[0] == address && head[1] == address;
}

/* Bounded doubly-linked pool walk. Check bounds, stride and reverse link
 * before dereferencing any node. Never read MMIO. */
static int walk_pool(uintptr_t head, uintptr_t first, unsigned stride,
                     unsigned max_count, uint32_t *out_count)
{
    uintptr_t prev = head;
    unsigned n = 0;
    for (; n <= max_count; ++n) {
        uintptr_t next = *(const volatile uintptr_t *)prev;
        if (next == head) {
            if (((const volatile uintptr_t *)head)[1] != prev) return 0;
            *out_count = n;
            return 1;
        }
        if (n == max_count || next - first >= stride * max_count ||
            (next - first) % stride ||
            ((const volatile uintptr_t *)next)[1] != prev) return 0;
        prev = next;
    }
    return 0;
}

static int all_free(uintptr_t head, uintptr_t first, unsigned stride, unsigned count)
{
    uint32_t n = 0;
    return walk_pool(head, first, stride, count, &n) && n == count;
}

/* C 1.20 40C9A5E0 sends boot handshake cmd=5 (len=0xa8, assoc=NULL) via
 * 40C0C3F0, and 40C9A598 skips 40C0C34C on cmd<0x81 reply, permanently
 * orphaning 1 driver node from 0xA02DAF0F8 (128->127) or leaving that
 * boot cmd=5 node in EFC0. Require zero active inference/producer nodes
 * in EFC0 and a valid, stable 120..128-node free list in F0F8. */
static int efc0_idle(uint32_t *boot_nodes)
{
    uintptr_t head = 0xa02daefc0, first = 0xa02daf110, prev = head;
    unsigned n = 0;
    for (; n <= 2; ++n) {
        uintptr_t next = *(const volatile uintptr_t *)prev;
        if (next == head) {
            if (((const volatile uintptr_t *)head)[1] != prev) return 0;
            *boot_nodes = n;
            return 1;
        }
        if (n == 2 || next - first >= 0x38u * 128u || (next - first) % 0x38u ||
            ((const volatile uintptr_t *)next)[1] != prev) return 0;
        uint32_t cmd = *(const volatile uint32_t *)(next + 28);
        uint32_t len = *(const volatile uint32_t *)(next + 40);
        uintptr_t assoc = *(const volatile uintptr_t *)(next + 48);
        if (cmd != 5u || len != 0xa8u || assoc != 0u) return 0;
        prev = next;
    }
    return 0;
}
#endif

static uint32_t queues_diag(uint32_t *drv_free_out)
{
#ifdef FK_SD_HOST_SIM
    *drv_free_out = 127;
    if (fk_test_queue_fail_mask) return fk_test_queue_fail_mask & 0x1ffu;
    return fk_test_queues_idle ? 0u : 0x1ffu;
#else
    uint32_t bits = 0, boot_nodes = 0, drv_free = 0;
    if (!empty_head(0xa02fbaa80)) bits |= 1u << 0;
    if (!empty_head(0xa02fbaa98)) bits |= 1u << 1;
    if (!empty_head(0xa02fbaab0)) bits |= 1u << 2;
    if (!empty_head(0xa02daf0e0)) bits |= 1u << 3;
    if (!efc0_idle(&boot_nodes)) bits |= 1u << 4;
    if (!empty_head(0xa02daefa8)) bits |= 1u << 5;
    if (*(const volatile uint32_t *)0xa02daefd8 !=
        *(const volatile uint32_t *)0xa02daefdc) bits |= 1u << 6;
    if (!all_free(0xa02fbaac8, 0xa02fbaae0, 0x48, 16)) bits |= 1u << 7;
    if (!walk_pool(0xa02daf0f8, 0xa02daf110, 0x38, 128, &drv_free) ||
        drv_free < 126u || drv_free > 128u || drv_free + boot_nodes > 128u)
        bits |= 1u << 8;
    *drv_free_out = drv_free;
    return bits;
#endif
}

static int healthy(struct fk_control *c)
{
    return !LOAD(c->ipu.gap) && LOAD(c->ipu.dma) == c->baseline_dma &&
           LOAD(c->ipu.resets) == c->baseline_reset && fk_boot_ready();
}

static uint32_t quiet_check(struct fk_control *c, uint32_t seq, uint32_t *drv_free_out)
{
    struct fk_ipu *p = &c->ipu;
    uint32_t diag = queues_diag(drv_free_out);
    uint32_t gw = LOAD(p->gate_word);
    uint32_t svc = LOAD(p->service);
    uint32_t res = gw & 0x7fffffffu;
    if (res > 0xfffu) res = 0xfffu;
    if (svc > 0x7fu) svc = 0x7fu;
    diag |= (svc << 9) | (res << 16);
    if (LOAD(p->pending)) diag |= 1u << 28;
    if (LOAD(p->submits) != LOAD(p->completes)) diag |= 1u << 29;
    if ((seq & 1u) || !(gw & CLOSED) || LOAD(p->service) || seq != LOAD(p->seq))
        diag |= 1u << 30;
    if (!healthy(c)) diag |= 1u << 31;
    return diag;
}

static int quiet(struct fk_control *c, uint32_t seq)
{
    uint32_t drv_free = 0;
    return quiet_check(c, seq, &drv_free) == 0u;
}

static int media_present(struct fk_control *c, const struct fk_rom *api)
{
    unsigned mask = 0;
    for (unsigned i = 0; i < 2; ++i) {
        const volatile uint8_t *v = api->vol_table + i * FK_VOL_STRIDE;
        if (!v[FK_VOL_STATUS]) continue;
        unsigned bit = v[FK_VOL_NAME] == 'A' ? 1 : v[FK_VOL_NAME] == 'B' ? 256 : 0;
        if (v[FK_VOL_STATUS] != 1 || !bit || (mask & bit) ||
            v[FK_VOL_NAME+1] != ':' || v[FK_VOL_NAME+2]) return 0;
        mask |= bit;
    }
    return *api->ready && mask == c->slot_states;
}

static void reopen(struct fk_control *c, uint64_t start)
{
    struct fk_telemetry *t = &c->telemetry;
    t->gate_state = FK_OPEN;
    __atomic_fetch_and(&c->ipu.gate_word, ~CLOSED, __ATOMIC_RELEASE);
    t->last_gate_us = elapsed_us(ticks() - start);
    if (t->last_gate_us > t->max_gate_us) t->max_gate_us = t->last_gate_us;
}

static int drain(struct fk_control *c, const struct fk_rom *api, uint64_t *start)
{
    struct fk_telemetry *t = &c->telemetry;
    struct fk_ipu *p = &c->ipu;
    c->quiet_diag = 0;
    for (unsigned i = 0; LOAD(p->pending); ++i) {
        if (!t->rollback_pending && !media_present(c, api)) return FK_CHANGED;
        if (!healthy(c) || i >= 12 || api->delay(1)) {
            uint32_t dummy = 0;
            c->quiet_diag = quiet_check(c, LOAD(p->seq), &dummy);
            return FK_BUSY_IPU;
        }
        ++t->quiesce_waits;
    }
    if (!t->rollback_pending && !media_present(c, api)) return FK_CHANGED;
    if (!healthy(c)) {
        uint32_t dummy = 0;
        c->quiet_diag = quiet_check(c, LOAD(p->seq), &dummy);
        return FK_BUSY_IPU;
    }
    uint32_t old = LOAD(p->gate_word);
    if ((old & (CLOSED | RETIRED)) || !__atomic_compare_exchange_n(&p->gate_word, &old, old | CLOSED,
            1, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
        uint32_t dummy = 0;
        c->quiet_diag = quiet_check(c, LOAD(p->seq), &dummy);
        return FK_BUSY_IPU;
    }
    *start = ticks();
    t->gate_state = FK_DRAINING;
    int error = FK_BUSY_IPU;
    uint32_t previous = UINT32_MAX, prev_drv_free = UINT32_MAX;
    for (unsigned i = 0; i < 120; ++i) {
        if (!t->rollback_pending && !media_present(c, api)) {
            error = FK_CHANGED;
            break;
        }
        uint32_t seq = LOAD(p->seq), drv_free = 0;
        uint32_t diag = quiet_check(c, seq, &drv_free);
        if (!healthy(c) || elapsed_us(ticks() - *start) >= 120000) {
            c->quiet_diag = diag ? diag : (1u << 30);
            break;
        }
        if (!diag) {
            if (seq == previous && drv_free == prev_drv_free) {
                c->quiet_diag = 0;
                t->gate_state = FK_CLOSED_IDLE;
                return FK_OK;
            }
            c->quiet_diag = (previous != UINT32_MAX && drv_free != prev_drv_free)
                            ? (1u << 8) : (1u << 30);
            previous = seq;
            prev_drv_free = drv_free;
        } else {
            c->quiet_diag = diag;
            previous = UINT32_MAX;
            prev_drv_free = UINT32_MAX;
        }
        ++t->quiesce_waits;
        if (api->delay(1)) break;
    }
    reopen(c, *start);
    return error;
}

/* Two four-bit steps per byte with the same reflected polynomial as fk_crc32.
 * Keep the NC gate short without assuming an optional CPU CRC extension. */
static inline uint32_t readback_crc(uint32_t crc, uint8_t value)
{
    static const uint32_t table[16] = {
        0, 0x1db71064, 0x3b6e20c8, 0x26d930ac,
        0x76dc4190, 0x6b6b51f4, 0x4db26158, 0x5005713c,
        0xedb88320, 0xf00f9344, 0xd6d6a3e8, 0xcb61b38c,
        0x9b64c2b0, 0x86d3d2d4, 0xa00ae278, 0xbdbdf21c
    };
    crc ^= value;
    crc = table[crc & 15] ^ (crc >> 4);
    return table[crc & 15] ^ (crc >> 4);
}

/* Volatile NC accesses, including the six-byte tail. Never touch the WB
 * alias. Calculate the readback CRC from the very bytes compared. */
typedef uint64_t bulk_word __attribute__((may_alias));
static int nc_equals_rom(void)
{
    const volatile uint8_t *nc = NC_BODY;
    const uint8_t *rom = ROM_BODY;
    unsigned i = 0;
    for (; i + 8 <= FK_PAYLOAD; i += 8) {
        if (*(const volatile bulk_word *)(nc + i) != *(const bulk_word *)(rom + i)) return 0;
    }
    for (; i < FK_PAYLOAD; ++i) {
        if (nc[i] != rom[i]) return 0;
    }
    return 1;
}

static int noop_matches_rom(struct fk_control *c)
{
    return !c->telemetry.live_gen &&
           c->telemetry.live_754_crc32 == c->telemetry.rom_crc32 &&
           healthy(c) && headers_ok() && nc_equals_rom();
}

static void isolate_unhealthy(struct fk_control *c, int why)
{
    struct fk_telemetry *t = &c->telemetry;
    uint32_t dummy = 0;
    c->quiet_diag = quiet_check(c, LOAD(c->ipu.seq), &dummy) | (1u << 31);
    t->proof_flags &= ~(FK_LIVE_READBACK_VALID | FK_JOB_AFTER_PUBLISH);
    t->rollback_pending = 1;
    t->gate_state = FK_GATE_FAULT_ISOLATED;
    t->transition_reason = FK_VERIFY_FAIL;
    c->activated = 0;
    record(c, FK_FAULT_ISOLATED, why);
}

static int transfer(struct fk_control *c, const uint8_t *source, uint32_t expected)
{
    struct fk_telemetry *t = &c->telemetry;
    volatile uint8_t *dst = NC_BODY;
    uint64_t begin_copy = ticks();
    unsigned i = 0;
    for (; i + 8 <= FK_PAYLOAD; i += 8)
        *(volatile bulk_word *)(dst+i) = *(const bulk_word *)(source+i);
    for (; i < FK_PAYLOAD; ++i) dst[i] = source[i];
#ifdef FK_SD_HOST_SIM
    fk_test_after_write();
#else
    __asm__ volatile("dsb sy" ::: "memory");
#endif
    t->last_copy_us = elapsed_us(ticks() - begin_copy);
    t->bytes_written = FK_PAYLOAD;
    uint32_t crc = ~0u, failure = UINT32_MAX;
    for (i = 0; i + 8 <= FK_PAYLOAD; i += 8) {
        bulk_word got = *(const volatile bulk_word *)(dst + i);
        bulk_word exp = *(const bulk_word *)(source + i);
        if (got != exp && failure == UINT32_MAX) {
            bulk_word diff = got ^ exp;
            unsigned b = 0;
            while (!(diff & 0xffu)) { diff >>= 8; ++b; }
            failure = i + b;
        }
        for (unsigned b = 0; b < 8; ++b) {
            crc = readback_crc(crc, (uint8_t)got);
            got >>= 8;
        }
    }
    for (; i < FK_PAYLOAD; ++i) {
        uint8_t value = dst[i];
        if (value != source[i] && failure == UINT32_MAX) failure = i;
        crc = readback_crc(crc, value);
    }
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    t->live_754_crc32 = ~crc;
    if (failure != UINT32_MAX) t->last_failure_offset = failure;
    return failure == UINT32_MAX && ~crc == expected && headers_ok();
}

static void rollback(struct fk_control *c, const struct fk_rom *api, int why,
                     int closed, uint64_t start)
{
    struct fk_telemetry *t = &c->telemetry;
    if (!t->rollback_pending) c->rollback_error = why;
    t->rollback_pending = 1;
    t->transition_reason = FK_ROLLBACK_REQ;
    c->last_err = c->rollback_error;
    if (!closed && drain(c, api, &start)) return;
    t->gate_state = FK_RESTORING;
    t->proof_flags &= ~(FK_LIVE_READBACK_VALID | FK_JOB_AFTER_PUBLISH);
    uint32_t seq = LOAD(c->ipu.seq);
    if (!quiet(c, seq) || !transfer(c, ROM_BODY, t->rom_crc32) ||
        !quiet(c, seq)) {
        t->gate_state = FK_GATE_FAULT_ISOLATED;
        record(c, FK_FAULT_ISOLATED, FK_READBACK_FAILED);
        t->transition_reason = FK_VERIFY_FAIL;
        return;
    }
    ++t->rollback_count;
    ++t->live_gen;
    t->proof_flags |= FK_BASE_RESTORED | FK_LIVE_READBACK_VALID;
    t->rollback_pending = 0;
    c->activated = 0;
    reopen(c, start);
    record(c, FK_SAFE, c->rollback_error);
}

static int publish(struct fk_control *c, const struct fk_rom *api, int same)
{
    struct fk_telemetry *t = &c->telemetry;
    if (same && (uint8_t)c->request != '2' && healthy(c)) {
        t->proof_flags |= FK_LIVE_READBACK_VALID;
        return 1;
    }
    uint64_t start;
    int error = drain(c, api, &start);
    if (!error) {
        uint32_t seq = LOAD(c->ipu.seq);
        if (!headers_ok()) error = FK_ROM_MISMATCH;
        else if (!media_present(c, api)) error = FK_CHANGED;
        else {
            uint32_t drv_free = 0;
            uint32_t diag = quiet_check(c, seq, &drv_free);
            if (diag || elapsed_us(ticks() - start) >= 120000) {
                c->quiet_diag = diag ? diag : (1u << 30);
                error = FK_BUSY_IPU;
            }
        }
        if (!error) {
            t->gate_state = FK_WRITING;
            if (!transfer(c, c->staging_raw, c->candidate_crc) || !quiet(c, seq))
                error = FK_READBACK_FAILED;
            else if (!media_present(c, api)) error = FK_CHANGED;
            if (error) {
                rollback(c, api, error, 1, start);
                return 0;
            }
            ++t->live_gen;
            ++t->commit_count;
            t->first_new_job_seq = LOAD(c->ipu.submits) + 1;
            t->proof_flags |= FK_LIVE_READBACK_VALID;
        }
        reopen(c, start);
    }
    if (!error) return 1;
    if (error == FK_BUSY_IPU) {
        c->busy_backoff = 4;
        record(c, FK_WAIT, error);
        t->transition_reason = FK_GATE_BUSY;
    } else record(c, error == FK_CHANGED ? FK_SAFE : FK_REJECTED, error);
    return 0;
}
