/* FurryKON | CC BY-NC-SA 4.0 with EXCEPTIONS.md */
#ifndef FK_SD_LOADER_H
#define FK_SD_LOADER_H
#include <stddef.h>
#include <stdint.h>

#ifndef FK_SD_ENABLE_754_WRITE
#define FK_SD_ENABLE_754_WRITE 0
#endif
#if FK_SD_ENABLE_754_WRITE != 0
#error "B2 has no firmware commit mode"
#endif
#if defined(FK_SD_HOST_SIM) && !__STDC_HOSTED__
#error "Host simulation requires a hosted build"
#endif

enum {
    FK_PAYLOAD = 0x1781c6, FK_HEADER = 0xb0, FK_SLOT = 0x180000,
    FK_CHUNK = 2048, FK_ALLOC = 4096 + FK_CHUNK, FK_MAGIC = 0x44534b46,
    FK_VOL_STRIDE = 0xe0, FK_VOL_NAME = 0x10, FK_VOL_STATUS = 0x70
};
#define FK_MISSING ((int32_t)0x80000010u)
#define FK_EMPTY ((int32_t)0x80001003u)

enum fk_state {
    FK_BASE, FK_WAIT, FK_SCAN, FK_READ, FK_VERIFIED_READONLY, FK_SAFE, FK_REJECTED
};
enum fk_error {
    FK_OK, FK_MOUNT, FK_FLAG, FK_IO, FK_REQUEST, FK_CONFLICT, FK_CHANGED,
    FK_SIZE, FK_FORMAT, FK_HEADER_CRC, FK_PAYLOAD_CRC, FK_SHA, FK_SLEEP, FK_REGISTER
};

struct fk_hash {
    uint32_t h[8], bytes;
    uint8_t partial[64];
};

struct fk_event {
    uint32_t poll, state, error, detail;
};

struct fk_control {
    union {
        uint8_t task[64];
        int32_t id;
    };
    union {
        uint8_t descriptor[64];
        struct {
            uint32_t proc, priority, stack;
            uint8_t option;
            char name[11];
            uint16_t registered_id;
        };
    };
    union {
        uint8_t owner[128];
        struct {
            uint32_t magic, version, boot_gen, state, last_err, safe_latched;
            uint32_t slot_states, hook_hit_count, poll_count, verified_crc32;
            uint8_t verified_sha256[32];
            uintptr_t raw;
            uint32_t events, busy, activated, started, opened, closed, bytes_read;
            int32_t native_status;
        };
    };
    union {
        uint8_t scratch[256];
        struct {
            uint8_t header[64];
            char path[48];
            uint8_t candidate_sha[32];
            uint32_t candidate_crc;
        };
    };
    union {
        uint8_t workspace[512];
        struct fk_hash hash;
    };
    struct fk_event ring[64];
    uint8_t buffer[FK_CHUNK];
};
_Static_assert((offsetof(struct fk_control, buffer) & 63) == 0 && (FK_CHUNK & 63) == 0,
               "exclusive cache lines for SD reads");
_Static_assert(offsetof(struct fk_control, magic) == 0x80, "control ABI");
_Static_assert(offsetof(struct fk_control, ring) == 0x400, "ring ABI");
_Static_assert(sizeof(struct fk_control) == 4096, "one control page");
_Static_assert(offsetof(struct fk_control, registered_id) == 0x58 &&
               offsetof(struct fk_control, raw) == 0xc8 &&
               offsetof(struct fk_control, events) == 0xd0 &&
               offsetof(struct fk_control, native_status) == 0xec &&
               offsetof(struct fk_control, buffer) == 0x800, "FKB3 projection ABI");

#define FK_PROJECT_VERSION "FurryKON v1.3.0-b3.1-ro"
#if defined(FK_SD_HOST_SIM) && !defined(FK_BUILD_TAG)
#define FK_BUILD_TAG "b3.1-ro-local"
#endif
struct fk_fkb3 {
    uint32_t magic, version, length, flags;
    uint64_t tail_free;
    uint32_t boot_step, dma_count, ready_754, mount_ready;
    uint8_t slot_a, slot_b, pad[2];
    uint32_t fsm_a, fsm_b;
    char project_version[32], build_tag[24];
    uint8_t reserved[0x80 - 0x6c];
    uint8_t status[72], skipped_pointer[8], counters[32];
    uint8_t private_area[0x400 - 0xf0], ring[1024], skipped_buffer[2048];
};
_Static_assert(sizeof(struct fk_fkb3) == 4096 &&
               offsetof(struct fk_fkb3, project_version) == 0x34 &&
               offsetof(struct fk_fkb3, build_tag) == 0x54 &&
               offsetof(struct fk_fkb3, status) == 0x80 &&
               offsetof(struct fk_fkb3, counters) == 0xd0 &&
               offsetof(struct fk_fkb3, ring) == 0x400, "FKB3 v1");
uint32_t fk_build_fkb3_snapshot(struct fk_fkb3 *);

typedef void (*fk_task)(struct fk_control *);
struct fk_rom {
    void *(*alloc)(uint32_t, uint32_t);
    void (*release)(void *);
    void (*create)(void *, fk_task, void *);
    void (*start)(void *, void *);
    void (*exit_task)(void);
    int32_t (*delay)(uint32_t);
    int32_t (*open)(const char *, uint32_t, uint32_t);
    int32_t (*close)(int32_t);
    int32_t (*read)(int32_t, void *, uint32_t, uint32_t *);
    volatile const uint32_t *ready;
    volatile const uint8_t *vol_table;
    volatile const uintptr_t *registry;
    volatile const uint32_t *pool_bytes;
    volatile const uintptr_t *pool_base;
    int32_t (*mount_status)(uint32_t);
};

extern const struct fk_rom fk_api __attribute__((visibility("hidden")));
void fk_register(void);
void fk_worker(struct fk_control *);
void fk_poll(struct fk_control *, const struct fk_rom *);

#ifdef FK_SD_HOST_SIM
void fk_test_cache(const uint8_t *buffer, int before);
extern uintptr_t fk_test_handle;
extern uint32_t fk_test_live[5];
void fk_test_after_copy(void);
extern const uint8_t *fk_test_digest;
uint32_t fk_crc32(const uint8_t *, uint32_t);
void fk_sha256(const uint8_t *, uint32_t, uint8_t [32]);
int fk_simulate(uint8_t slot[FK_SLOT], const uint8_t payload[FK_PAYLOAD],
                const uint8_t header_digest[32], uint8_t undo[FK_PAYLOAD],
                uint32_t cancel_at, int verify_error);
#endif
#endif
