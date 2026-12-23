/* Linux x86_64 userspace ABI, not a bootloader. No crt or libc. */
.section .text
.global _start
.type _start,@function
_start:
    xorl %ebp, %ebp
    andq $-16, %rsp
    movl $MORAINE_NEGATIVE, %edi
    call moraine_entry
    movl %eax, %edi
    jmp exit_process
.size _start, .-_start

.type exit_process,@function
exit_process:
    movl $60, %eax              /* Linux x86_64 exit */
    syscall
    ud2
.size exit_process, .-exit_process

.global platform_write
.type platform_write,@function
platform_write:
    movq %rdi, %rsi
    xorl %edx, %edx
.length:
    cmpb $0, (%rsi,%rdx)
    je write_all
    incq %rdx
    jmp .length
.size platform_write, .-platform_write

.global platform_char
.type platform_char,@function
platform_char:
    subq $8, %rsp
    movb %dil, (%rsp)
    movq %rsp, %rsi
    movl $1, %edx
    call write_all
    addq $8, %rsp
    ret
.size platform_char, .-platform_char

.type write_all,@function
write_all:
    testq %rdx, %rdx
    jz .complete
    movl $1, %eax               /* Linux x86_64 write */
    movl $1, %edi               /* stdout */
    syscall
    cmpq $-4, %rax              /* repeat an interrupted write */
    je write_all
    testq %rax, %rax
    jle .failed
    addq %rax, %rsi
    subq %rax, %rdx
    jmp write_all
.complete:
    ret
.failed:
    movl $2, %edi
    jmp exit_process
.size write_all, .-write_all

.section .note.GNU-stack,"",@progbits
