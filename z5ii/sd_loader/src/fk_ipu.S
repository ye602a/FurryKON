/* FurryKON | CC BY-NC-SA 4.0 with EXCEPTIONS.md
 * Hot path: no C, SIMD, native locks, MMIO or retry loops. Each displaced
 * BL uses BL to this stub and B to the original callee, retaining its LR.
 * Other sites use B in both directions and replay one instruction. */
.section .text.ipu,"ax"
.macro observe name, kind
.global fk_hook_\name
fk_hook_\name:
    stp x8, x9, [sp, #-96]!
    stp x10, x11, [sp, #16]
    stp x12, x13, [sp, #32]
    stp x14, x15, [sp, #48]
    stp x16, x17, [sp, #64]
    mrs x9, nzcv
    stp x9, x30, [sp, #80]
    mov w8, #\kind
    bl observe_ipu
    ldp x9, x30, [sp, #80]
    msr nzcv, x9
    ldp x16, x17, [sp, #64]
    ldp x14, x15, [sp, #48]
    ldp x12, x13, [sp, #32]
    ldp x10, x11, [sp, #16]
    ldp x8, x9, [sp], #96
.endm
.macro resume name
.global fk_resume_\name
fk_resume_\name:
    b .                        // Builder binds after placement.
.endm

observe ready, 0
    mov x8, #0xaf60
resume ready
observe submit4, 1
    orr w8, wzr, #31
resume submit4
observe submit8, 1
    mov w8, #34
resume submit8
observe complete, 2
    ldr x28, [x26, #0x30]
resume complete
observe dma_boot, 3
resume dma_boot
observe dma_late, 3
resume dma_late
observe reset, 4
resume reset

observe_ipu:
    cbnz w8, 2f
    ldr x9, [sp, #88]
    sub x9, x9, #4
    mov x10, #0x40c80000
    sub x9, x9, x10
    .irp caller,0x8c20,0x8f14,0x91f0,0x9518,0x9528,0x9d00,0xa06c,0xa3cc,0xa654,0xa7f8
    mov w10, #\caller
    cmp x9, x10
    b.eq done
    .endr
    b locate
2:  cmp w8, #3
    b.ne locate
    ldr x9, =0xa013cc000
    cmp x1, x9
    b.ne done
    cbz w3, done

// Bounded lookup by the native task registry. Reject unaligned pointers
// and anything outside the C 1.20 General pool before dereferencing it.
locate:
    ldr x9, =0xa03366520
    ldr x10, =0xa1702b000
    ldr x11, =0xa17b2a000
    mov w12, #0
    mov w13, #0x4b46
    movk w13, #0x4453, lsl #16
next:
    cmp w12, #768
    b.hs done
    add w12, w12, #1
    ldp x14, x15, [x9, #16]!
    cmp x14, x12
    b.ne next
    tst x15, #2047
    b.ne next
    cmp x15, x10
    b.lo next
    cmp x15, x11
    b.hi next
    add x16, x15, #0x304
    ldar w14, [x16]
    cmp w14, w13
    b.ne next
    ldr w14, [x15, #0x80]
    cmp w14, w13
    b.ne next
    ldr w14, [x15]
    cmp w14, w12
    b.ne next
    ldrh w14, [x15, #0x58]
    cmp w14, w12
    b.ne next
    ldr w14, [x15, #0x84]
    cmp w14, #1
    b.ne next
    ldr w14, [x15, #0x4c]
    lsl w17, w13, #8
    and w14, w14, #0xffffff00
    cmp w14, w17
    b.ne next
    ldr w14, [x15, #0x50]
    mov w17, #0x5244
    movk w17, #0x4f, lsl #16
    cmp w14, w17
    b.ne next
    add x15, x15, #0x300

// One bounded attempt. A lost observation permanently taints this boot.
// w16 holds the odd generation until all counter stores are published.
    ldaxr w16, [x15]
    tbnz w16, #0, lost
    add w16, w16, #1
    stxr w17, w16, [x15]
    cbnz w17, lost
    dmb ish
    cbz w8, unknown
    cmp w8, #3
    b.eq dma
    b.hi reset_seen
    str wzr, [x15, #36]
    cmp w8, #1
    csel x9, x19, x26, eq
    ldr x10, =0xa02fbaae0
    sub x10, x9, x10
    mov w11, #0x48
    udiv x12, x10, x11
    cmp x12, #16
    b.hs anomaly
    msub x10, x12, x11, x10
    cbnz x10, anomaly
    mov w11, #1
    lsl w11, w11, w12
    ldr w10, [x15, #12]
    cmp w8, #2
    b.eq complete_seen
    tst w10, w11
    b.ne anomaly
    // Only the A01C producer's A8 descriptor has the established +1c ABI.
    ldr x13, [x9, #0x30]
    ldr x14, =0x40c8a318
    cmp x13, x14
    b.ne publish
    ldr w13, [x9, #0x28]
    cmp w13, #0xa8
    b.ne anomaly
    cbnz w0, anomaly
    ldr x13, [x9, #0x20]
    tst x13, #3
    b.ne anomaly
    // The descriptor is still owned by the native service. Accept only
    // aligned native DRAM, never a peripheral, ROM or WB alias.
    ldr x14, =0xa00000000
    cmp x13, x14
    b.lo anomaly
    ldr x14, =0xa3fffff58
    cmp x13, x14
    b.hi anomaly
    ldr w13, [x13, #0x1c]
    cmp w13, #9
    b.ne publish
    orr w10, w10, w11
    str w10, [x15, #12]
    ldr w13, [x15, #16]
    adds w13, w13, #1
    b.cs anomaly
    str w13, [x15, #16]
    add x14, x15, #44
    str w13, [x14, x12, lsl #2]
    mov w11, #0
1:  sub w12, w10, #1
    add w11, w11, #1
    ands w10, w10, w12
    b.ne 1b
    ldr w12, [x15, #24]
    cmp w11, w12
    b.ls publish
    str w11, [x15, #24]
    b publish

complete_seen:
    tst w10, w11
    b.eq publish
    bic w10, w10, w11
    str w10, [x15, #12]
    add x14, x15, #44
    ldr w13, [x14, x12, lsl #2]
    str w13, [x15, #40]
    ldr w13, [x15, #20]
    add w13, w13, #1
    str w13, [x15, #20]
    b publish
dma:
    ldr w9, [x15, #28]
    add w9, w9, #1
    str w9, [x15, #28]
    mov w9, #7
    str w9, [x15, #36]
    b publish
reset_seen:
    ldr w9, [x15, #32]
    add w9, w9, #1
    str w9, [x15, #32]
    mov w9, #8
    str w9, [x15, #36]
    str wzr, [x15, #12]       // Invalidate associations, never count retirement.
    b anomaly
unknown:
    mov w9, #9
    str w9, [x15, #36]
anomaly:
    mov w9, #1
    str w9, [x15, #8]
publish:
    add w16, w16, #1
    stlr w16, [x15]
done:
    ret
lost:
    clrex
    mov w9, #1
    add x15, x15, #8
    stlr w9, [x15]
    ret
.ltorg
