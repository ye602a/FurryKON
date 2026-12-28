/* FurryKON | CC BY-NC-SA 4.0 with EXCEPTIONS.md */
#include "fk_sd_loader.h"

static void copy(uint8_t *to, const uint8_t *from, unsigned n)
{
    while (n--) *to++ = *from++;
}

static int equal(const uint8_t *a, const uint8_t *b, unsigned n)
{
    while (n--) if (*a++ != *b++) return 0;
    return 1;
}

static uint32_t little(const uint8_t *p)
{
    return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static uint32_t crc_update(uint32_t crc, const uint8_t *p, unsigned n)
{
    while (n--) {
        crc ^= *p++;
        for (int i = 0; i < 8; i++)
            crc = (crc >> 1) ^ ((0u - (crc & 1)) & 0xedb88320u);
    }
    return crc;
}

uint32_t fk_crc32(const uint8_t *p, uint32_t n)
{
    return ~crc_update(~0u, p, n);
}

static uint32_t ror(uint32_t x, unsigned n)
{
    return (x >> n) | (x << (32 - n));
}

/* SHA-256, FIPS 180-4. The only inputs here are bounded to under 2 MiB. */
static void compress(struct fk_hash *s, const uint8_t *block)
{
    static const uint32_t k[64] = {
        0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
        0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
        0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
        0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
        0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
        0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
        0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
        0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
    };
    uint32_t w[64];
    for (unsigned i = 0; i < 16; i++) w[i] = __builtin_bswap32(little(block + 4*i));
    for (unsigned i = 16; i < 64; i++) {
        uint32_t x = w[i-15], y = w[i-2];
        w[i] = (ror(x,7) ^ ror(x,18) ^ (x>>3)) + w[i-16] + w[i-7]
             + (ror(y,17) ^ ror(y,19) ^ (y>>10));
    }
    uint32_t a=s->h[0], b=s->h[1], c=s->h[2], d=s->h[3];
    uint32_t e=s->h[4], f=s->h[5], g=s->h[6], h=s->h[7];
    for (unsigned i = 0; i < 64; i++) {
        uint32_t t = h + (ror(e,6)^ror(e,11)^ror(e,25)) + ((e&f)^(~e&g)) + k[i] + w[i];
        uint32_t u = (ror(a,2)^ror(a,13)^ror(a,22)) + ((a&b)^(b&c)^(a&c));
        h=g; g=f; f=e; e=d+t; d=c; c=b; b=a; a=t+u;
    }
    s->h[0]+=a; s->h[1]+=b; s->h[2]+=c; s->h[3]+=d;
    s->h[4]+=e; s->h[5]+=f; s->h[6]+=g; s->h[7]+=h;
}

static void begin(struct fk_hash *s)
{
    static const uint32_t initial[] = {
        0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
        0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19
    };
    for (unsigned i = 0; i < 8; i++) s->h[i] = initial[i];
    s->bytes = 0;
}

static void update(struct fk_hash *s, const uint8_t *p, unsigned n)
{
    while (n) {
        unsigned used = s->bytes & 63, take = 64 - used;
        if (take > n) take = n;
        copy(s->partial + used, p, take);
        p += take;
        s->bytes += take;
        n -= take;
        if (used + take == 64) compress(s, s->partial);
    }
}

static void finish(struct fk_hash *s, uint8_t out[32])
{
    uint64_t bits = (uint64_t)s->bytes * 8;
    unsigned used = s->bytes & 63;
    s->partial[used++] = 128;
    if (used > 56) {
        while (used < 64) s->partial[used++] = 0;
        compress(s, s->partial);
        used = 0;
    }
    while (used < 56) s->partial[used++] = 0;
    for (unsigned i = 0; i < 8; i++) s->partial[63-i] = (uint8_t)(bits >> (8*i));
    compress(s, s->partial);
    for (unsigned i = 0; i < 32; i++) out[i] = (uint8_t)(s->h[i/4] >> (24-8*(i%4)));
}

void fk_sha256(const uint8_t *p, uint32_t n, uint8_t out[32])
{
    struct fk_hash s;
    begin(&s);
    update(&s, p, n);
    finish(&s, out);
}

#ifdef FK_SD_HOST_SIM
const uint8_t *fk_test_digest, *fk_test_rom;

int fk_simulate(uint8_t slot[FK_SLOT], const uint8_t payload[FK_PAYLOAD],
                const uint8_t header_digest[32], uint8_t undo[FK_PAYLOAD],
                uint32_t cancel_at, int verify_error)
{
    uint8_t observed[32];
    fk_sha256(slot, FK_HEADER, observed);
    if (!equal(observed, header_digest, 32) || !undo) return -1;
    uint8_t *dst = slot + FK_HEADER;
    copy(undo, dst, FK_PAYLOAD);
    unsigned n = cancel_at < FK_PAYLOAD ? cancel_at : FK_PAYLOAD;
    copy(dst, payload, n);
    if (n == FK_PAYLOAD && !verify_error && equal(dst, payload, n)) return 0;
    copy(dst, undo, FK_PAYLOAD);
    return -1;
}
#endif

static int allowed(const uint8_t digest[32], uint32_t crc)
{
    static const uint8_t v41[32] = {
        0x92,0x2f,0xc4,0xc9,0x6e,0x78,0x5c,0xe4,0x2d,0x80,0x7f,0x03,0x26,0x81,0xf9,0x9a,
        0x29,0xa6,0xf6,0xa7,0xa4,0x3b,0x42,0xdf,0xa4,0xeb,0xb1,0x45,0x0a,0xac,0x58,0xad
    };
    static const uint8_t v33c[32] = {
        0x60,0x46,0x7b,0x53,0xe0,0xe0,0xd4,0xc9,0x00,0x12,0x06,0x96,0x2c,0xb1,0x65,0x81,
        0xcb,0x69,0xce,0xf9,0x9c,0xa9,0x4d,0x9e,0xfb,0xad,0xee,0xa3,0x10,0x57,0x31,0x34
    };
#ifdef FK_SD_HOST_SIM
    if (fk_test_digest) return equal(fk_test_digest, digest, 32);
#endif
    static const uint8_t stock[32] = {
        0x66,0xa3,0x4f,0x24,0x56,0x80,0x46,0x99,0x25,0x6b,0x3c,0x9d,0x79,0xda,0x3b,0xb2,
        0x41,0xe2,0xd5,0xb6,0x17,0x87,0x7b,0x18,0x94,0x8c,0x37,0xbd,0xd8,0x98,0xd3,0x2d
    };
    return (crc == 0x2ad63642u && equal(v41, digest, 32)) ||
           (crc == 0xeedc884bu && equal(v33c, digest, 32)) ||
           (crc == 0xa00b1350u && equal(stock, digest, 32));
}

struct span { uint16_t repeat, skip, fixed; };
static const struct span spans[] = {
#include "fk_spans.inc"
};
_Static_assert(sizeof(spans) == 10614, "754 RLE geometry");

struct cursor {
    unsigned row, repeats, skip, fixed, count, pos;
};

/* All logical transfers (including the six-byte tail) end on halfwords.
 * read_exact assembles short transfers before advancing this cursor. */
static int compare(struct cursor *s, const uint8_t *p, unsigned n, const uint8_t *rom,
                   uint32_t *failure)
{
    if ((n & 1) || s->pos > FK_PAYLOAD || n > FK_PAYLOAD - s->pos) goto malformed;
    unsigned end = s->pos + n;
    while (s->pos < end) {
        if (!(s->skip | s->fixed)) {
            if (!s->repeats) {
                if (s->row >= sizeof(spans)/sizeof(*spans)) goto malformed;
                const struct span *r = spans + s->row++;
                unsigned left = (FK_PAYLOAD - s->pos) / 2;
                if (!r->repeat || !r->fixed || r->repeat > 5658 - s->count ||
                    r->repeat > left / (r->skip + r->fixed)) goto malformed;
                s->repeats = r->repeat;
            }
            --s->repeats;
            ++s->count;
            s->skip = 2u * spans[s->row-1].skip;
            s->fixed = 2u * spans[s->row-1].fixed;
        }
        while (s->skip && s->pos < end) {
            unsigned a = p[0] | ((p[1] & 127u) << 8);
            if (a >= 0x7c00 || (a && a < 0x400)) {
                *failure = s->pos;
                return FK_FP16_INVALID;
            }
            p += 2;
            s->pos += 2;
            s->skip -= 2;
        }
        while (s->fixed && s->pos < end) {
            if (*p++ != rom[s->pos]) goto malformed;
            ++s->pos;
            --s->fixed;
        }
    }
    if (s->pos == FK_PAYLOAD && (s->count != 5658 || s->row != 1769 ||
                                 s->skip || s->fixed || s->repeats)) goto malformed;
    return FK_OK;
malformed:
    *failure = s->pos;
    return FK_SKELETON_MISMATCH;
}

int fk_validate_skeleton(const uint8_t *candidate, const uint8_t *rom_ref,
                         uint32_t *first_fail_offset)
{
    struct cursor cursor = {0};
    *first_fail_offset = UINT32_MAX;
    return compare(&cursor, candidate, FK_PAYLOAD, rom_ref, first_fail_offset);
}

static uint64_t ticks(void)
{
#ifdef FK_SD_HOST_SIM
    return 0;
#else
    uint64_t value;
    __asm__ volatile("isb; mrs %0, cntvct_el0" : "=r"(value) :: "memory");
    return value;
#endif
}

static uint32_t elapsed_us(uint64_t delta)
{
#ifdef FK_SD_HOST_SIM
    (void)delta;
    return 0;
#else
    uint64_t hz;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(hz));
    if (!hz || delta > UINT64_MAX / 1000000) return 0;
    uint64_t us = delta * 1000000 / hz;
    return us > UINT32_MAX ? UINT32_MAX : (uint32_t)us;
#endif
}

