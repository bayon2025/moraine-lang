/* Multiboot v1, 32-bit protected mode. Install our own GDT before IDT gates. */
.section .multiboot,"a",@progbits
.balign 4
.long 0x1badb002, 0, -(0x1badb002)

.section .text.boot,"ax",@progbits
.global _start
.type _start,@function
_start:
    cli
    cld
    cmpl $0x2badb002, %eax
    jne bad_loader
    lgdt gdt_pointer
    ljmp $0x08, $.segments
.segments:
    movw $0x10, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %fs
    movw %ax, %gs
    movw %ax, %ss
    movl $stack_top, %esp
    movl %ebx, boot_info
    movl $page_slots, %edi
    movl $(page_slots_end-page_slots)/4, %ecx
    xorl %eax, %eax
    rep stosl
    movl $scheduler_words, %edi
    movl $(scheduler_end-scheduler_words)/4, %ecx
    rep stosl
    movl $pf_expected_pc, %edi
    movl $(pf_end-pf_expected_pc)/4, %ecx
    rep stosl
    xorl %ebp, %ebp
    call serial_init
    movb $7, %al
    movw $0x3fa, %dx
    outb %al, %dx              /* enable and clear UART FIFOs */
    call setup_tss
    call setup_idt
    call setup_timer
    sti
    subl $12, %esp
    pushl $MORAINE_NEGATIVE
    call moraine_entry
    movl $0x13, %ebx          /* main is not expected to return */
    jmp signal_exit
bad_loader:
    movl $0x13, %eax
    movw $0xf4, %dx
    outl %eax, %dx
    jmp halt
.size _start, .-_start

/* Eight-byte present DPL0 interrupt gate, target %eax, slot %edi. */
set_gate:
    movw %ax, (%edi)
    movw $0x0008, 2(%edi)
    movw $0x8e00, 4(%edi)
    movl %eax, %edx
    shrl $16, %edx
    movw %dx, 6(%edi)
    ret
setup_idt:
    movl $256, %ecx
    movl $idt_table, %edi
    movl $unexpected_entry, %eax
.fill:
    call set_gate
    addl $8, %edi
    loop .fill
    movl $idt_table+3*8, %edi
    movl $breakpoint_entry, %eax
    call set_gate
    movl $idt_table+6*8, %edi
    movl $invalid_opcode_entry, %eax
    call set_gate
    movl $idt_table+13*8, %edi
    movl $general_protection_entry, %eax
    call set_gate
    movl $idt_table+14*8, %edi
    movl $page_fault_entry, %eax
    call set_gate
    movl $idt_table+32*8, %edi
    movl $timer_entry, %eax
    call set_gate
    movl $idt_table+48*8, %edi
    movl $schedule_yield_entry, %eax
    call set_gate
    movl $idt_table+128*8, %edi
    movl $user_syscall_entry, %eax
    call set_gate
    movb $0xee, 5(%edi)        /* present 32-bit interrupt gate, DPL3 */
    lidt idt_pointer
    ret

setup_timer:
    /* 8259 master/slave initialization; only master IRQ0 enabled. */
    movb $0x11, %al
    outb %al, $0x20
    outb %al, $0xa0
    movb $0x20, %al
    outb %al, $0x21
    movb $0x28, %al
    outb %al, $0xa1
    movb $0x04, %al
    outb %al, $0x21
    movb $0x02, %al
    outb %al, $0xa1
    movb $0x01, %al
    outb %al, $0x21
    outb %al, $0xa1
    movb $0xff, %al
    outb %al, $0xa1
    outb %al, $0x21

    /* PIT channel 0, rate generator (mode 2), low then high divisor byte. */
    movb $0x34, %al
    outb %al, $0x43
    movw $11932, %ax
    outb %al, $0x40
    movb %ah, %al
    outb %al, $0x40
    movb $0xfe, %al
    outb %al, $0x21
    ret

timer_entry:
    pushal
    incl tick_count
    movb $0x20, %al            /* non-specific EOI to master PIC */
    outb %al, $0x20
    testb $3, 36(%esp)
    jnz .timer_from_user
    cmpl $1, scheduler_words+4
    jne .context_return
    movl $1, %edx
    jmp .context_schedule

