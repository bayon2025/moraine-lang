.code32
.section .user.entry,"ax",@progbits
.global moraine_user_start
moraine_user_start:
    cld
    subl $12, %esp
    pushl %eax
    call moraine_user_program
    movl %eax, %ebx
    movl $3, %eax
    int $0x80
    ud2

.global user_call,user_supervisor_read,user_cli
user_call:
    pushl %ebx
    movl 8(%esp), %eax
    movl 12(%esp), %ebx
    int $0x80
    popl %ebx
    ret
user_supervisor_read:
    movl 0x00100000, %eax
    ret
user_cli:
    cli
    ret

.section .note.GNU-stack,"",@progbits
