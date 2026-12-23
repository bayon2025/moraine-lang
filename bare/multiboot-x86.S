/* GNU Multiboot v1 enters with flat 32-bit segments, paging disabled.
 * Do not reload segment registers: the loader's GDTR need not be usable. */
.section .multiboot,"a",@progbits
.balign 4
.long 0x1badb002
.long 0
.long -(0x1badb002)

.section .text.boot,"ax",@progbits
.global _start
.type _start,@function
_start:
    cli
    cld
    cmpl $0x2badb002, %eax
    jne .bad_loader
    movl $stack_top, %esp
    andl $-16, %esp
    xorl %ebp, %ebp
    call serial_init
    subl $12, %esp
    pushl $MORAINE_NEGATIVE
    call moraine_entry
    addl $16, %esp
    movl %eax, %ebx
    call serial_flush
    movl $0x10, %eax
    testl %ebx, %ebx
    jz .signal
    movl $0x11, %eax
    jmp .signal
.bad_loader:
    movl $0x12, %eax
.signal:
    /* Optional QEMU test device; on a machine without it, halt below. */
    movw $0xf4, %dx
    outl %eax, %dx
.halt:
    hlt
    jmp .halt
.size _start, .-_start

.include "serial-i386.inc"

.section .bss.stack,"aw",@nobits
.balign 16
stack_bottom:
.skip 16384
stack_top:

.section .note.GNU-stack,"",@progbits
