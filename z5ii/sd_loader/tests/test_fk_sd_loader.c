/* FurryKON | CC BY-NC-SA 4.0 with EXCEPTIONS.md */
#include "fk_sd_loader.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "case %u line %d: %s\n", \
                                      cases + 1, __LINE__, #x); exit(1); } } while (0)
static unsigned cases;
static _Alignas(FK_CHUNK) struct fk_control control;
static uint8_t file[64 + FK_PAYLOAD + 1], digest[32], volumes[2 * FK_VOL_STRIDE];
#define STATUS(i) volumes[(i) * FK_VOL_STRIDE + FK_VOL_STATUS]
#define NAME(i) ((char *)volumes + (i) * FK_VOL_STRIDE + FK_VOL_NAME)
static uint32_t ready;
static _Alignas(8) uint8_t rom[FK_SLOT];
#if FK_SD_ENABLE_754_WRITE
#define SUCCESS FK_ACTIVE
_Alignas(8) uint8_t fk_test_slot[FK_SLOT];
int fk_test_queues_idle;
uint32_t fk_test_queue_fail_mask;
static int damage, damage_offset = FK_PAYLOAD - 1, outstanding, fail_stage, cancel_gate, writes;
static uint64_t tail_record[8];
void fk_test_after_write(void)
{
    CHECK(control.ipu.gate_word == (1u << 31) && !control.safe_latched);
    ++writes;
    if (damage) {
        fk_test_slot[FK_HEADER + damage_offset] ^= 1;
        --damage;
    }
}
#else
#define SUCCESS FK_VERIFIED_READONLY
#endif
static uintptr_t registry[2*769], base;
static uint8_t pool[FK_ALLOC+1];
static uint32_t pool_bytes = sizeof(pool);
static int oom, create_error, released, started, allocs;
static struct {
    unsigned requests, flags, paths, fail_open, opens, closes, fail_close;
    unsigned bytes, limit, offset, zero, reads, fail_read, bad_count;
    int remove, reenter, late, delay_error, missing, disagree, change_during_scan;
    const char *req;
    const uint8_t *active;
    unsigned size, models, pre, post, delays, full_chunks, initial, tail, invalid_mid;
} fs;

static void *allocate(uint32_t size, uint32_t id)
{
#if FK_SD_ENABLE_754_WRITE
    if (size == 1540608) {
        CHECK(!id && !outstanding && !(control.ipu.gate_word >> 31));
        if (fail_stage) return NULL;
        ++outstanding;
        return malloc(size);
    }
#endif
    CHECK(size == FK_ALLOC && !id);
    allocs++;
    return oom ? NULL : pool + 1;
}

static void release(void *raw)
{
#if FK_SD_ENABLE_754_WRITE
    if (raw != pool + 1) {
        CHECK(raw == control.staging_raw && outstanding == 1);
        free(raw);
        --outstanding;
        return;
    }
#endif
    CHECK(raw == pool + 1);
    released++;
}

static void create(void *t, fk_task entry, void *d)
{
    struct fk_control *c = t;
    CHECK(d == c->descriptor && entry == fk_worker);
    CHECK(!((uintptr_t)c->buffer & (FK_CHUNK - 1)) && c->raw == base + 1);
    CHECK(c->priority == 40 && c->proc == 1 && c->stack == 0x4000 && !strcmp(c->name,"FKSDRO"));
    if (create_error == 1) { c->id = -1; return; }
    c->id = 43;
    registry[87] = (uintptr_t)c;
    if (!create_error) c->registered_id = 43;
}

static void start(void *t, void *arg)
{
    CHECK(t == arg && (uintptr_t)t == registry[87]);
    started++;
}

static int32_t status(uint32_t i)
{
    if (!ready) return (int32_t)0x80001005u;
    if (fs.disagree || STATUS(i) > 1) return -1;
    return STATUS(i) ? 0 : FK_EMPTY;
}

static int32_t open_ro(const char *p, uint32_t mode, uint32_t attr)
{
    CHECK(!fs.active && !mode && !attr);
    unsigned drive = p[0] - 'A';
    CHECK(drive < 2 && p[1]==':' && p[2]=='\\');
    CHECK((STATUS(0) && *NAME(0) == p[0]) || (STATUS(1) && *NAME(1) == p[0]));
    if (++fs.opens == fs.fail_open) return (int32_t)0x80005011u;
    if (fs.change_during_scan) STATUS(1) = 1;
    fs.offset = 0;
    if (!strcmp(p+3,"FURRYKON\\Z5II.REQ")) {
        if (!(fs.requests & (1u << drive))) return FK_MISSING;
        fs.active = (const uint8_t *)fs.req;
        fs.size = strlen(fs.req);
    } else if (!strcmp(p+3,"FWEXT\\PCNNP754.BIN")) {
        CHECK(fs.requests == (1u << drive));
        if (fs.missing) return FK_MISSING;
        fs.models++;
        fs.active = file;
        fs.size = fs.bytes;
    } else {
        const char *names[] = {"SAFE.FLAG", "FWEXT\\SAFE.FLAG", "FENESTRA\\SAFE.FLAG",
                               "FURRYKON\\SAFE.FLAG"};
        unsigned i = 0;
        while (i < 4 && strcmp(p+3,names[i])) i++;
        CHECK(i < 4);
        unsigned bit = 1u << (drive*4+i);
        fs.paths |= bit;
        if (!(fs.flags & bit)) return FK_MISSING;
        fs.active = (const uint8_t *)"";
        fs.size = 0;
    }
    return 0; /* fd zero is a valid handle */
}

