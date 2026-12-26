/* FurryKON | CC BY-NC-SA 4.0 with EXCEPTIONS.md
 * Finite host model. Each step is a possible preemption boundary, including
 * a successful ready test before the reservation CAS. No target entry point. */
#ifdef FK_SD_HOST_SIM
#include "fk_sd_loader.h"
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr,"line %d: %s\n",__LINE__,#x); exit(1); } } while (0)
#define CLOSED (1u << 31)
enum phase {
    READY, BEFORE_CAS, RESERVED, AAE0, ENQUEUED, AB84, AEAC, DRIVER, C594, C5C0,
    AF04, ISR, RING, A434, A4D8, A4F4, REPLY, RETURNED, DONE
};
enum route { NORMAL, NULL_NODE, NO_NODE, BIT13_ERROR, REQUEUE, ROUTES };
struct job {
    enum phase pc;
    unsigned callbacks, retried, returning;
};
struct state {
    unsigned admission, queued, service, driver, device, irq, produced, consumed;
    unsigned replies, callbacks, gap, reset, dma, media_changed, blocked;
    struct job job[2];  /* event 4 and event 8 */
};
static unsigned states, passes, rejects, scenarios;
static unsigned char visited[DONE+1][DONE+1][2][2][2][2][2][2];

static int admit(struct state *s, unsigned expected)
{
    _Atomic unsigned word = s->admission;
    if (expected & CLOSED || (expected & ~CLOSED) >= 16) return 0;
    if (!atomic_compare_exchange_strong(&word,&expected,expected+1)) return 0;
    s->admission = atomic_load(&word);
    return 1;
}

static void close_gate(struct state *s)
{
    _Atomic unsigned word = s->admission;
    atomic_fetch_or(&word,CLOSED);
    s->admission = atomic_load(&word);
}

static int may_copy(const struct state *s)
{
    return s->admission == CLOSED && !s->queued && !s->service && !s->driver &&
        !s->device && !s->irq && s->produced == s->consumed && !s->replies &&
        !s->callbacks && !s->gap && !s->reset && !s->dma && !s->media_changed;
}

static void step(struct state *s, unsigned k, enum route route)
{
    struct job *j = s->job+k;
    switch (j->pc) {
    case READY: break;
    case BEFORE_CAS:
        if (!admit(s,s->admission)) { ++s->blocked; j->pc=DONE; return; }
        break;
    case RESERVED:
        if (route==NULL_NODE) {
            --s->admission;
            s->gap=1;
            j->pc=DONE;
            return;
        }
        break;
    case AAE0: ++s->queued; break;
    case ENQUEUED: j->returning=1; break; /* event posted, still inside AB84 */
    case AB84: ++s->service; --s->queued; break;
    case AEAC: ++s->driver; break;
    case DRIVER:
        if (route==NO_NODE || route==BIT13_ERROR) {
            /* -3/-4: firmware may still register the job. Never infer idle. */
            s->gap=1; --s->driver; --s->service; j->pc=DONE; return;
        }
        ++s->device;
        break;
    case C594: break;
    case C5C0: --s->driver; break;
    case AF04: --s->service; ++s->irq; break;
    case ISR: ++s->produced; --s->irq; break;
    case RING: ++s->consumed; ++s->service; break;
    case A434:
        if (route==REQUEUE && !j->retried) {
            j->retried=1; --s->service; ++s->irq; j->pc=ISR; return;
        }
        --s->device;
        ++s->replies;
        break;
    case A4D8: ++s->callbacks; break;
    case A4F4: CHECK(++j->callbacks==1); --s->callbacks; break;
    case REPLY: --s->replies; break;
    case RETURNED: --s->service; break;
    default: CHECK(0);
    }
    ++j->pc;
}

static void explore(struct state s, const enum route route[2])
{
    unsigned a=s.job[0].pc,b=s.job[1].pc;
    unsigned char *seen=&visited[a][b][s.job[0].retried][s.job[1].retried]
        [!!(s.admission&CLOSED)][!!s.gap][s.job[0].returning][s.job[1].returning];
    if (*seen) return;
    *seen=1;
    ++states;
    /* The independent oracle uses program locations, not observed counts. */
    if (may_copy(&s)) {
        ++passes;
        CHECK(!s.job[0].returning && !s.job[1].returning);
        CHECK((a<=BEFORE_CAS || a==DONE) && (b<=BEFORE_CAS || b==DONE));
        for (unsigned fault=0;fault<4;fault++) {
            struct state changed=s;
            if (fault==0) changed.reset=1;
            if (fault==1) changed.dma=1;
            if (fault==2) changed.media_changed=1;
            if (fault==3) changed.produced+=16; /* identical modulo indices */
            CHECK(!may_copy(&changed));
        }
    } else ++rejects;
    CHECK(s.produced>=s.consumed && s.produced-s.consumed<=2);
    if (!(s.admission&CLOSED)) {
        struct state next=s;
        close_gate(&next);
        CHECK(!admit(&next,s.admission)); /* stale CAS after close */
        explore(next,route);
    }
    if (a==DONE && b==DONE && !s.job[0].returning && !s.job[1].returning) {
        CHECK(!(s.admission&~CLOSED) && !s.queued && !s.service && !s.driver &&
              !s.device && !s.irq && !s.replies && !s.callbacks && s.produced==s.consumed);
    }
    for (unsigned k=0;k<2;k++) {
        /* The service can run before the producer returns from AB84,
         * even through the entire callback and protocol reply. */
        if (s.job[k].returning) {
            struct state next=s;
            next.job[k].returning=0;
            --next.admission;
            explore(next,route);
        }
        if (s.job[k].pc==DONE) continue;
        struct state next=s;
        step(&next,k,route[k]);
        explore(next,route);
    }
}