static int valid_header(const uint8_t *rom)
{
    static const uint8_t header[32] = {
        0xd2,0x26,0x84,0x02,0x5b,0x36,0xeb,0x43,0x62,0x6b,0x2c,0xce,0x08,0xb8,0xcb,0x07,
        0xe3,0x4c,0x19,0xca,0xfb,0x79,0x25,0x75,0xd5,0xa3,0x98,0xfd,0x4b,0x4d,0xcf,0xae
    };
    uint8_t digest[32];
    fk_sha256(rom - FK_HEADER, FK_HEADER, digest);
    return equal(digest, header, 32);
}

static int verify_rom(const uint8_t *rom, struct fk_telemetry *t)
{
    uint8_t digest[32];
    if (!valid_header(rom)) return FK_ROM_MISMATCH;
    t->rom_crc32 = fk_crc32(rom, FK_PAYLOAD);
    fk_sha256(rom, FK_PAYLOAD, digest);
    if (!allowed(digest, t->rom_crc32)) return FK_ROM_MISMATCH;
    t->proof_flags |= FK_ROM_VERIFIED;
    return FK_OK;
}

static void log_event(struct fk_control *c, unsigned detail)
{
    struct fk_event *e = &c->ring[c->events++ % 64];
    e->poll = c->poll_count;
    e->state = c->state;
    e->error = c->last_err;
    e->detail = detail;
}