static int32_t close_ro(int32_t fd)
{
    CHECK(!fd && fs.active);
    fs.active = NULL;
    return ++fs.closes == fs.fail_close ? -1 : 0;
}

void fk_test_cache(const uint8_t *buffer, int before)
{
    CHECK(buffer == control.buffer && fs.active);
    if (before) {
        CHECK(fs.pre == fs.reads && fs.post == fs.reads);
        ++fs.pre;
    } else {
        CHECK(fs.pre == fs.reads && fs.post + 1 == fs.reads);
        ++fs.post;
    }
}

static int32_t read_ro(int32_t fd, void *p, uint32_t n, uint32_t *got)
{
    CHECK(!fd && fs.active && n && n <= FK_CHUNK);
    CHECK(fs.pre == fs.reads + 1 && fs.post == fs.reads);
    if (n >= 512) CHECK(p == control.buffer && !(fs.offset & 511));
    if (fs.active == file && fs.limit == FK_CHUNK && fs.size == 64 + FK_PAYLOAD) {
        if (fs.offset == 64) {
            CHECK(n == 448 && p == control.buffer);
            ++fs.initial;
        } else if (fs.offset >= 512 && fs.offset < fs.size) {
            unsigned left = fs.size - fs.offset;
            CHECK(n == (left < FK_CHUNK ? left : FK_CHUNK));
            if (n == FK_CHUNK) ++fs.full_chunks;
            else fs.tail = n;
        }
    }
    if (++fs.reads == fs.fail_read) return -2;
    if (fs.reads == fs.bad_count) { *got = n+1; return 0; }
    if (fs.reads == fs.zero) { *got = 0; return 0; }
    if (fs.active == file && fs.offset > 4096) {
        if (fs.invalid_mid) *NAME(0) = 'X';
        if (fs.remove) STATUS(0) = 0;
        if (fs.late) fs.flags = 2;
        if (fs.reenter) {
            fs.reenter = 0;
            fk_poll(&control, &fk_api);
            CHECK(control.poll_count == 2);
        }
    }
    if (n > fs.limit) n = fs.limit;
    if (n > fs.size - fs.offset) n = fs.size - fs.offset;
    memcpy(p,fs.active+fs.offset,n);
    *got = n;
    fs.offset += n;
    return 0;
}

static int32_t delay(uint32_t ticks)
{
    CHECK(ticks == 1 || ticks == 500);
#if FK_SD_ENABLE_754_WRITE
    if (control.ipu.gate_word >> 31) {
        if (cancel_gate == 1) ready = 0;
        if (cancel_gate == 2) ++control.ipu.dma;
        if (cancel_gate == 3) ++control.ipu.resets;
        if (cancel_gate == 4) control.ipu.gap = 1;
        if (cancel_gate == 5) fk_test_slot[0] ^= 1;
    }
#endif
    ++fs.delays;
    return fs.delay_error;
}

const struct fk_rom fk_api = {
    .open=open_ro, .read=read_ro, .close=close_ro, .delay=delay,
    .ready=&ready, .vol_table=volumes, .mount_status=status,
    .alloc=allocate, .release=release, .create=create, .start=start,
    .registry=registry, .pool_base=&base, .pool_bytes=&pool_bytes
};

static void reset(unsigned mask)
{
#if FK_SD_ENABLE_754_WRITE
    CHECK(!outstanding && !control.staging_raw);
    damage = fail_stage = cancel_gate = writes = 0;
    base = fk_test_handle = (uintptr_t)tail_record;
    pool_bytes = sizeof(tail_record);
    tail_record[2] = 0x9bcde0;
    fk_test_queues_idle = 1;
    fk_test_queue_fail_mask = 0;
    memcpy(fk_test_slot, rom, FK_SLOT);
#endif
    memset(&control,0,sizeof(control));
    control.telemetry.last_failure_offset = UINT32_MAX;
    control.telemetry.proof_flags = FK_BUILD_PROOF;
    memset(&fs,0,sizeof(fs));
    ready = 1;
    strcpy(NAME(0), "A:");
    strcpy(NAME(1), "B:");
    STATUS(0) = mask & 1;
    STATUS(1) = (mask >> 1) & 1;
    fs.bytes = 64 + FK_PAYLOAD;
    fs.limit = FK_CHUNK;
    fs.requests = mask;
    fs.req = "1";
}

static void expect(unsigned state, unsigned error)
{
    fk_poll(&control, &fk_api);
    fk_poll(&control, &fk_api);
    CHECK(fs.pre == fs.reads && fs.post == fs.reads);
#if FK_SD_ENABLE_754_WRITE
    CHECK(!outstanding && !control.staging_raw);
#endif
    CHECK(control.state == state && control.last_err == error);
    CHECK(control.safe_latched == (state == FK_SAFE));
    CHECK(!fs.active && control.opened == fs.closes && control.closed == fs.closes);
    if (error == FK_HEADER_CRC || error == FK_PAYLOAD_CRC || error == FK_SHA) {
        uint32_t computed = error == FK_HEADER_CRC ? fk_crc32(file,60) : fk_crc32(file+64,FK_PAYLOAD);
        struct fk_event last = control.ring[(control.events - 1) % 64];
        CHECK(last.error == error && last.detail == computed && control.candidate_crc == computed);
        CHECK(!memcmp(control.verified_sha256, (uint8_t[32]){0}, 32));
    }
    if (state != SUCCESS) CHECK(!control.activated && !control.verified_crc32);
    cases++;
}