.timer_from_user:
    movl $3, user_words+32
    incl user_words+12
    cmpl $100, user_words+12
    jb .context_return
    call user_ksegments
    movl $4, user_words
    jmp user_finish

schedule_yield_entry:
    pushal
    cmpl $1, scheduler_words+4
    jne .context_return
    xorl %edx, %edx
.context_schedule:
    cld
    movl scheduler_words, %eax
    cmpl $2, %eax
    ja unexpected_entry
    movl %esp, context_frames(,%eax,4)
    andl $-16, %esp
    subl $8, %esp
    pushl %edx               /* irq0, not a voluntary software yield */
    pushl tick_count
    call moraine_schedule
    cmpl $2, %eax
    ja unexpected_entry
    movl %eax, scheduler_words
    movl context_frames(,%eax,4), %esp
.context_return:
    popal
    iret

.global platform_schedule_word,platform_schedule_set
.global platform_context_init,platform_context_valid
.global platform_irq_off,platform_irq_restore,platform_yield,platform_busy_probe
platform_schedule_word:
    movl 4(%esp), %ecx
    xorl %eax, %eax
    cmpl $32, %ecx
    jae .word_out
    movl scheduler_words(,%ecx,4), %eax
.word_out:
    ret
platform_schedule_set:
    movl 4(%esp), %ecx
    cmpl $32, %ecx
    jae .set_out
    movl 8(%esp), %eax
    movl %eax, scheduler_words(,%ecx,4)
.set_out:
    ret
platform_irq_off:
    pushfl
    cli
    popl %eax
    ret
platform_irq_restore:
    testl $0x200, 4(%esp)
    jz .irq_done
    sti
.irq_done:
    ret
platform_yield:
    int $0x30
    ret

/* Prepare a ring0 iret frame at a per-task 16-byte-aligned stack top. */
platform_context_init:
    movl 4(%esp), %ecx
    cmpl $1, %ecx
    jb .context_out
    cmpl $2, %ecx
    ja .context_out
    movl 8(%esp), %eax
    testl $15, %eax
    jnz .context_out
    subl $44, %eax
    movl %eax, context_frames(,%ecx,4)
    xorl %edx, %edx
    movl %edx, 0(%eax)
    movl %edx, 4(%eax)
    movl %edx, 8(%eax)
    movl %edx, 12(%eax)
    movl %edx, 16(%eax)
    movl %edx, 20(%eax)
    movl %edx, 24(%eax)
    movl %edx, 28(%eax)
    movl $task_entry, 32(%eax)
    movl $0x08, 36(%eax)
    movl $0x202, 40(%eax)
.context_out:
    ret
platform_context_valid:
    xorl %eax, %eax
    movl 4(%esp), %ecx
    cmpl $1, %ecx
    jb .frame_out
    cmpl $2, %ecx
    ja .frame_out
    movl 8(%esp), %ecx
    movl 4(%esp), %edx
    movl context_frames(,%edx,4), %edx
    subl %ecx, %edx
    cmpl $256, %edx
    jb .frame_out
    cmpl $4052, %edx
    ja .frame_out
    incl %eax
.frame_out:
    ret

task_entry:
    cld
    subl $12, %esp
    pushl scheduler_words
    call moraine_task
    ud2

/* Hold values in all live GPRs across genuine IRQ0 preemption, no calls/yields. */
platform_busy_probe:
    pushl %ebx
    pushl %esi
    pushl %edi
    pushl %ebp
    pushl tick_count
    movl 24(%esp), %eax      /* unique nonce */
    movl $0x11223344, %ebx
    movl $0x22334455, %ecx
    movl $0x33445566, %edx
    movl $0x44556677, %esi
    movl $0x55667788, %edi
    movl %esp, %ebp
.probe_loop:
    cmpl 24(%esp), %eax
    jne .probe_bad
    cmpl $0x11223344, %ebx
    jne .probe_bad
    cmpl $0x22334455, %ecx
    jne .probe_bad
    cmpl $0x33445566, %edx
    jne .probe_bad
    cmpl $0x44556677, %esi
    jne .probe_bad
    cmpl $0x55667788, %edi
    jne .probe_bad
    cmpl %esp, %ebp
    jne .probe_bad
    movl tick_count, %edi
    subl (%esp), %edi
    cmpl 28(%esp), %edi
    movl $0x55667788, %edi
    jb .probe_loop
    movl $1, %eax
    jmp .probe_done