static void record(struct fk_control *c, unsigned state, unsigned error)
{
    c->state = state;
    c->last_err = error;
    if (state == FK_SAFE) c->safe_latched = 1;
    if (error == FK_FLAG) c->telemetry.transition_reason = FK_SAFE_FLAG;
    else if (error == FK_CHANGED) c->telemetry.transition_reason = FK_MEDIA_CHANGED;
    else if (error) c->telemetry.transition_reason = state == FK_REJECTED ?
        FK_VERIFY_FAIL : FK_PRECHECK_FAIL;
    else if (state == FK_VERIFIED_READONLY) c->telemetry.transition_reason = FK_VERIFY_OK;
    int mismatch = error == FK_HEADER_CRC || error == FK_PAYLOAD_CRC || error == FK_SHA;
    uint32_t detail = mismatch ? c->candidate_crc : (uint32_t)c->native_status;
#if FK_SD_ENABLE_754_WRITE
    if (error == FK_BUSY_IPU) detail = c->quiet_diag;
#endif
    log_event(c, detail);
}

/* The two volume records are assigned in mount order. Only their names
 * identify the logical drives, including when B: is the first mount. */
static int sample(struct fk_control *c, const struct fk_rom *api, uint32_t *drives)
{
    uint32_t mask = 0;
    if (!*api->ready) return FK_CHANGED;
    for (unsigned k = 0; k < 2; ++k) {
        const volatile uint8_t *entry = api->vol_table + k * FK_VOL_STRIDE;
        uint8_t st = entry[FK_VOL_STATUS];
        int32_t rc = api->mount_status(k);
        if (st > 1 || rc != (st ? 0 : FK_EMPTY)) {
            c->native_status = rc;
            return FK_MOUNT;
        }
        if (!st) continue;
        const volatile uint8_t *name = entry + FK_VOL_NAME;
        uint8_t letter = name[0];
        unsigned bit = letter == 'A' ? 1 : letter == 'B' ? 0x100 : 0;
        if (!bit || (mask & bit) || name[1] != ':' || name[2]) return FK_MOUNT;
        mask |= bit;
    }
    *drives = mask;
    return FK_OK;
}