static void put(unsigned off, uint32_t n)
{
    for (unsigned i = 0; i < 4; i++) file[off+i] = n >> (8*i);
}

static void seal(void)
{
    put(20, fk_crc32(file+64,FK_PAYLOAD));
    put(60, fk_crc32(file,60));
}

static void containers(void)
{
    const uint8_t abc[32] = {
        0xba,0x78,0x16,0xbf,0x8f,0x01,0xcf,0xea,0x41,0x41,0x40,0xde,0x5d,0xae,0x22,0x23,
        0xb0,0x03,0x61,0xa3,0x96,0x17,0x7a,0x9c,0xb4,0x10,0xff,0x61,0xf2,0x00,0x15,0xad
    };
    fk_sha256((const uint8_t *)"abc",3,digest);
    CHECK(!memcmp(abc,digest,32));
    CHECK(fk_crc32((const uint8_t *)"123456789",9) == 0xcbf43926u);
    cases++;
    memcpy(file,"Z8M1",4);
    put(4,1); put(8,4); put(16,FK_PAYLOAD); put(28,FK_HEADER); put(32,754);
    fk_test_rom = rom + FK_HEADER;
    memset(file+64,0,FK_PAYLOAD);
    seal();
    fk_sha256(file+64,FK_PAYLOAD,digest);
    reset(1); expect(FK_REJECTED,FK_ROM_MISMATCH);
    fk_test_digest = digest;
    reset(1); fs.limit = 37; fs.reenter = 1; expect(SUCCESS,0);
    CHECK(!memcmp(control.verified_sha256,digest,32) && control.bytes_read == FK_PAYLOAD);
    fk_poll(&control,&fk_api);
    CHECK(fs.models == 1 && !fs.reenter);
    fs.flags = 1;
    fk_poll(&control,&fk_api);
    CHECK(control.safe_latched && fs.models == 1 && !fs.active);
    cases++;
    reset(2); expect(SUCCESS,0);
    reset(3); fs.requests = 1; expect(SUCCESS,0);
    for (unsigned i = 0; i < 60; i++) {
        if (i >= 20 && i < 24) continue;
        reset(1); file[i] ^= 0x80; put(60,fk_crc32(file,60));
        expect(FK_REJECTED,FK_FORMAT);
        file[i] ^= 0x80;
    }
    seal();
    file[60] ^= 1; reset(1); expect(FK_REJECTED,FK_HEADER_CRC); file[60] ^= 1;
    file[64+59] ^= 0x40; reset(1); expect(FK_REJECTED,FK_PAYLOAD_CRC);
    seal(); reset(1); expect(FK_REJECTED,FK_SHA);
    CHECK(control.telemetry.proof_flags & FK_SKELETON_VERIFIED);
    file[64+59] ^= 0x40; seal();
    const unsigned lengths[] = {0,63,64,65,FK_PAYLOAD+63,FK_PAYLOAD+65};
    for (unsigned i = 0; i < sizeof(lengths)/sizeof(*lengths); i++) {
        reset(1); fs.bytes = lengths[i]; expect(FK_REJECTED,FK_SIZE);
    }
    for (int i = 3; i <= 5; i++) {
        reset(1); fs.zero = i; expect(FK_REJECTED,FK_SIZE);
    }
}

static void volume_order(void)
{
    reset(1);
    *NAME(0) = 'B';
    fs.requests = 2;
    expect(SUCCESS, FK_OK);
    CHECK(control.slot_states == 0x100 && fs.paths == 0xf0 && fs.opens == 11 && fs.models == 1);
    CHECK(fs.initial == 1 && fs.full_chunks == (FK_PAYLOAD - 448) / FK_CHUNK);
    CHECK(fs.tail == (FK_PAYLOAD - 448) % FK_CHUNK && fs.delays == FK_PAYLOAD / 16384);
    CHECK(fs.reads == fs.full_chunks + 8);
    reset(3);
    *NAME(0) = 'B';
    *NAME(1) = 'A';
    fs.requests = 1;
    expect(SUCCESS, FK_OK);
    CHECK(control.slot_states == 0x101 && fs.paths == 0xff && fs.models == 1);
    for (int i = 0; i < 2; ++i) {
        reset(3);
        *NAME(i) = *NAME(1-i);
        expect(FK_SAFE, FK_MOUNT);
        CHECK(!fs.opens);
    }
    const char *bad[] = {"", "C:", "a:", "B", "A/", "B:X"};
    for (unsigned i = 0; i < sizeof(bad)/sizeof(*bad); ++i) {
        reset(1);
        strcpy(NAME(0), bad[i]);
        expect(FK_SAFE, FK_MOUNT);
        CHECK(!fs.opens);
    }
    reset(1); fs.invalid_mid = 1; expect(FK_SAFE, FK_MOUNT);
}

static void wait_without_io(void)
{
    fk_poll(&control, &fk_api);
    CHECK(control.state == FK_WAIT && control.last_err == FK_OK);
    CHECK(!control.safe_latched && !control.activated && !fs.opens);
}

