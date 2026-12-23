#define _POSIX_C_SOURCE 200809L
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum { SLOTS = 4, EOF_BYTE = 256, IO_ERROR = 257 };
static struct { FILE *file; int32_t generation; int writing; } slots[SLOTS];
static int arg_count;
static char **args;
extern int32_t moraine_main(int32_t argc);

static const char *argument(int32_t i) {
    return i > 0 && i < arg_count ? args[i] : NULL;
}
uint64_t moraine_os_arg_byte(int32_t i, uint64_t offset) {
    const char *a = argument(i);
    return a && offset < strlen(a) ? (unsigned char)a[offset] : EOF_BYTE;
}
int32_t moraine_os_arg_equal(int32_t i, const char *value) {
    const char *a = argument(i);
    return a && value && strcmp(a, value) == 0;
}
static int32_t open_arg(int32_t i, int writing) {
    const char *a = argument(i);
    if (!a) return -1;
    for (int k = 0; k < SLOTS; ++k) {
        if (slots[k].file || slots[k].generation >= (INT32_MAX - SLOTS)/SLOTS) continue;
        int flags = writing ? O_WRONLY | O_CREAT | O_EXCL : O_RDONLY;
        int fd = open(a, flags | O_NONBLOCK | O_CLOEXEC, 0600);
        if (fd < 0) return -1;
        struct stat st;
        if (fstat(fd, &st) || !S_ISREG(st.st_mode)) { close(fd); return -1; }
        FILE *file = fdopen(fd, writing ? "wb" : "rb");
        if (!file) { close(fd); return -1; }
        slots[k].file = file;
        slots[k].writing = writing;
        ++slots[k].generation;
        return slots[k].generation * SLOTS + k;
    }
    return -1;
}
int32_t moraine_os_open_arg(int32_t i) { return open_arg(i, 0); }
int32_t moraine_os_create_arg(int32_t i) { return open_arg(i, 1); }
static FILE *lookup(int32_t token) {
    if (token < SLOTS) return NULL;
    int slot = token % SLOTS;
    return slots[slot].generation == token / SLOTS ? slots[slot].file : NULL;
}
uint64_t moraine_os_read(int32_t token) {
    FILE *file = lookup(token);
    if (!file || slots[token % SLOTS].writing) return IO_ERROR;
    int byte = fgetc(file);
    if (byte != EOF) return (unsigned char)byte;
    return ferror(file) ? IO_ERROR : EOF_BYTE;
}
int32_t moraine_os_write_file(int32_t token, uint64_t byte) {
    FILE *file = lookup(token);
    return file && slots[token % SLOTS].writing && byte <= 255 && fputc((int)byte, file) != EOF ? 0 : -1;
}
int32_t moraine_os_close(int32_t token) {
    FILE *file = lookup(token);
    if (!file) return -1;
    slots[token % SLOTS].file = NULL;
    return fclose(file) == 0 ? 0 : -1;
}
static FILE *stream_for(int32_t stream) {
    return stream == 1 ? stdout : stream == 2 ? stderr : NULL;
}
int32_t moraine_os_write(int32_t stream, uint64_t byte) {
    FILE *sink = stream_for(stream);
    return sink && byte <= 255 && fputc((int)byte, sink) != EOF ? 0 : -1;
}
int32_t moraine_os_text(int32_t stream, const char *text) {
    FILE *sink = stream_for(stream);
    return sink && text && fputs(text, sink) != EOF ? 0 : -1;
}
int32_t moraine_os_flush(int32_t stream) {
    FILE *sink = stream_for(stream);
    return sink && fflush(sink) == 0 ? 0 : -1;
}
int main(int argc, char **argv) {
    arg_count = argc;
    args = argv;
    signal(SIGPIPE, SIG_IGN);
    int result = moraine_main(argc);
    for (int k = 0; k < SLOTS; ++k) {
        if (slots[k].file) {
            if (fclose(slots[k].file) && !result) result = 4;
            slots[k].file = NULL;
        }
    }
    if (fflush(stdout) && !result) return 5;
    return result;
}