static int resample(struct fk_control *c, const struct fk_rom *api)
{
    uint32_t drives;
    int error = sample(c, api, &drives);
    if (error) return error;
    return drives == c->slot_states ? FK_OK : FK_CHANGED;
}

static int open_file(struct fk_control *c, const struct fk_rom *api,
                     unsigned drive, const char *suffix)
{
    char *p = c->path;
    *p++ = (char)('A' + drive);
    *p++ = ':';
    *p++ = '\\';
    do { *p++ = *suffix; } while (*suffix++);
    int fd = api->open(c->path, 0, 0);
    if (fd >= 0) c->opened++;
    else if (fd != FK_MISSING) c->native_status = fd;
    return fd;
}

static int close_file(struct fk_control *c, const struct fk_rom *api, int fd, int error)
{
    int rc = api->close(fd);
    c->closed++;
    if (!rc) return error;
    c->native_status = rc;
    return FK_IO;
}

/* The entire buffer belongs to this read, including on short transfers.
 * After DMA never write stale CPU data back to the point of coherency. */
#if defined(__aarch64__) && !defined(FK_SD_HOST_SIM)
static inline unsigned cache_stride(void)
{
    uint64_t ctr;
    __asm__ volatile("mrs %0, ctr_el0" : "=r"(ctr));
    unsigned line = 4u << ((ctr >> 16) & 15);
    return line > 64 ? 64 : line;
}
#endif

static inline void before_read(uint8_t *buffer)
{
#ifdef FK_SD_HOST_SIM
    fk_test_cache(buffer, 1);
#elif defined(__aarch64__)
    unsigned step = cache_stride();
    for (unsigned i = 0; i < FK_CHUNK; i += step)
        __asm__ volatile("dc civac, %0" :: "r"(buffer + i) : "memory");
    __asm__ volatile("dsb sy" ::: "memory");
#endif
}

static inline void after_read(uint8_t *buffer)
{
#ifdef FK_SD_HOST_SIM
    fk_test_cache(buffer, 0);
#elif defined(__aarch64__)
    unsigned step = cache_stride();
    for (unsigned i = 0; i < FK_CHUNK; i += step)
        __asm__ volatile("dc ivac, %0" :: "r"(buffer + i) : "memory");
    __asm__ volatile("dsb sy" ::: "memory");
#endif
}

/* A zero transfer is legal only on the explicit final EOF probe. */
static int read_exact(struct fk_control *c, const struct fk_rom *api, int fd, unsigned n)
{
    int error;
    unsigned pos = 0;
    do {
        if ((error = resample(c, api))) return error;
        uint32_t got = UINT32_MAX, want = n ? n - pos : 1;
        /* A short read moves dst off the DMA base. Finish this chunk via
         * partial-sector reads, then resume full reads at buffer[0]. */
        if (pos && want >= 512) want = 511;
        before_read(c->buffer);
        int rc = api->read(fd, c->buffer + pos, want, &got);
        after_read(c->buffer);
        if (rc || got > want) {
            c->native_status = rc;
            return FK_IO;
        }
        if ((error = resample(c, api))) return error;
        if (!n) return got ? FK_SIZE : FK_OK;
        if (!got) return FK_SIZE;
        pos += got;
    } while (pos < n);
    return FK_OK;
}

