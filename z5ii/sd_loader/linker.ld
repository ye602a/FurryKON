/* FurryKON | CC BY-NC-SA 4.0 with EXCEPTIONS.md */
ENTRY(fk_entry)
SECTIONS {
    . = IMAGE_BASE;
    .text : { *(.text.entry) *(.text.ipu) *loader.o(.text .text.*) }
    .rodata : { *(.rodata.api) *loader.o(.rodata .rodata.*) . = ALIGN(4); }
    .ptp IMAGE_BASE + PTP_OFFSET : {
        *(.ptp.entry)
        *ptp.o(.text .text.*)
        *ptp.o(.rodata .rodata.*)
        . = ALIGN(4);
    }
    .data : { *(.data .data.* .got*) }
    .bss : { *(.bss .bss.* COMMON) }
    /DISCARD/ : { *(.comment .note* .llvm_addrsig) }
}
ASSERT(fk_entry == IMAGE_BASE, "bad entry")
ASSERT(fk_ptp_lookup == IMAGE_BASE + PTP_OFFSET, "bad PTP entry")
ASSERT(fk_ptp_descriptor == fk_ptp_lookup + 64, "bad PTP row")
ASSERT(SIZEOF(.data) + SIZEOF(.bss) == 0, "writable image")
ASSERT(. - IMAGE_BASE <= 65536, "oversized image")