.probe_bad:
    xorl %eax, %eax
.probe_done:
    addl $4, %esp
    popl %ebp
    popl %edi
    popl %esi
    popl %ebx
    ret

breakpoint_entry:
    pushal
    cld
    movl %esp, %ebp
    andl $-16, %esp
    subl $12, %esp
    pushl $3
    call moraine_trap
    movl %ebp, %esp
    popal
    iret

/* A same-CPL #PF pushes error, EIP, CS, EFLAGS (no SS/ESP). */
page_fault_entry:
    pushal
    testb $3, 40(%esp)
    jnz .user_page_fault
    cld
    movl %cr2, %eax
    movl 32(%esp), %edx
    movl pf_expected_pc, %ecx
    testl %ecx, %ecx
    jz .page_fatal
    cmpl %ecx, 36(%esp)
    jne .page_fatal
    cmpl pf_expected_addr, %eax
    jne .page_fatal
    cmpl pf_expected_error, %edx
    jne .page_fatal
    movl $0, pf_expected_pc
    movl %edx, pf_actual_error
    movl $.page_recover, 36(%esp)
    popal
    addl $4, %esp
    iret
.page_fatal:
    andl $-16, %esp
    subl $8, %esp
    pushl %edx
    pushl %eax
    call moraine_page_panic
    movl $0x12, %ebx
    jmp signal_exit

.global platform_cr0,platform_cr2,platform_cr3,platform_cr4,platform_pg_on,platform_pg_off
.global platform_pg_use,platform_pg_invalidate,platform_probe_ro,platform_probe_absent
platform_cr0:
    movl %cr0, %eax
    ret
platform_cr2:
    movl %cr2, %eax
    ret
platform_cr3:
    movl %cr3, %eax
    ret
platform_cr4:
    movl %cr4, %eax
    ret
platform_pg_on:
    pushfl
    cli
    movl %cr0, %eax
    movl 8(%esp), %edx
    movl %edx, %cr3
    movl %eax, %edx
    orl $0x80010000, %edx       /* PG and supervisor-mode write protection */
    movl %edx, %cr0
    popfl
    ret
platform_pg_off:
    pushfl
    cli
    movl 8(%esp), %eax
    movl %eax, %cr0
    movl 12(%esp), %eax
    movl %eax, %cr3
    popfl
    ret
platform_pg_use:
    movl 4(%esp), %eax
    movl %eax, %cr3
    ret
platform_pg_invalidate:
    movl 4(%esp), %eax
    invlpg (%eax)
    ret

/* Arm only one exact instruction/address/error; unrelated faults still panic. */
platform_probe_ro:
    pushfl
    cli
    movl 8(%esp), %edx
    movl 12(%esp), %ecx
    movl %edx, pf_expected_addr
    movl $3, pf_expected_error
    movl $.ro_instruction, pf_expected_pc
.ro_instruction:
    movl %ecx, (%edx)
    jmp .page_missed
platform_probe_absent:
    pushfl
    cli
    movl 8(%esp), %edx
    movl %edx, pf_expected_addr
    movl $0, pf_expected_error
    movl $.absent_instruction, pf_expected_pc
.absent_instruction:
    movl (%edx), %eax
.page_missed:
    movl $0, pf_expected_pc
    movl $-1, %eax
    popfl
    ret
.page_recover:
    movl pf_actual_error, %eax
    popfl
    ret

/* The TSS is used only for the per-CPL exception stack, not hardware task switches. */
setup_tss:
    movl $tss32, %eax
    movw $103, gdt_tss
    movw %ax, gdt_tss+2
    shrl $16, %eax
    movb %al, gdt_tss+4
    movb $0x89, gdt_tss+5
    movb $0, gdt_tss+6
    movb %ah, gdt_tss+7
    movl $user_trap_stack_top, tss32+4
    movw $0x10, tss32+8
    movw $104, tss32+102       /* no I/O permission bitmap: deny at CPL3 */
    movw $0x28, %ax
    ltr %ax
    ret