static int scan(struct fk_control *c, const struct fk_rom *api, unsigned *requests)
{
    static const char flags[][24] = {
        "SAFE.FLAG", "FWEXT\\SAFE.FLAG", "FENESTRA\\SAFE.FLAG", "FURRYKON\\SAFE.FLAG"
    };
    int error, found = 0;
    for (unsigned i = 0; i < 2; i++) {
        if (!(c->slot_states & (1u << (8*i)))) continue;
        for (unsigned j = 0; j < 4; j++) {
            if ((error = resample(c, api))) return error;
            int fd = open_file(c, api, i, flags[j]);
            if (fd == FK_MISSING) continue;
            if (fd < 0 || close_file(c, api, fd, FK_OK)) return FK_IO;
            found = 1;
        }
    }
    if (found) return FK_FLAG;
    *requests = 0;
#if FK_SD_ENABLE_754_WRITE
    c->scanned = 0;
#endif
    for (unsigned i = 0; i < 2; i++) {
        if (!(c->slot_states & (1u << (8*i)))) continue;
        if ((error = resample(c, api))) return error;
        int fd = open_file(c, api, i, "FURRYKON\\Z5II.REQ");
        if (fd == FK_MISSING) continue;
        if (fd < 0) return FK_IO;
        error = read_exact(c, api, fd, 1);
#if FK_SD_ENABLE_754_WRITE
        if (!error) {
            if (c->buffer[0] < '1' || c->buffer[0] > '3') error = FK_REQUEST;
            c->scanned = (i << 8) | c->buffer[0];
        }
#else
        if (!error && c->buffer[0] != '1') error = FK_REQUEST;
#endif
        if (!error) error = read_exact(c, api, fd, 0);
        error = close_file(c, api, fd, error);
        if (error) return error == FK_SIZE ? FK_REQUEST : error;
        *requests |= 1u << i;
    }
    if ((error = resample(c, api))) return error;
    return *requests == 3 ? FK_CONFLICT : FK_OK;
}

static int validate(struct fk_control *c, const struct fk_rom *api, int fd)
{
    int error = read_exact(c, api, fd, 64);
    if (error) return error;
    uint8_t *h = c->header;
    copy(h, c->buffer, 64);
    if (!equal(h, (const uint8_t *)"Z8M1", 4) || little(h+4) != 1 ||
        little(h+8) != 4 || little(h+12) || little(h+16) != FK_PAYLOAD ||
        little(h+24) || little(h+28) != FK_HEADER || little(h+32) != 754)
        return FK_FORMAT;
    for (unsigned i = 36; i < 60; i++) if (h[i]) return FK_FORMAT;
    c->candidate_crc = fk_crc32(h, 60);
    if (c->candidate_crc != little(h+60)) return FK_HEADER_CRC;

    struct fk_telemetry *t = &c->telemetry;
#if !FK_SD_ENABLE_754_WRITE
    struct cursor cursor = {0};
#endif
    int mismatch = FK_OK;
    uint64_t work = 0;
#ifdef FK_SD_HOST_SIM
    const uint8_t *rom = fk_test_rom;
    if (!rom) return FK_ROM_MISMATCH;
    if (!fk_test_digest)
#else
    const uint8_t *rom = (const uint8_t *)0x425f00b0;
#endif
    {
        uint64_t start = ticks();
        error = verify_rom(rom, t);
        work = ticks() - start;
        t->last_verify_us = elapsed_us(work);
        if (error) return error;
    }
#if FK_SD_ENABLE_754_WRITE
#ifdef FK_SD_HOST_SIM
    if (fk_test_digest) t->rom_crc32 = fk_crc32(rom, FK_PAYLOAD);
#endif
    if (fk_pool_tail() < 4u * 1024 * 1024) return FK_STAGING_FAILED;
    c->staging_raw = api->alloc((FK_PAYLOAD + 63u) & ~63u, 0);
    if (!c->staging_raw || ((uintptr_t)c->staging_raw & 7)) return FK_STAGING_FAILED;
#endif
    uint32_t crc = ~0u;
    begin(&c->hash);
    c->bytes_read = 0;
    unsigned next_delay = FK_CHUNK * 8;
    while (c->bytes_read < FK_PAYLOAD) {
        unsigned n = FK_PAYLOAD - c->bytes_read;
        if (!c->bytes_read) n = 512 - sizeof(c->header);
        else if (n > FK_CHUNK) n = FK_CHUNK;
        error = read_exact(c, api, fd, n);
        if (error) return error;
        uint64_t start = ticks();
#if FK_SD_ENABLE_754_WRITE
        copy(c->staging_raw + c->bytes_read, c->buffer, n);
#else
        if (!mismatch)
            mismatch = compare(&cursor, c->buffer, n, rom, &t->last_failure_offset);
        crc = crc_update(crc, c->buffer, n);
        update(&c->hash, c->buffer, n);
#endif
        work += ticks() - start;
        c->bytes_read += n;
        if (c->bytes_read >= next_delay) {
            if (api->delay(1)) return FK_SLEEP;
            next_delay += FK_CHUNK * 8;
        }
    }
    error = read_exact(c, api, fd, 0);
    if (error) return error;
    uint64_t start = ticks();
#if FK_SD_ENABLE_754_WRITE
    mismatch = fk_validate_skeleton(c->staging_raw, rom, &t->last_failure_offset);
    crc = crc_update(crc, c->staging_raw, FK_PAYLOAD);
    update(&c->hash, c->staging_raw, FK_PAYLOAD);
#endif
    finish(&c->hash, c->candidate_sha);
    t->last_verify_us = elapsed_us(work + (ticks() - start));
    t->candidate_crc32 = ~crc;
    c->candidate_crc = ~crc;
    if (c->candidate_crc != little(h+20)) return FK_PAYLOAD_CRC;
    if (mismatch) return mismatch;
    t->proof_flags |= FK_SKELETON_VERIFIED;
#if FK_SD_ENABLE_754_WRITE
    if ((uint8_t)c->request != '3' && !allowed(c->candidate_sha, ~crc)) return FK_SHA;
#else
    if (!allowed(c->candidate_sha, ~crc)) return FK_SHA;
#endif
    return FK_OK;
}