static void mount_transitions(void)
{
    reset(1);
    ready = 0;
    wait_without_io();
    wait_without_io();
    ready = 1;
    wait_without_io();
    fk_poll(&control, &fk_api);
    CHECK(control.state == SUCCESS && control.activated && fs.models == 1);
    CHECK(!fs.active && fs.closes == control.opened);
    cases++;

    /* Losing readiness between two identical samples breaks stability. */
    reset(1);
    wait_without_io();
    ready = 0;
    wait_without_io();
    ready = 1;
    wait_without_io();
    fk_poll(&control, &fk_api);
    CHECK(control.state == SUCCESS && !control.safe_latched);
    CHECK(!fs.active && fs.closes == control.opened);
    cases++;

    for (unsigned requests = 1; requests <= 3; requests++) {
        reset(0);
        fs.requests = requests;
        wait_without_io();
        STATUS(0) = 1;
        wait_without_io();
        STATUS(1) = 1;
        wait_without_io();
        fk_poll(&control, &fk_api);
        CHECK(control.poll_count == 4 && fs.paths == 255);
        CHECK(!fs.active && fs.closes == control.opened);
        if (requests == 3) {
            CHECK(control.state == FK_SAFE && control.last_err == FK_CONFLICT);
            CHECK(control.safe_latched && !control.activated && !fs.models);
        } else {
            CHECK(control.state == SUCCESS && control.last_err == FK_OK);
            CHECK(!control.safe_latched && control.activated && fs.models == 1);
        }
        cases++;
    }

    for (unsigned change = 0; change < 3; change++) {
        reset(1);
        wait_without_io();
        fk_poll(&control, &fk_api);
        CHECK(control.activated && !control.safe_latched);
        unsigned opens = fs.opens;
        if (change == 0) STATUS(0) = 0;
        if (change == 1) STATUS(1) = 1;
        if (change == 2) ready = 0;
        fk_poll(&control, &fk_api);
        CHECK(control.state == FK_SAFE && control.last_err == FK_CHANGED);
        CHECK(control.safe_latched && !fs.active && fs.closes == control.opened);
        STATUS(0) = ready = 1;
        STATUS(1) = 0;
        fk_poll(&control, &fk_api);
        CHECK(control.poll_count == 3 && control.safe_latched && fs.opens == opens);
        cases++;
    }
    reset(1); fs.change_during_scan = 1; expect(FK_SAFE,FK_CHANGED);
    CHECK(fs.opens == 1 && !fs.models);
}

static void arbitration(void)
{
    reset(0); expect(FK_WAIT,0);
    for (int i=0; i<100; i++) fk_poll(&control,&fk_api);
    CHECK(!fs.opens && control.native_status == FK_EMPTY && control.ring[101%64].poll == 102);
    reset(0); ready = 0; expect(FK_WAIT,FK_OK);
    reset(1); fs.disagree = 1; expect(FK_SAFE,FK_MOUNT);
    reset(1); STATUS(1)=2; expect(FK_SAFE,FK_MOUNT);
    reset(1); STATUS(1)=3; expect(FK_SAFE,FK_MOUNT);
    reset(3); expect(FK_SAFE,FK_CONFLICT);
    reset(3); fs.requests = 0; expect(FK_WAIT,0);
    const char *invalid[] = {"", "0", "1\n", "11", " 1"};
    for (unsigned i=0; i<5; i++) {
        reset(1); fs.req=invalid[i]; expect(FK_SAFE,FK_REQUEST);
    }
    for (int i=0; i<8; i++) {
        reset(3); fs.flags = 1u<<i; fs.requests = i<4 ? 2 : 1;
        expect(FK_SAFE,FK_FLAG);
        CHECK(fs.paths==255 && !fs.models);
        fs.flags=0; fk_poll(&control,&fk_api);
        CHECK(control.safe_latched && control.poll_count==2 && !fs.models);
    }
    reset(1); fs.remove=1; expect(FK_SAFE,FK_CHANGED);
    reset(1); fs.late=1; expect(FK_SAFE,FK_FLAG);
    reset(1); fs.delay_error=1; expect(FK_SAFE,FK_SLEEP);
    reset(1); fs.missing=1; expect(FK_REJECTED,FK_IO);
    reset(1); fs.bad_count=4; expect(FK_SAFE,FK_IO);
    for (unsigned i=1; i<=11; i++) {
        reset(1); fs.fail_open=i; expect(FK_SAFE,FK_IO);
    }
    for (unsigned i=1; i<=3; i++) {
        reset(1); fs.fail_close=i; expect(FK_SAFE,FK_IO);
    }
    reset(1); fs.flags=1; fs.fail_close=1; expect(FK_SAFE,FK_IO);
    unsigned reads[] = {1,2,3,4,5,756,757,758,759,760};
    for (unsigned i=0; i<sizeof(reads)/sizeof(*reads); i++) {
        reset(1); fs.fail_read=reads[i]; expect(FK_SAFE,FK_IO);
    }
}

static void registration(void)
{
    base = (uintptr_t)pool;
    oom=1;
    fk_register();
    CHECK(allocs==1 && !released && !started);
    cases++;
    oom=0; create_error=1;
    fk_register();
    CHECK(allocs==2 && released==1 && !started);
    cases++;
    create_error=2;
    fk_register();
    CHECK(allocs==3 && released==1 && !started);
    CHECK(((struct fk_control *)registry[87])->last_err == FK_REGISTER);
    cases++;
    registry[87]=0; create_error=0;
    fk_register();
    fk_register();
    CHECK(allocs==4 && released==1 && started==1);
    cases++;
}

