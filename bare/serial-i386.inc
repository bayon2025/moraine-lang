.type serial_init,@function
serial_init:
    /* First ISA UART: disable interrupts, divisor 1, 8N1, polling. */
    movw $0x3f9, %dx
    xorb %al, %al
    outb %al, %dx
    movw $0x3fb, %dx
    movb $0x80, %al
    outb %al, %dx
    movw $0x3f8, %dx
    movb $1, %al
    outb %al, %dx
    movw $0x3f9, %dx
    xorb %al, %al
    outb %al, %dx
    movw $0x3fb, %dx
    movb $3, %al
    outb %al, %dx
    movw $0x3fa, %dx
    xorb %al, %al
    outb %al, %dx
    movw $0x3fc, %dx
    movb $3, %al
    outb %al, %dx
    ret
.size serial_init, .-serial_init

.type serial_send,@function
serial_send:
    movb %al, %ah
    movw $0x3fd, %dx
    movl $1000000, %ecx
.wait_tx:
    inb %dx, %al
    testb $0x20, %al
    jnz .send
    loop .wait_tx
    ret
.send:
    movw $0x3f8, %dx
    movb %ah, %al
    outb %al, %dx
    ret
.size serial_send, .-serial_send

.type serial_flush,@function
serial_flush:
    movw $0x3fd, %dx
    movl $1000000, %ecx
.wait_idle:
    inb %dx, %al
    testb $0x40, %al
    jnz .idle
    loop .wait_idle
.idle:
    ret
.size serial_flush, .-serial_flush

.global platform_char
.type platform_char,@function
platform_char:
    movb 4(%esp), %al
    jmp serial_send
.size platform_char, .-platform_char

.global platform_write
.type platform_write,@function
platform_write:
    pushl %esi
    movl 8(%esp), %esi
.next:
    lodsb
    testb %al, %al
    jz .done
    call serial_send
    jmp .next
.done:
    popl %esi
    ret
.size platform_write, .-platform_write