#if FK_SD_ENABLE_754_WRITE
#include "fk_transaction.inc"
#endif

static void observe(struct fk_control *c, const struct fk_rom *api)
{
    c->poll_count++;
#if FK_SD_ENABLE_754_WRITE
    if (c->telemetry.rollback_pending) {
        if (!healthy(c)) {
            isolate_unhealthy(c, c->rollback_error ? c->rollback_error : FK_BUSY_IPU);
            return;
        }
        rollback(c, api, c->rollback_error, 0, 0);
        return;
    }
#endif
    c->native_status = 0;
    unsigned prev = c->slot_states;
    c->slot_states = 0;
    int error = sample(c, api, &c->slot_states);
    if (prev != c->slot_states) ++c->telemetry.media_gen;
#if FK_SD_ENABLE_754_WRITE
    if (c->activated) {
        unsigned active;
        if (!healthy(c)) {
            isolate_unhealthy(c, FK_BUSY_IPU);
            return;
        }
        if (!error && c->slot_states != prev) error = FK_CHANGED;
        if (!error) error = scan(c, api, &active);
        if (!error && (!active || c->scanned != c->request)) error = FK_CHANGED;
        if (!error && !healthy(c)) {
            isolate_unhealthy(c, FK_BUSY_IPU);
            return;
        }
        if (error) {
            if (noop_matches_rom(c)) {
                c->activated = 0;
                record(c, FK_SAFE, error);
            } else {
                rollback(c, api, error, 0, 0);
            }
        } else if (c->telemetry.first_new_job_seq &&
                   LOAD(c->ipu.completes) >= c->telemetry.first_new_job_seq && !LOAD(c->ipu.gap))
            c->telemetry.proof_flags |= FK_JOB_AFTER_PUBLISH;
        return;
    }
#endif
    if (error == FK_MOUNT || (c->activated && c->slot_states != prev)) {
        record(c, FK_SAFE, error ? error : FK_CHANGED);
        return;
    }
    if (!error && !c->slot_states) c->native_status = FK_EMPTY;
    if (!c->slot_states || c->slot_states != prev) {
        record(c, FK_WAIT, FK_OK);
        return;
    }
    unsigned requests, final_requests;
#if FK_SD_ENABLE_754_WRITE
    if (!c->activated && c->busy_backoff) {
        --c->busy_backoff;
        error = scan(c, api, &requests);
        if (error) {
            c->busy_backoff = 0;
            record(c, FK_SAFE, error);
        } else if (!requests) {
            c->busy_backoff = 0;
            record(c, FK_WAIT, FK_OK);
        }
        return;
    }
#endif
    record(c, FK_SCAN, FK_OK);
    error = scan(c, api, &requests);
    if (error) {
        record(c, FK_SAFE, error);
        return;
    }
    if (c->activated || !requests) {
        record(c, c->activated ? FK_VERIFIED_READONLY : FK_WAIT, FK_OK);
        return;
    }
#if FK_SD_ENABLE_754_WRITE
    c->request = c->scanned;
    c->baseline_dma = LOAD(c->ipu.dma);
    c->baseline_reset = LOAD(c->ipu.resets);
    c->telemetry.proof_flags = 0;
    c->telemetry.last_failure_offset = UINT32_MAX;
#endif
    record(c, FK_READ, FK_OK);
    int fd = open_file(c, api, requests - 1, "FWEXT\\PCNNP754.BIN");
    if (fd < 0) {
        record(c, fd == FK_MISSING ? FK_REJECTED : FK_SAFE, FK_IO);
        return;
    }
    error = close_file(c, api, fd, validate(c, api, fd));
    if (error) {
        int fatal = error == FK_MOUNT || error == FK_CHANGED || error == FK_IO || error == FK_SLEEP;
        record(c, fatal ? FK_SAFE : FK_REJECTED, error);
        return;
    }
#if FK_SD_ENABLE_754_WRITE
    c->telemetry.proof_flags |= FK_STAGED_VALID;
    int same = compare_live(c);
    if (same < 0) {
        record(c, FK_REJECTED, FK_ROM_MISMATCH);
        return;
    }
#endif
    error = scan(c, api, &final_requests);
#if FK_SD_ENABLE_754_WRITE
    if (!error && c->request != c->scanned) error = FK_CHANGED;
#endif
    if (error || final_requests != requests) {
        record(c, FK_SAFE, error ? error : FK_CHANGED);
        return;
    }
#if FK_SD_ENABLE_754_WRITE
    if (!publish(c, api, same)) return;
#endif
    c->verified_crc32 = c->candidate_crc;
    copy(c->verified_sha256, c->candidate_sha, 32);
    c->activated = 1;
#if FK_SD_ENABLE_754_WRITE
    c->telemetry.transition_reason = FK_VERIFY_OK;
    record(c, FK_ACTIVE, FK_OK);
#else
    record(c, FK_VERIFIED_READONLY, FK_OK);
#endif
    log_event(c, c->verified_crc32);
    for (unsigned i = 0; i < 32; i += 4) log_event(c, little(c->verified_sha256 + i));
}