static void transactions(void)
{
    static uint8_t slot[FK_SLOT], original[FK_SLOT], undo[FK_PAYLOAD];
    uint8_t header[32];
    memset(original,0x53,sizeof(original));
    memcpy(slot,original,FK_SLOT);
    fk_sha256(slot,FK_HEADER,header);
    header[0]^=1;
    CHECK(fk_simulate(slot,file+64,header,undo,FK_PAYLOAD,0)<0 && !memcmp(slot,original,FK_SLOT));
    cases++;
    header[0]^=1;
    const unsigned stops[]={0,1,FK_PAYLOAD/2,FK_PAYLOAD-1,FK_PAYLOAD};
    for (unsigned i=0; i<5; i++) {
        CHECK(fk_simulate(slot,file+64,header,undo,stops[i],i==4)<0);
        CHECK(!memcmp(slot,original,FK_SLOT));
        cases++;
    }
    CHECK(!fk_simulate(slot,file+64,header,undo,FK_PAYLOAD,0));
    CHECK(!memcmp(slot,original,FK_HEADER) && !memcmp(slot+FK_HEADER,file+64,FK_PAYLOAD));
    unsigned end = FK_HEADER + FK_PAYLOAD;
    CHECK(end == 0x178276 && !memcmp(slot+end,original+end,FK_SLOT-end));
    cases++;
}

uintptr_t fk_test_handle;
uint32_t fk_test_live[5] = {20, 15, 1, 3, 4};
static _Alignas(64) struct {
    uint64_t handle[8];
    struct fk_control page[2];
} general;
static unsigned changes, copies;
static uint32_t *mutate;

void fk_test_after_copy(void)
{
    ++copies;
    if (!changes) return;
    --changes;
    if (mutate) ++*mutate;
    else registry[1537] = 0;
}

static void snapshot(unsigned flags, unsigned response)
{
    struct fk_fkb3 b;
    memset(&b, 0xee, sizeof(b));
    copies = 0;
    CHECK(fk_build_fkb3_snapshot(&b) == response);
    uint8_t expected[4096] = {0};
    const uint32_t header[] = {0x33424b46, 2, 4096, flags | 8, (flags & 4) ? 0x9bcde0 : 0, 0,
                               20, 15, 1, 1, 0x102, 3, 4};
    memcpy(expected, header, sizeof(header));
    memcpy(expected+0x34, FK_PROJECT_VERSION, sizeof(FK_PROJECT_VERSION));
    memcpy(expected+0x54, FK_BUILD_TAG, sizeof(FK_BUILD_TAG));
    CHECK(!memcmp(b.skipped_pointer, expected+0xc8, 8));
    CHECK(!memcmp(b.skipped_buffer, expected+0x800, 2048));
    uint32_t proof = FK_BUILD_PROOF;
    memcpy(expected+0x15c, &proof, 4);
    if (flags & 1) {
        uint32_t t[32] = {0};
        t[0] = t[31] = 12;
        t[8] = 0xa00b1350;
        t[9] = 0xeedc884b;
        t[12] = 1;
        t[13] = 9;
        t[14] = 2;
        t[15] = 3;
        t[23] = 224 | FK_BUILD_PROOF;
        t[24] = 9;
        t[25] = 8;
        t[27] = 7;
        t[28] = 3;
        t[29] = 1;
        memcpy(expected+256, t, sizeof(t));
        const uint8_t *src = (const uint8_t *)&general.page[0];
        memcpy(expected+0x80, src+0x80, 72);
        memcpy(expected+0xd0, src+0xd0, 32);
        memcpy(expected+0x400, src+0x400, 1024);
        if ((flags & 2) && mutate) {
            uint32_t before = *mutate - 1;
            memcpy(expected+((uint8_t *)mutate-src), &before, 4);
        }
    }
    if (response == 0x2001) CHECK(!memcmp(&b, expected, sizeof(b)));
    ++cases;
}