.global platform_user_copy,platform_user_enter,platform_user_word,platform_user_set
.global platform_archive_buf
platform_archive_buf:
    movl $archive_buffer, %eax
    ret
platform_user_copy:
    pushl %esi
    pushl %edi
    movl 12(%esp), %edi
    movl 16(%esp), %esi
    movl 20(%esp), %ecx
    cld
    rep movsb
    popl %edi
    popl %esi
    ret
platform_user_word:
    movl 4(%esp), %ecx
    xorl %eax, %eax
    cmpl $13, %ecx
    jae .user_read_out
    movl user_words(,%ecx,4), %eax
.user_read_out:
    ret
platform_user_set:
    movl 4(%esp), %ecx
    cmpl $13, %ecx
    jae .user_set_out
    movl 8(%esp), %eax
    movl %eax, user_words(,%ecx,4)
.user_set_out:
    ret

platform_user_enter:
    pushfl
    cli
    pushal
    movl %esp, user_kernel_esp
    movl $user_words, %edi
    movl $9, %ecx
    xorl %eax, %eax
    cld
    rep stosl
    movl $1, user_active
    movl 40(%esp), %ecx       /* first argument; passed to the user entry in EAX */
    movw $0x23, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %fs
    movw %ax, %gs
    pushl $0x23
    pushl $0x40003000
    pushl $0x202              /* IF=1, IOPL=0 */
    pushl $0x1b
    pushl $0x40000000         /* linker puts the copied entry at offset zero */
    movl %ecx, %eax
    xorl %ebx, %ebx
    xorl %ecx, %ecx
    xorl %edx, %edx
    xorl %esi, %esi
    xorl %edi, %edi
    xorl %ebp, %ebp
    iret

user_ksegments:
    movw $0x10, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %fs
    movw %ax, %gs
    cld
    ret

/* EDI points at the CPU frame beginning at EIP (not an untrusted pointer). */
user_validate:
    cmpl $1, user_active
    jne unexpected_entry
    cmpl $0x1b, 4(%edi)
    jne unexpected_entry
    cmpl $0x23, 16(%edi)
    jne unexpected_entry
    cmpl $0x40000000, 0(%edi)
    jb unexpected_entry
    cmpl $0x40001000, 0(%edi)
    jae unexpected_entry
    cmpl $0x40002000, 12(%edi)
    jb unexpected_entry
    cmpl $0x40003000, 12(%edi)
    ja unexpected_entry
    testl $0x3000, 8(%edi)     /* reject any unexpected IOPL */
    jnz unexpected_entry
    movl $3, user_words+32
    ret

user_syscall_entry:
    pushal
    call user_ksegments
    leal 32(%esp), %edi
    call user_validate
    movl %esp, %ebp
    andl $-16, %esp
    subl $4, %esp
    pushl 36(%ebp)            /* saved CS */
    pushl 16(%ebp)            /* EBX scalar argument */
    pushl 28(%ebp)            /* EAX syscall number */
    call moraine_syscall
    movl %ebp, %esp
    cmpl $0, user_words
    jne user_finish
    movl %eax, 28(%esp)
    movw $0x23, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %fs
    movw %ax, %gs
    popal
    iret

.user_page_fault:
    call user_ksegments
    leal 36(%esp), %edi
    call user_validate
    movl $2, user_words
    movl %cr2, %eax
    movl %eax, user_words+4
    movl 32(%esp), %eax
    movl %eax, user_words+8
    jmp user_finish

general_protection_entry:
    pushal
    testb $3, 40(%esp)
    jz unexpected_entry
    call user_ksegments
    leal 36(%esp), %edi
    call user_validate
    movl $3, user_words
    movl 36(%esp), %eax       /* offending user EIP */
    movl %eax, user_words+4
    movl 32(%esp), %eax
    movl %eax, user_words+8

user_finish:
    movl $0, user_active
    movl user_kernel_esp, %esp
    movl $0, user_kernel_esp
    popal
    popfl
    ret

invalid_opcode_entry:
    testb $3, 4(%esp)
    jz .kernel_invalid_opcode
    pushal
    call user_ksegments
    leal 32(%esp), %edi
    call user_validate
    movl $5, user_words
    jmp user_finish
.kernel_invalid_opcode:
    movl $6, %eax
    jmp panic_entry