void fk_poll(struct fk_control *c, const struct fk_rom *api)
{
    if (__atomic_exchange_n(&c->busy, 1, __ATOMIC_ACQUIRE)) return;
    if (!c->safe_latched && c->state != FK_REJECTED &&
        (!FK_SD_ENABLE_754_WRITE || c->state != FK_FAULT_ISOLATED)) {
        __atomic_add_fetch(&c->telemetry.snapshot_seq, 1, __ATOMIC_ACQ_REL);
        c->sampled_ipu_seq = __atomic_load_n(&c->ipu.seq, __ATOMIC_ACQUIRE);
        c->telemetry.transition_reason = FK_OBSERVE_TICK;
        if (__atomic_load_n(&c->ipu.pending, __ATOMIC_ACQUIRE)) ++c->telemetry.quiesce_waits;
        observe(c, api);
#if FK_SD_ENABLE_754_WRITE
        /* A failed bounded release poisons the whole epoch. Discard stale
         * counts only in an open gate. The sentinel also defeats a delayed
         * ready CAS and prevents any future write or counter resurrection. */
        if (LOAD(c->ipu.gap) && !(LOAD(c->ipu.gate_word) & CLOSED))
            __atomic_store_n(&c->ipu.gate_word, RETIRED, __ATOMIC_RELEASE);
        if (c->staging_raw) {
            api->release(c->staging_raw);
            c->staging_raw = NULL;
        }
#endif
        __atomic_add_fetch(&c->telemetry.snapshot_seq, 1, __ATOMIC_RELEASE);
    }
    __atomic_store_n(&c->busy, 0, __ATOMIC_RELEASE);
}

