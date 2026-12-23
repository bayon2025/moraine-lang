OUTPUT_FORMAT(elf32-i386)
ENTRY(moraine_user_start)
SECTIONS {
  . = 0x40000000;
  .payload : {
    KEEP(*(.user.entry))
    *(.text .text.*)
    *(.rodata .rodata.*)
  }
  .data : { *(.data .data.*) }
  .bss : { *(.bss .bss.*) *(COMMON) }
  .unsupported : { *(.got .got.* .plt .plt.* .iplt .igot.plt .rel.* .rela.* .dynamic .dynsym .dynstr) }
  /DISCARD/ : { *(.eh_frame .eh_frame.* .comment .note.GNU-stack .llvm_addrsig) }
}
ASSERT(moraine_user_start == ADDR(.payload), "app entry must be at payload offset zero")
ASSERT(SIZEOF(.payload) > 0 && SIZEOF(.payload) <= 4096, "app payload must fit one page")
ASSERT(SIZEOF(.unsupported) == 0, "app dynamic linkage and relocations are unsupported")
ASSERT(SIZEOF(.data) == 0 && SIZEOF(.bss) == 0, "app writable globals are unsupported")
