/* FurryKON | CC BY-NC-SA 4.0 with EXCEPTIONS.md */
#include "fk_sd_loader.h"

enum { PRESENT = 1, CHANGED = 2, POOL_VALID = 4, OK = 0x2001, BUSY = 0x2019 };
_Static_assert(sizeof(FK_PROJECT_VERSION) <= 32 && sizeof(FK_BUILD_TAG) <= 24,
               "FKB3 strings must include a terminator");

#ifdef FK_SD_HOST_SIM
#define LIVE(type, address, simulated) (simulated)
#else
#define LIVE(type, address, simulated) (*(const volatile type *)(address))
#endif

static void project(uint8_t *out, const volatile void *src, unsigned size)
{
    const volatile uint8_t *in = src;
    for (unsigned i = 0; i < size; ++i) out[i] = in[i];
}

static int pool_ok(uintptr_t base, uint32_t bytes)
{
    if (!base || bytes < 0x30 || base > UINTPTR_MAX - bytes) return 0;
#ifndef FK_SD_HOST_SIM
    /* Bound even a corrupt runtime pool record to the C 1.20 General region. */
    if (base < 0xa1702b000 || base + bytes > 0xa17b2b000) return 0;
#endif
    return 1;
}

#if FK_SD_ENABLE_754_WRITE
uint64_t fk_pool_tail(void)
{
    uintptr_t base = *fk_api.pool_base;
    uint32_t bytes = *fk_api.pool_bytes;
    uintptr_t handle = LIVE(uintptr_t, 0xa033664e0, fk_test_handle);
    if (!pool_ok(base, bytes) || (handle & 7) || handle < base ||
        handle - base > bytes - 0x30) return 0;
    uint64_t remaining = *(const volatile uint64_t *)(handle + 0x10);
#ifndef FK_SD_HOST_SIM
    if (remaining > bytes) return 0;
#endif
    return remaining;
}

int fk_boot_ready(void)
{
    return LIVE(uint32_t, 0xa03057e18, fk_test_live[0]) == 20 &&
           LIVE(uint32_t, 0xa02fbd820, fk_test_live[1]) == 15 &&
           LIVE(uint32_t, 0xa028139f4, fk_test_live[2]) == 1;
}
#endif

static const volatile struct fk_control *find_control(uintptr_t base, uint32_t bytes)
{
    const volatile struct fk_control *found = NULL;
    if (!pool_ok(base, bytes) || bytes < sizeof(*found)) return NULL;
    for (unsigned i = 1; i <= 768; ++i) {
        if (fk_api.registry[2*i] != i) continue;
        uintptr_t p = fk_api.registry[2*i+1];
        if ((p & 63) || p < base || p - base > bytes - sizeof(*found)) continue;
        const volatile struct fk_control *c = (const volatile struct fk_control *)p;
        if (c->id != (int32_t)i || c->registered_id != i ||
            c->magic != FK_MAGIC || c->version != 1) continue;
        unsigned j = 0;
        while (j < sizeof("FKSDRO") && c->name[j] == "FKSDRO"[j]) ++j;
        if (j != sizeof("FKSDRO")) continue;
        if (found) return NULL;
        found = c;
    }
    return found;
}

static int mount_changed(const struct fk_fkb3 *b)
{
    return b->mount_ready != *fk_api.ready || b->slot_a != fk_api.vol_table[FK_VOL_STATUS] ||
           b->slot_b != fk_api.vol_table[FK_VOL_STRIDE + FK_VOL_STATUS] ||
           b->fsm_a != LIVE(uint32_t, 0xa035b152c, fk_test_live[3]) ||
           b->fsm_b != LIVE(uint32_t, 0xa035b1594, fk_test_live[4]);
}

/* Two bounded attempts, never take ownership of busy. An unstable sample
 * is advisory only. Never publish a projection after loss of registration. */
