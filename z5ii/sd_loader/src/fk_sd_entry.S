/* FurryKON | CC BY-NC-SA 4.0 with EXCEPTIONS.md */
.section .text.entry,"ax"
.global fk_entry
.type fk_entry, %function
fk_entry:
    // The replaced BL has no live SIMD arguments. Preserve the vector
    // bank too when the EL1 task has FP access.
    sub sp, sp, #192
    stp x0, x1, [sp]
    stp x2, x3, [sp, #16]
    stp x4, x5, [sp, #32]
    stp x6, x7, [sp, #48]
    stp x8, x9, [sp, #64]
    stp x10, x11, [sp, #80]
    stp x12, x13, [sp, #96]
    stp x14, x15, [sp, #112]
    stp x16, x17, [sp, #128]
    stp x18, x30, [sp, #144]
    mrs x8, nzcv
    mrs x9, cpacr_el1
    stp x8, x19, [sp, #160]
    mov x19, x9
    tbz x9, #20, 1f
    mrs x8, fpcr
    mrs x9, fpsr
    stp x8, x9, [sp, #176]
    sub sp, sp, #512
    .irp n,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    str q\n, [sp, #(16*\n)]
    .endr
1:  bl fk_register
    tbz x19, #20, 2f
    .irp n,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    ldr q\n, [sp, #(16*\n)]
    .endr
    add sp, sp, #512
    ldp x8, x9, [sp, #176]
    msr fpcr, x8
    msr fpsr, x9
2:  ldp x8, x19, [sp, #160]
    msr nzcv, x8
    ldp x0, x1, [sp]
    ldp x2, x3, [sp, #16]
    ldp x4, x5, [sp, #32]
    ldp x6, x7, [sp, #48]
    ldp x8, x9, [sp, #64]
    ldp x10, x11, [sp, #80]
    ldp x12, x13, [sp, #96]
    ldp x14, x15, [sp, #112]
    ldp x16, x17, [sp, #128]
    ldp x18, x30, [sp, #144]
    add sp, sp, #192
    // IP0 is call-clobbered and dead at this BL. Preserve the original LR.
    ldr x16, fk_api+32
    br x16
.size fk_entry, .-fk_entry

.section .rodata.api,"a"
.balign 8
.global fk_api
.hidden fk_api
fk_api:
    .quad 0x40d3168c, 0x40d316cc, 0x40d32714, 0x40d32848
    .quad 0x40185d98, 0x40187b18
    .quad 0x402e6a04, 0x402e6a64, 0x402e6bd4
    .quad 0xa04c59708, 0xa04c59740
    .quad 0xa03366520, 0xa033664e8, 0xa033664f0
    .quad 0x408d1468

// Only the outer ordinary-command tail branch enters here. No stack frame,
// no BL and no cache update for the diagnostic row. IP0 is caller-saved.
.section .ptp.entry,"ax"
.global fk_ptp_lookup
.type fk_ptp_lookup, %function
fk_ptp_lookup:
    mov w16, #0x94f0
    cmp w0, w16
    b.eq 1f
    mov w16, #0x3b7c
    movk w16, #0x4080, lsl #16
    br x16
1:  adr x0, fk_ptp_descriptor
    ret
.size fk_ptp_lookup, .-fk_ptp_lookup

.balign 64
.global fk_ptp_descriptor
.type fk_ptp_descriptor, %object
fk_ptp_descriptor:
    .word 0x94f0, 1, 0, 0, 0, 0, 0, 0
    // Builder fills +28/+30 only, after the RX cave has been selected.
    .quad 0, 0, 0, 0
.size fk_ptp_descriptor, .-fk_ptp_descriptor