void fk_worker(struct fk_control *c)
{
    __atomic_add_fetch(&c->telemetry.snapshot_seq, 1, __ATOMIC_ACQ_REL);
    c->started = 1;
    __atomic_add_fetch(&c->telemetry.snapshot_seq, 1, __ATOMIC_RELEASE);
    while (!c->safe_latched && c->state != FK_REJECTED) {
#if FK_SD_ENABLE_754_WRITE
        /* The admission hooks resolve ownership through the task registry.
         * Keep the worker registered for the lifetime of an isolated gate. */
        if (c->state == FK_FAULT_ISOLATED) {
            fk_api.delay(500);
            continue;
        }
#endif
        if (fk_api.delay(500)) {
            __atomic_add_fetch(&c->telemetry.snapshot_seq, 1, __ATOMIC_ACQ_REL);
#if FK_SD_ENABLE_754_WRITE
            if (c->activated) {
                if (!healthy(c)) isolate_unhealthy(c, FK_SLEEP);
                else if (noop_matches_rom(c)) {
                    c->activated = 0;
                    record(c, FK_SAFE, FK_SLEEP);
                } else rollback(c, &fk_api, FK_SLEEP, 0, 0);
            } else {
                record(c, FK_SAFE, FK_SLEEP);
            }
#else
            record(c, FK_SAFE, FK_SLEEP);
#endif
            __atomic_add_fetch(&c->telemetry.snapshot_seq, 1, __ATOMIC_RELEASE);
#if FK_SD_ENABLE_754_WRITE
            if (c->telemetry.rollback_pending) continue;
#endif
            break;
        }
        fk_poll(c, &fk_api);
    }
    fk_api.exit_task();
}

/* A single boot-task call site serializes registration. The same ROM task
 * registry used by task_create also lets a later invocation detect ownership.
 * Only inspect aligned Pool 0 controls in the allocator's current span. */
static int registered(void)
{
    uintptr_t base = *fk_api.pool_base;
    uint32_t bytes = *fk_api.pool_bytes;
    if (!base || bytes < FK_ALLOC) return 1;
    for (unsigned i = 1; i <= 768; i++) {
        uintptr_t p = fk_api.registry[2*i+1];
        if ((p & 63) || p - base > bytes - sizeof(struct fk_control)) continue;
        const volatile struct fk_control *old = (const volatile struct fk_control *)p;
        if (old->magic == FK_MAGIC && old->version == 1 && old->id == (int)i) return 1;
    }
    return 0;
}

void fk_register(void)
{
    if (registered()) return;
    void *raw = fk_api.alloc(FK_ALLOC, 0);
    if (!raw) return;
    uintptr_t aligned = ((uintptr_t)raw + FK_CHUNK - 1) & ~(uintptr_t)(FK_CHUNK - 1);
    struct fk_control *c = (struct fk_control *)aligned;
    for (unsigned i = 0; i < sizeof(*c); i++) ((uint8_t *)c)[i] = 0;
    c->raw = (uintptr_t)raw;
    c->magic = FK_MAGIC;
    c->version = c->boot_gen = c->hook_hit_count = 1;
    c->telemetry.boot_gen = c->boot_gen;
    c->telemetry.gate_state = FK_SD_ENABLE_754_WRITE ? FK_OPEN : FK_OBSERVING;
    c->telemetry.transition_reason = FK_BOOT_INIT;
    c->telemetry.last_failure_offset = UINT32_MAX;
    c->telemetry.proof_flags = FK_BUILD_PROOF;
    c->proc = 1;
    c->priority = 40;
    c->stack = 0x4000;
    copy((uint8_t *)c->name, (const uint8_t *)"FKSDRO", 7);
    fk_api.create(c->task, fk_worker, c->descriptor);
    if (c->id < 1) {
        fk_api.release(raw);
        return;
    }
    /* Never free storage that may be referenced by a registered native task. */
    if (c->id > 768 || c->registered_id != c->id ||
        fk_api.registry[2*c->id+1] != aligned) {
        record(c, FK_SAFE, FK_REGISTER);
        return;
    }
    record(c, FK_BASE, FK_OK);
    __atomic_store_n(&c->ipu.published, FK_MAGIC, __ATOMIC_RELEASE);
    fk_api.start(c->task, c);
}
