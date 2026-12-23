OUTPUT_FORMAT(elf32-i386)
ENTRY(_start)
PHDRS {
  text PT_LOAD FLAGS(5);
  data PT_LOAD FLAGS(6);
}
SECTIONS {
  . = 0x00100000;
  kernel_rx_start = .;
  .multiboot ALIGN(4) : { KEEP(*(.multiboot)) } :text
  .text ALIGN(16) : { *(.text.boot) *(.text .text.*) } :text
  .rodata ALIGN(16) : { *(.rodata .rodata.*) } :text
  kernel_rx_end = .;
  . = ALIGN(4096);
  kernel_rw_start = .;
  .data : { *(.data .data.*) } :data
  .bss ALIGN(16) (NOLOAD) : { *(.bss.idt) *(.bss.timer) *(.bss.stack) *(.bss .bss.*) *(COMMON) } :data
  kernel_rw_end = .;
  /DISCARD/ : { *(.eh_frame .eh_frame.* .comment .note.GNU-stack .llvm_addrsig) }
}
ASSERT(SIZEOF(.multiboot) == 12, "expected exactly one Multiboot v1 header")
ASSERT(_start >= ADDR(.text) && _start < ADDR(.text) + SIZEOF(.text), "entry must be in text")
ASSERT(ADDR(.bss) + SIZEOF(.bss) < 0x00400000, "boot sample exceeds the defined low-memory range")