static void diagnostics(void)
{
    struct fk_control *c = general.page;
    memset(registry, 0, sizeof(registry));
    memset(c, 0xa5, sizeof(*c));
    base = fk_test_handle = (uintptr_t)&general;
    general.handle[2] = 0x9bcde0;
    pool_bytes = sizeof(general);
    ready = 1;
    STATUS(0) = 2;
    STATUS(1) = 1;
    c->id = c->registered_id = 768;
    c->magic = FK_MAGIC;
    c->version = 1;
    c->telemetry = (struct fk_telemetry){.snapshot_seq=8, .rom_crc32=0xa00b1350,
        .candidate_crc32=0xeedc884b, .gate_state=FK_OBSERVING, .proof_flags=192};
    c->ipu = (struct fk_ipu){.seq=4, .reason=9, .gap=1, .pending=2, .peak=3,
        .submits=9, .completes=8, .retired=7, .dma=3, .resets=1};
    c->busy = 0;
    memcpy(c->name, "FKSDRO", 7);
    snapshot(4, 0x2001);
    registry[1536] = 768;
    registry[1537] = (uintptr_t)c;
    struct fk_control saved = *c;
    snapshot(5, 0x2001);
    CHECK(!memcmp(&saved, c, sizeof(saved)) && copies == 1);
    fk_test_handle = base + pool_bytes - 0x28;
    snapshot(1, 0x2001);
    fk_test_handle = base - 8;
    snapshot(1, 0x2001);
    fk_test_handle = base;
    base = UINTPTR_MAX - 63;
    snapshot(0, 0x2001);
    base = fk_test_handle;
    pool_bytes = 4096;
    snapshot(4, 0x2001);
    pool_bytes = sizeof(general);
    c[1] = *c;
    c[1].id = c[1].registered_id = 1;
    registry[2] = 1;
    registry[3] = (uintptr_t)&c[1];
    snapshot(4, 0x2001);
    registry[3] = 0;
    uintptr_t bad[] = {0, base-64, base+1, base+pool_bytes-64, UINTPTR_MAX-63};
    for (unsigned i=0; i<sizeof(bad)/sizeof(*bad); ++i) {
        registry[1537] = bad[i];
        snapshot(4, 0x2001);
    }
    registry[1537] = (uintptr_t)c;
    registry[1536] = 767;
    snapshot(4, 0x2001);
    registry[1536] = 768;
    const unsigned offsets[] = {0, 0x58, 0x80, 0x84, 0x4d, 0x53};
    for (unsigned i=0; i<sizeof(offsets)/sizeof(*offsets); ++i) {
        ((uint8_t *)c)[offsets[i]] ^= 1;
        snapshot(4, 0x2001);
        *c = saved;
    }
    c->ipu.seq++;
    snapshot(0, 0x2019);
    c->ipu.seq--;
    c->telemetry.snapshot_seq++;
    snapshot(0, 0x2019);
    c->telemetry.snapshot_seq--;
    c->busy = 1;
    snapshot(0, 0x2019);
    CHECK(!copies);
    c->busy = 0;
    uint32_t *fields[] = {&c->poll_count, &c->events, &c->state, &c->last_err,
                          &c->slot_states, &c->opened, &c->closed, &c->bytes_read};
    for (unsigned i=0; i<sizeof(fields)/sizeof(*fields); ++i) {
        mutate = fields[i];
        changes = 1;
        snapshot(5, 0x2001);
        CHECK(copies == 2);
        changes = 2;
        snapshot(7, 0x2001);
        CHECK(copies == 2);
    }
    mutate = &c->ipu.seq;
    changes = 1;
    snapshot(0, 0x2019);
    CHECK(copies == 1);
    *c = saved;
    mutate = &c->telemetry.snapshot_seq;
    changes = 1;
    snapshot(0, 0x2019);
    CHECK(copies == 1);
    *c = saved;
    mutate = &c->busy;
    changes = 1;
    snapshot(0, 0x2019);
    CHECK(copies == 1);
    c->busy = 0;
    mutate = NULL;
    changes = 1;
    snapshot(4, 0x2001);
    CHECK(copies == 1);
}

static void skeleton_cases(void)
{
    /* Known fixed edges, sector boundaries, first and last mutable lane. */
    uint32_t off;
    const unsigned fixed[] = {0, 57, 64, 89, 441, 448, 1540040,
        FK_PAYLOAD-6, FK_PAYLOAD-5, FK_PAYLOAD-4, FK_PAYLOAD-3, FK_PAYLOAD-2, FK_PAYLOAD-1};
    const unsigned invalid[] = {1, 0x8001, 0x3ff, 0x83ff, 0x7c00, 0xfc00, 0x7c01, 0xffff};
    const unsigned valid[] = {0, 0x8000, 0x400, 0x8400, 0x7bff, 0xfbff};
    memcpy(file+64,fk_test_rom,FK_PAYLOAD);
    fk_sha256(file+64,FK_PAYLOAD,digest);
    fk_test_digest=digest;
    for (unsigned i=0;i<sizeof(fixed)/sizeof(*fixed);i++) {
        unsigned at=fixed[i];
        file[64+at]^=1;
        CHECK(fk_validate_skeleton(file+64,fk_test_rom,&off)==FK_SKELETON_MISMATCH && off==at);
        seal(); reset(1); expect(FK_REJECTED,FK_SKELETON_MISMATCH);
        CHECK(control.telemetry.last_failure_offset==at &&
              control.telemetry.candidate_crc32==control.candidate_crc);
        file[64+at]^=1;
    }
    for (unsigned i=0;i<sizeof(invalid)/sizeof(*invalid);i++) {
        unsigned at=i%3==1 ? 58 : i%3==2 ? 446 : FK_PAYLOAD-512;
        memcpy(file+64+at,&invalid[i],2);
        CHECK(fk_validate_skeleton(file+64,fk_test_rom,&off)==FK_FP16_INVALID && off==at);
        seal(); reset(1); expect(FK_REJECTED,FK_FP16_INVALID);
        CHECK(control.telemetry.last_failure_offset==at);
        memcpy(file+64+at,fk_test_rom+at,2);
    }
    for (unsigned i=0;i<sizeof(valid)/sizeof(*valid);i++) {
        memcpy(file+64+58,&valid[i],2);
        CHECK(!fk_validate_skeleton(file+64,fk_test_rom,&off));
        cases++;
    }
}