static void missed_counts(void)
{
    struct state s={0};
    step(&s,0,NORMAL);
    step(&s,0,NORMAL);
    for (int i=0;i<2;i++) {
        struct state snap=s;
        close_gate(&snap);
        CHECK(!snap.queued && !snap.device && !may_copy(&snap));
        if (!i) {
            CHECK(s.job[0].pc==RESERVED && s.admission==1);
            while (s.job[0].pc!=AEAC) step(&s,0,NORMAL);
            s.job[0].returning=0;
            --s.admission;
        } else CHECK(s.service==1 && !s.admission);
    }
}

/* Option A. The payload is staged once. Rollback comes exclusively from ROM.
 * The mock owner excludes new hardware readers for the entire transaction. */
static void transaction(unsigned stop, int readback, int fail_restore)
{
    static uint8_t rom[FK_SLOT], live[FK_SLOT];
    memset(rom,0x51,sizeof(rom));
    memcpy(live,rom,sizeof(live));
    uint8_t *stage=malloc(FK_PAYLOAD);
    CHECK(stage);
    memset(stage,0xa6,FK_PAYLOAD);
    struct state s={0};
    close_gate(&s);
    CHECK(may_copy(&s));
    enum fk_gate gate=FK_CLOSED_IDLE;
    uint8_t *dst=live+FK_HEADER;
    if (stop) {
        gate=FK_WRITING;
        memcpy(dst,stage,stop);
        if (readback) dst[FK_PAYLOAD-1]^=1;
        if (stop!=FK_PAYLOAD || memcmp(dst,stage,FK_PAYLOAD)) {
            gate=FK_RESTORING;
            memcpy(dst,rom+FK_HEADER,FK_PAYLOAD);
            if (fail_restore) dst[0]^=1;
            if (memcmp(live,rom,FK_SLOT)) gate=FK_GATE_FAULT_ISOLATED;
        }
    }
    if (gate!=FK_GATE_FAULT_ISOLATED) {
        CHECK(!memcmp(dst,stage,FK_PAYLOAD) || !memcmp(live,rom,FK_SLOT));
        s.admission=0;
        gate=FK_OPEN;
    }
    CHECK((gate==FK_GATE_FAULT_ISOLATED)==fail_restore);
    CHECK(!memcmp(live,rom,FK_HEADER) &&
          !memcmp(dst+FK_PAYLOAD,rom+FK_HEADER+FK_PAYLOAD,FK_SLOT-FK_HEADER-FK_PAYLOAD));
    CHECK((s.admission==CLOSED)==fail_restore);
    if (!fail_restore && (stop!=FK_PAYLOAD || readback)) CHECK(!memcmp(live,rom,FK_SLOT));
    if (!readback && stop==FK_PAYLOAD) CHECK(!memcmp(dst,stage,FK_PAYLOAD));
    free(stage);
    ++scenarios;
}

int main(void)
{
    missed_counts();
    for (enum route a=NORMAL;a<ROUTES;a++) {
        for (enum route b=NORMAL;b<ROUTES;b++) {
            const enum route routes[2]={a,b};
            memset(visited,0,sizeof(visited));
            explore((struct state){.produced=15,.consumed=15},routes);
        }
    }
    const unsigned cuts[]={0,1,FK_PAYLOAD/2,0x133f50,FK_PAYLOAD-6,FK_PAYLOAD-5,
                           FK_PAYLOAD-4,FK_PAYLOAD-3,FK_PAYLOAD-2,FK_PAYLOAD-1};
    for (unsigned i=0;i<sizeof(cuts)/sizeof(*cuts);i++) {
        transaction(cuts[i],0,0);
        if (cuts[i]) transaction(cuts[i],0,1);
    }
    transaction(FK_PAYLOAD,0,0);
    transaction(FK_PAYLOAD,1,0);
    transaction(FK_PAYLOAD,1,1);
    printf("PASS 2 misses, 25 route pairs, %u states (%u safe/%u refused), %u transactions\n",
           states,passes,rejects,scenarios);
    return 0;
}
#endif