unexpected_entry:
    movl $255, %eax            /* unknown vector, not recoverable here */
panic_entry:
    cli
    cld
    andl $-16, %esp
    subl $12, %esp
    pushl %eax
    call moraine_panic
    movl $0x12, %ebx
    jmp signal_exit

.global platform_read,platform_idle,platform_ticks,platform_layout
.global platform_breakpoint,platform_fault,platform_finish
platform_read:
    movw $0x3fd, %dx
    inb %dx, %al
    testb $1, %al
    jz .no_input
    movw $0x3f8, %dx
    inb %dx, %al
    movzbl %al, %eax
    ret
.no_input:
    movl $256, %eax
    ret
platform_idle:
    hlt                       /* wakes on an IRQ; caller enables IF */
    ret
platform_ticks:
    movl tick_count, %eax
    ret
platform_layout:
    movl 4(%esp), %eax
    cmpl $8, %eax
    jae .no_layout
    movl layout_words(,%eax,4), %eax
    ret
.no_layout:
    xorl %eax, %eax
    ret
/* All physical dereferences are confined to this boot/allocator ABI. */
.global platform_boot_info,platform_boot_u32,platform_boot_u8
.global platform_page_slots,platform_physical_load,platform_physical_store,platform_physical_zero
platform_boot_info:
    movl boot_info, %eax
    ret
platform_page_slots:
    movl $page_slots, %eax
    ret
platform_boot_u32:
platform_physical_load:
    movl 4(%esp), %eax
    movl (%eax), %eax
    ret
platform_boot_u8:
    movl 4(%esp), %eax
    movzbl (%eax), %eax
    ret
platform_physical_store:
    movl 4(%esp), %eax
    movl 8(%esp), %edx
    movl %edx, (%eax)
    ret
platform_physical_zero:
    pushl %edi
    movl 8(%esp), %edi
    movl $1024, %ecx
    xorl %eax, %eax
    cld
    rep stosl
    popl %edi
    ret
platform_breakpoint:
    int3
    ret
platform_fault:
    ud2
platform_finish:
    movl 4(%esp), %ebx
    addl $0x10, %ebx
signal_exit:
    cli
    call serial_flush
    movl %ebx, %eax
    movw $0xf4, %dx
    outl %eax, %dx
halt:
    hlt
    jmp halt

.include "serial-i386.inc"

.section .rodata
.balign 8
gdt_table:
.quad 0
.quad 0x00cf9b000000ffff
.quad 0x00cf93000000ffff
.quad 0x00cffb000000ffff
.quad 0x00cff3000000ffff
gdt_tss:
.quad 0
gdt_end:
gdt_pointer:
.word gdt_end-gdt_table-1
.long gdt_table
idt_pointer:
.word idt_end-idt_table-1
.long idt_table
.balign 4
layout_words:
.long kernel_rx_start,kernel_rx_end,kernel_rw_start,kernel_rw_end
.long stack_bottom,stack_top,idt_table,idt_end

.section .bss.idt,"aw",@nobits
.balign 16
idt_table:
.skip 2048
idt_end:

.section .bss.timer,"aw",@nobits
.balign 4
tick_count:
.skip 4

.section .bss.pages,"aw",@nobits
.balign 16
boot_info:
.skip 4
.balign 16
page_slots:
.skip 16384
page_slots_end:

.section .bss.scheduler,"aw",@nobits
.balign 16
scheduler_words:
.skip 128
context_frames:
.skip 12
scheduler_end:

.section .bss.paging,"aw",@nobits
.balign 16
pf_expected_pc:
.skip 4
pf_expected_addr:
.skip 4
pf_expected_error:
.skip 4
pf_actual_error:
.skip 4
pf_end:

.section .bss.user,"aw",@nobits
.balign 16
tss32:
.skip 104
tss32_end:
.balign 16
user_active:
.skip 4
user_kernel_esp:
.skip 4
user_words:
.skip 52
.balign 16
archive_buffer:
.skip 4224
.balign 16
user_trap_stack:
.skip 16384
user_trap_stack_top:

.section .bss.stack,"aw",@nobits
.balign 16
stack_bottom:
.skip 16384
stack_top:

.section .note.GNU-stack,"",@progbits