#if FK_SD_ENABLE_754_WRITE
static void gated(void)
{
    struct fk_telemetry *t = &control.telemetry;
    reset(1); expect(FK_ACTIVE, FK_OK);
    CHECK(!writes && !t->commit_count && !t->live_gen && !t->bytes_written && (t->proof_flags & 6) == 6);
    /* Noop eject/flag must transition to SAFE immediately without rewriting ROM when NC == ROM. */
    fs.flags = 1;
    fk_poll(&control, &fk_api);
    CHECK(control.state == FK_SAFE && control.last_err == FK_FLAG && !writes &&
          !t->rollback_count && !t->live_gen && !control.activated);
    /* If NC DRAM diverged during Noop, must NOT skip ROM rollback. */
    reset(1); expect(FK_ACTIVE, FK_OK);
    fk_test_slot[FK_HEADER + 59] ^= 1;
    fs.flags = 1;
    fk_poll(&control, &fk_api);
    CHECK(control.state == FK_SAFE && control.last_err == FK_FLAG && writes == 1 &&
          t->rollback_count == 1 && !memcmp(rom, fk_test_slot, FK_SLOT));
    /* Post-commit permanent unhealthy (DMA/reset/gap) must revoke readback proof and isolate. */
    reset(1); fs.req = "2"; expect(FK_ACTIVE, FK_OK);
    CHECK(t->proof_flags & FK_LIVE_READBACK_VALID);
    control.ipu.dma += 1;
    fk_poll(&control, &fk_api);
    CHECK(control.state == FK_FAULT_ISOLATED && t->gate_state == FK_GATE_FAULT_ISOLATED &&
          t->rollback_pending == 1 && !(t->proof_flags & FK_LIVE_READBACK_VALID) &&
          (control.ring[(control.events - 1) % 64].detail & (1u << 31)) != 0);
    reset(1); fail_stage = 1; expect(FK_REJECTED, FK_STAGING_FAILED);
    reset(1); tail_record[2] = 4194303; expect(FK_REJECTED, FK_STAGING_FAILED);
    reset(1); fs.req = "2"; control.ipu.gate_word = 3; expect(FK_WAIT, FK_BUSY_IPU);
    CHECK(!writes && control.ipu.gate_word == 3 && t->quiesce_waits == 120 &&
          control.ring[(control.events - 1) % 64].detail == (3u << 16));
    CHECK(control.busy_backoff == 4 && fs.models == 1);
    control.ipu.gate_word = 0;
    for (unsigned i = 0; i < 4; ++i) {
        fk_poll(&control, &fk_api);
        CHECK(!writes && fs.models == 1 && control.state == FK_WAIT);
    }
    fk_poll(&control, &fk_api);
    CHECK(writes == 1 && fs.models == 2 && control.state == FK_ACTIVE);
    reset(1); fs.req = "2"; control.ipu.service = 2; expect(FK_WAIT, FK_BUSY_IPU);
    CHECK(!writes && !control.ipu.gate_word &&
          (control.ring[(control.events - 1) % 64].detail & (0x7fu << 9)) == (2u << 9));
    fs.flags = 1;
    fk_poll(&control, &fk_api);
    CHECK(control.state == FK_SAFE && control.last_err == FK_FLAG && fs.models == 1);
    reset(1); fs.req = "2"; fk_test_queues_idle = 0; expect(FK_WAIT, FK_BUSY_IPU);
    CHECK(!writes && !control.ipu.gate_word &&
          control.ring[(control.events - 1) % 64].detail == 0x1ffu);
    reset(1); fs.req = "2"; fk_test_queue_fail_mask = (1u << 4) | (1u << 8);
    expect(FK_WAIT, FK_BUSY_IPU);
    CHECK(!writes && control.ring[(control.events - 1) % 64].detail == ((1u << 4) | (1u << 8)));
    reset(1); fs.req = "2"; control.ipu.gap = 1; control.ipu.gate_word = 1;
    expect(FK_WAIT, FK_BUSY_IPU);
    CHECK(control.ipu.gate_word == (1u << 30) && !writes &&
          (control.ring[(control.events - 1) % 64].detail & (1u << 31)) != 0);
    reset(1); fs.req = "2"; cancel_gate = 1; expect(FK_SAFE, FK_CHANGED);
    CHECK(!writes && !control.ipu.gate_word);
    for (int fault = 2; fault <= 5; ++fault) {
        reset(1); fs.req = "2"; cancel_gate = fault;
        if (fault == 5) expect(FK_REJECTED, FK_ROM_MISMATCH);
        else {
            expect(FK_WAIT, FK_BUSY_IPU);
            CHECK(control.ring[(control.events - 1) % 64].detail != 0);
        }
        CHECK(!writes && control.ipu.gate_word == (fault == 4 ? 1u << 30 : 0));
    }
    reset(1); fs.req = "2"; damage_offset = FK_PAYLOAD - 1; damage = 1; expect(FK_SAFE, FK_READBACK_FAILED);
    CHECK(writes == 2 && !t->commit_count && t->rollback_count == 1 &&
          t->last_failure_offset == FK_PAYLOAD-1 && !memcmp(rom,fk_test_slot,FK_SLOT));
    reset(1); fs.req = "2"; damage_offset = 59; damage = 1; expect(FK_SAFE, FK_READBACK_FAILED);
    CHECK(writes == 2 && !t->commit_count && t->rollback_count == 1 &&
          t->last_failure_offset == 59 && !memcmp(rom,fk_test_slot,FK_SLOT));
    damage_offset = FK_PAYLOAD - 1;
    reset(1); fs.req = "2"; damage = 2; expect(FK_FAULT_ISOLATED, FK_READBACK_FAILED);
    fk_poll(&control, &fk_api);
    CHECK(writes == 2 && !t->rollback_count && t->rollback_pending &&
          t->gate_state == FK_GATE_FAULT_ISOLATED && control.ipu.gate_word == (1u<<31));
    for (unsigned i = 0; i < 7; ++i) {
        reset(3); fs.requests = 1; fs.req = "2"; expect(FK_ACTIVE, FK_OK);
        CHECK(writes == 1 && t->commit_count == 1 && t->live_gen == 1 &&
              t->bytes_written == FK_PAYLOAD && (t->proof_flags & 7) == 7);
        control.ipu.submits = control.ipu.completes = 1;
        fk_poll(&control, &fk_api);
        CHECK(t->proof_flags & FK_JOB_AFTER_PUBLISH);
        unsigned errors[] = {FK_IO,FK_CHANGED,FK_FLAG,FK_CONFLICT,FK_CHANGED,FK_CHANGED,FK_MOUNT};
        if (!i) fs.fail_open = fs.opens+1;
        if (i == 1) ready = 0;
        if (i == 2) fs.flags = 128;
        if (i == 3) fs.requests = 3;
        if (i == 4) fs.requests = 0;
        if (i == 5) fs.req = "1";
        if (i == 6) fs.disagree = 1;
        control.ipu.gate_word = 1;
        fk_poll(&control, &fk_api);
        CHECK(t->rollback_pending && !control.safe_latched && writes == 1);
        if (!i) CHECK((uint32_t)control.native_status == 0x80005011);
        control.ipu.gate_word = 0;
        fk_poll(&control, &fk_api);
        CHECK(writes == 2 && !t->rollback_pending && t->rollback_count == 1 &&
              t->live_gen == 2 && (t->proof_flags & FK_BASE_RESTORED) &&
              control.safe_latched && control.last_err == errors[i] && fs.models == 1);
    }
    file[64+59] ^= 0x80;
    seal(); fk_sha256(file+64, FK_PAYLOAD, digest);
    reset(1); expect(FK_ACTIVE, FK_OK);
    CHECK(writes == 1 && !(t->proof_flags & FK_SAME_BYTES) &&
          !memcmp(fk_test_slot+FK_HEADER,file+64,FK_PAYLOAD));
    fs.flags = 1;
    fk_poll(&control, &fk_api);
    CHECK(!memcmp(rom, fk_test_slot, FK_SLOT) && writes == 2);
    file[64+59] ^= 0x80;
    seal();
}
#endif