uint32_t fk_build_fkb3_snapshot(struct fk_fkb3 *b)
{
    for (unsigned attempt = 0; attempt < 2; ++attempt) {
        for (unsigned i = 0; i < sizeof(*b); ++i) ((uint8_t *)b)[i] = 0;
        b->magic = 0x33424b46;
        b->version = 2;
        b->flags = 8;
        b->telemetry.proof_flags = FK_BUILD_PROOF;
        b->length = sizeof(*b);
        project((uint8_t *)b->project_version, FK_PROJECT_VERSION, sizeof(FK_PROJECT_VERSION));
        project((uint8_t *)b->build_tag, FK_BUILD_TAG, sizeof(FK_BUILD_TAG));
        uintptr_t base = *fk_api.pool_base;
        uint32_t bytes = *fk_api.pool_bytes;
        uintptr_t handle = LIVE(uintptr_t, 0xa033664e0, fk_test_handle);
        if (pool_ok(base, bytes) && !(handle & 7) && handle >= base &&
            handle - base <= bytes - 0x30) {
            b->tail_free = *(const volatile uint64_t *)(handle + 0x10);
            b->flags |= POOL_VALID;
        }
        b->boot_step = LIVE(uint32_t, 0xa03057e18, fk_test_live[0]);
        b->dma_count = LIVE(uint32_t, 0xa02fbd820, fk_test_live[1]);
        b->ready_754 = LIVE(uint32_t, 0xa028139f4, fk_test_live[2]);
        b->mount_ready = *fk_api.ready;
        b->slot_a = fk_api.vol_table[FK_VOL_STATUS];
        b->slot_b = fk_api.vol_table[FK_VOL_STRIDE + FK_VOL_STATUS];
        b->fsm_a = LIVE(uint32_t, 0xa035b152c, fk_test_live[3]);
        b->fsm_b = LIVE(uint32_t, 0xa035b1594, fk_test_live[4]);

        const volatile struct fk_control *c = find_control(base, bytes);
        if (!c) return OK;
        if (__atomic_load_n(&c->busy, __ATOMIC_ACQUIRE)) continue;
        const volatile struct fk_ipu *ipu = &c->ipu;
        uint32_t seq = __atomic_load_n(&ipu->seq, __ATOMIC_ACQUIRE);
        uint32_t gap = __atomic_load_n(&ipu->gap, __ATOMIC_ACQUIRE);
        uint32_t worker = __atomic_load_n(&c->telemetry.snapshot_seq, __ATOMIC_ACQUIRE);
        if ((seq | worker) & 1) continue;
        uint32_t polls = c->poll_count, events = c->events, state = c->state;
        uint32_t error = c->last_err, slots = c->slot_states;
        uint32_t opens = c->opened, closes = c->closed, read = c->bytes_read;
        __atomic_thread_fence(__ATOMIC_ACQUIRE);
        /* Explicit public ranges only. Neither private scratch nor node IDs cross. */
        project(b->status, &c->magic, sizeof(b->status));
        project(b->counters, &c->events, sizeof(b->counters));
        project(b->ring, c->ring, sizeof(b->ring));
        struct fk_telemetry *t = &b->telemetry;
        project((uint8_t *)t, &c->telemetry, sizeof(*t));
        t->snapshot_seq = t->snapshot_seq_end = worker + seq;
        t->proof_flags |= FK_BUILD_PROOF | (gap ? FK_OBSERVER_GAP : 0);
#if FK_SD_ENABLE_754_WRITE
        t->blocked_submits = __atomic_load_n(&ipu->blocked, __ATOMIC_ACQUIRE);
#endif
        t->pending_mask = ipu->pending;
        t->inflight_peak = ipu->peak;
        t->submit_754 = ipu->submits;
        t->complete_754 = ipu->completes;
        t->last_retired_seq = ipu->retired;
        t->dma754_hits = ipu->dma;
        t->reset_count = ipu->resets;
        if (ipu->reason && seq != c->sampled_ipu_seq &&
            (!FK_SD_ENABLE_754_WRITE || !t->rollback_pending))
            t->transition_reason = ipu->reason;
#ifdef FK_SD_HOST_SIM
        fk_test_after_copy();
#endif
        __atomic_thread_fence(__ATOMIC_ACQUIRE);
        if (base != *fk_api.pool_base || bytes != *fk_api.pool_bytes ||
            find_control(base, bytes) != c) {
            if (!attempt) continue;
            for (unsigned i = 0x80; i < 0x800; ++i) ((uint8_t *)b)[i] = 0;
            b->telemetry.proof_flags = FK_BUILD_PROOF;
            b->flags |= CHANGED;
            return OK;
        }
        int changed = polls != c->poll_count || events != c->events || state != c->state ||
                      error != c->last_err || slots != c->slot_states || opens != c->opened ||
                      closes != c->closed || read != c->bytes_read || mount_changed(b);
        __atomic_thread_fence(__ATOMIC_ACQUIRE);
#if FK_SD_ENABLE_754_WRITE
        if (t->blocked_submits != __atomic_load_n(&ipu->blocked, __ATOMIC_ACQUIRE)) continue;
#endif
        if (__atomic_load_n(&c->busy, __ATOMIC_ACQUIRE) ||
            seq != __atomic_load_n(&ipu->seq, __ATOMIC_ACQUIRE) ||
            gap != __atomic_load_n(&ipu->gap, __ATOMIC_ACQUIRE) ||
            worker != __atomic_load_n(&c->telemetry.snapshot_seq, __ATOMIC_ACQUIRE) ||
            b->counters[4] || b->counters[5] || b->counters[6] || b->counters[7]) continue;
        if (changed && !attempt) continue;
        b->flags |= PRESENT | (changed ? CHANGED : 0);
        return OK;
    }
    return BUSY;
}

#ifndef FK_SD_HOST_SIM
struct command {
    uint32_t length;
    uint16_t type, code;
    uint32_t tid, p1;
};
_Static_assert(sizeof(struct command) == 16, "PTP command ABI");

static void respond(const struct command *r, uint32_t code, uint32_t mode)
{
    typedef void (*response)(const struct command *, uint32_t, uint32_t, void *, uint32_t);
    ((response)0x4080423c)(r, code, 0, NULL, mode);
}

int fk_ptp_check(const void *descriptor, const struct command *r)
{
    (void)descriptor;
    if (r->length == 16 && r->type == 1 && r->code == 0x94f0 && r->p1 == 0x464b5344)
        return 1;
    respond(r, 0x201d, 2);
    return 0;
}

int fk_ptp_exec(const void *descriptor, const struct command *r)
{
    (void)descriptor;
    typedef struct fk_fkb3 *(*buffer)(void);
    typedef uint32_t (*capacity)(void);
    typedef uint32_t (*send_data)(const struct command *, struct fk_fkb3 *, uint32_t, uint32_t);
    struct fk_fkb3 *b = ((buffer)0x4080414c)();
    /* Native getter adds the 12-byte container header even to a null base. */
    if ((uintptr_t)b > 12 && ((capacity)0x40804188)() >= sizeof(*b)) {
        if (fk_build_fkb3_snapshot(b) == BUSY) {
            respond(r, BUSY, 2);
            return 0;
        }
        if (((send_data)0x4080452c)(r, b, sizeof(*b), UINT32_MAX) & 1) {
            respond(r, OK, 0);
            return 1;
        }
    }
    respond(r, 0x2007, 1);
    return 0;
}
#endif