int main(int argc, char **argv)
{
    registration();
    containers();
    volume_order();
    mount_transitions();
    arbitration();
    transactions();
    diagnostics();
#if FK_SD_ENABLE_754_WRITE
    gated();
#else
    reset(1); fs.req = "2"; expect(FK_SAFE,FK_REQUEST);
#endif
    fk_test_digest = NULL;
    /* Local vectors in order: v3.3c, stock Z8M1, native unmodified slot. */
    CHECK(argc == 1 || argc == 4);
    if (argc == 4) {
        FILE *native = fopen(argv[3],"rb");
        CHECK(native && fread(rom,1,sizeof(rom),native) == sizeof(rom) && !fclose(native));
        for (int i=1; i<3; i++) {
            FILE *in = fopen(argv[i],"rb");
            CHECK(in && fread(file,1,sizeof(file),in) == sizeof(file)-1 && !fclose(in));
            reset(1);
            expect(SUCCESS,0);
            CHECK(control.verified_crc32==(i==1 ? 0xeedc884bu : 0xa00b1350u));
            CHECK(control.telemetry.rom_crc32==0xa00b1350u &&
                  control.telemetry.proof_flags==(FK_SD_ENABLE_754_WRITE ? (i==1 ? 195u : 199u) : 448u));
            uint32_t off;
            CHECK(!fk_validate_skeleton(file+64,fk_test_rom,&off) && off==UINT32_MAX);
        }
        file[64+59]^=0x80;  /* legal sign change, unknown SHA, valid CRC */
        seal(); reset(1); expect(FK_REJECTED,FK_SHA);
        CHECK(control.telemetry.proof_flags==(192 | FK_BUILD_PROOF) && !control.verified_crc32);
#if FK_SD_ENABLE_754_WRITE
        /* REQ='3' unlocks arbitrary same-skeleton FP16-valid models while keeping full ROM rollback. */
        reset(1); fs.req = "3"; expect(FK_ACTIVE, FK_OK);
        CHECK(writes == 1 && control.telemetry.commit_count == 1 && control.telemetry.live_gen == 1 &&
              control.verified_crc32 == control.candidate_crc &&
              !memcmp(fk_test_slot + FK_HEADER, file + 64, FK_PAYLOAD));
        fs.flags = 1;
        fk_poll(&control, &fk_api);
        CHECK(control.state == FK_SAFE && control.telemetry.rollback_count == 1 &&
              !memcmp(rom, fk_test_slot, FK_SLOT));
        /* REQ='3' must still hard-reject skeleton corruption and invalid FP16 weights. */
        file[64 + 0] ^= 1; seal();
        reset(1); fs.req = "3"; expect(FK_REJECTED, FK_SKELETON_MISMATCH);
        CHECK(!writes && control.telemetry.last_failure_offset == 0);
        file[64 + 0] ^= 1;
        uint16_t bad_nan = 0x7e00;
        uint8_t saved2[2];
        memcpy(saved2, file + 64 + 58, 2);
        memcpy(file + 64 + 58, &bad_nan, 2); seal();
        reset(1); fs.req = "3"; expect(FK_REJECTED, FK_FP16_INVALID);
        CHECK(!writes && control.telemetry.last_failure_offset == 58);
        memcpy(file + 64 + 58, saved2, 2);
#endif
        file[64+59]^=0x80; seal();
        rom[0]^=1;
        reset(1); expect(FK_REJECTED,FK_ROM_MISMATCH);
        rom[0]^=1; rom[FK_HEADER]^=1;
        reset(1); expect(FK_REJECTED,FK_ROM_MISMATCH);
        rom[FK_HEADER]^=1;
    }
    skeleton_cases();
    printf("PASS %u cases (%d private inputs), no outstanding handles\n",cases,argc-1);
    return 0;
}
