#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif
#include <arpa/inet.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <netinet/in.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <time.h>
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
int32_t moraine_os_write_i32(int32_t stream, int32_t value) {
    FILE *sink = stream_for(stream);
    return sink && fprintf(sink, "%" PRId32, value) >= 0 ? 0 : -1;
}
int32_t moraine_os_flush(int32_t stream) {
    FILE *sink = stream_for(stream);
    return sink && fflush(sink) == 0 ? 0 : -1;
}
/* Handles address table slots, never pointers. The last entry belongs to its open directory. */
enum {
    DIR_SLOTS = 24, FS_COMPONENT = 1024, FS_PATH = 4096,
    FS_IO = -1, FS_INVALID = -2, FS_LIMIT = -3, FS_CHANGED = -4,
    FS_PERM = -5, FS_MISSING = -6,
    FS_FILE = 1, FS_DIRECTORY = 2, FS_SYMLINK = 3, FS_OTHER = 4
};
struct directory_slot {
    DIR *dir;
    int32_t generation;
    struct stat entry;
    size_t length;
    char name[FS_COMPONENT + 1];
};
static struct directory_slot dirs[DIR_SLOTS];

static int32_t fs_error(int err) {
    if (err == EACCES || err == EPERM) return FS_PERM;
    if (err == ENOENT || err == ENOTDIR || err == ELOOP) return FS_MISSING;
    if (err == ENAMETOOLONG || err == EMFILE || err == ENFILE) return FS_LIMIT;
    return FS_IO;
}

static struct directory_slot *directory(int32_t token) {
    if (token < DIR_SLOTS) return NULL;
    struct directory_slot *d = &dirs[token % DIR_SLOTS];
    return d->dir && d->generation == token / DIR_SLOTS ? d : NULL;
}

static int32_t directory_adopt(int fd) {
    for (int k = 0; k < DIR_SLOTS; ++k) {
        struct directory_slot *d = &dirs[k];
        if (d->dir || d->generation >= (INT32_MAX - DIR_SLOTS)/DIR_SLOTS) continue;
        DIR *dir = fdopendir(fd);
        if (!dir) { int e = errno; close(fd); return fs_error(e); }
        d->dir = dir;
        d->length = 0;
        ++d->generation;
        return d->generation * DIR_SLOTS + k;
    }
    close(fd);
    return FS_LIMIT;
}

static const int directory_flags = O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK;

int32_t moraine_fs_root_arg(int32_t index) {
    const char *path = argument(index);
    if (!path || !*path) return FS_INVALID;
    if (strnlen(path, FS_PATH + 1) > FS_PATH) return FS_LIMIT;
    int fd = open(path[0] == '/' ? "/" : ".", directory_flags);
    if (fd < 0) return fs_error(errno);
    /* Walk each component with nofollow; a single open(path) would follow intermediate links. */
    while (*path) {
        const size_t length = strcspn(path, "/");
        if ((length == 2 && path[0] == '.' && path[1] == '.') || length > FS_COMPONENT) {
            close(fd);
            return length > FS_COMPONENT ? FS_LIMIT : FS_INVALID;
        }
        if (length && !(length == 1 && path[0] == '.')) {
            char name[FS_COMPONENT + 1];
            memcpy(name, path, length);
            name[length] = 0;
            int next = openat(fd, name, directory_flags);
            if (next < 0) { int e = errno; close(fd); return fs_error(e); }
            close(fd);
            fd = next;
        }
        path += length;
        if (*path == '/') ++path;
    }
    return directory_adopt(fd);
}

int32_t moraine_fs_next(int32_t token) {
    struct directory_slot *d = directory(token);
    if (!d) return FS_INVALID;
    d->length = 0;
    for (;;) {
        errno = 0;
        struct dirent *entry = readdir(d->dir);
        if (!entry) return errno ? fs_error(errno) : 0;
        const char *name = entry->d_name;
        if (!strcmp(name, ".") || !strcmp(name, "..")) continue;
        const size_t length = strlen(name);
        if (!length || length > FS_COMPONENT) return FS_LIMIT;
        if (fstatat(dirfd(d->dir), name, &d->entry, AT_SYMLINK_NOFOLLOW))
            return errno == ENOENT || errno == ENOTDIR ? FS_CHANGED : fs_error(errno);
        memcpy(d->name, name, length + 1);
        d->length = length;
        return 1;
    }
}

int32_t moraine_fs_kind(int32_t token) {
    struct directory_slot *d = directory(token);
    if (!d || !d->length) return FS_INVALID;
    mode_t mode = d->entry.st_mode;
    if (S_ISREG(mode)) return FS_FILE;
    if (S_ISDIR(mode)) return FS_DIRECTORY;
    if (S_ISLNK(mode)) return FS_SYMLINK;
    return FS_OTHER;
}

uint64_t moraine_fs_size(int32_t token) {
    struct directory_slot *d = directory(token);
    if (!d || !d->length || !S_ISREG(d->entry.st_mode) || d->entry.st_size < 0)
        return UINT64_MAX;
    return (uint64_t)d->entry.st_size;
}

uint64_t moraine_fs_name_length(int32_t token) {
    struct directory_slot *d = directory(token);
    return d && d->length ? (uint64_t)d->length : UINT64_MAX;
}

uint64_t moraine_fs_name_byte(int32_t token, uint64_t index) {
    struct directory_slot *d = directory(token);
    return d && index < d->length ? (unsigned char)d->name[index] : IO_ERROR;
}

int32_t moraine_fs_open_child(int32_t token) {
    struct directory_slot *parent = directory(token);
    if (!parent || !parent->length || !S_ISDIR(parent->entry.st_mode)) return FS_INVALID;
    int fd = openat(dirfd(parent->dir), parent->name, directory_flags);
    if (fd < 0) {
        int e = errno;
        return e == ENOENT || e == ENOTDIR || e == ELOOP ? FS_CHANGED : fs_error(e);
    }
    struct stat current;
    if (fstat(fd, &current)) { int e = errno; close(fd); return fs_error(e); }
    if (!S_ISDIR(current.st_mode) || current.st_dev != parent->entry.st_dev ||
        current.st_ino != parent->entry.st_ino) { close(fd); return FS_CHANGED; }
    return directory_adopt(fd);
}

int32_t moraine_fs_close(int32_t token) {
    struct directory_slot *d = directory(token);
    if (!d) return FS_INVALID;
    DIR *dir = d->dir;
    d->dir = NULL;
    d->length = 0;
    return closedir(dir) ? fs_error(errno) : 0;
}

/* Hosted TCP is intentionally limited to IPv4 loopback, including client peers. */
enum {
    NET_SLOTS = 8, NET_LISTENER = 1, NET_STREAM = 2, NET_MAX_MS = 30000,
    NET_IO = -1, NET_INVALID = -2, NET_LIMIT = -3, NET_TIMEOUT = -4
};
static struct net_slot {
    int fd, kind;
    int32_t generation;
    size_t position, length;
    unsigned char input[1024];
} nets[NET_SLOTS];

static uint64_t monotonic_ms(void) {
    struct timespec time;
    if (clock_gettime(CLOCK_MONOTONIC, &time)) return 0;
    return (uint64_t)time.tv_sec * 1000 + (uint64_t)time.tv_nsec / 1000000;
}

uint64_t moraine_net_deadline(int32_t milliseconds) {
    if (milliseconds < 1 || milliseconds > NET_MAX_MS) return 0;
    uint64_t now = monotonic_ms();
    return now ? now + (uint64_t)milliseconds : 0;
}

static int remaining_ms(uint64_t deadline) {
    uint64_t now = monotonic_ms();
    if (!deadline) return NET_INVALID;
    if (!now) return NET_IO;
    if (deadline <= now) return NET_TIMEOUT;
    uint64_t left = deadline - now;
    return left <= NET_MAX_MS ? (int)left : NET_INVALID;
}

static int wait_socket(int fd, short events, uint64_t deadline) {
    struct pollfd selected = {fd, events, 0};
    for (;;) {
        int time = remaining_ms(deadline);
        if (time < 0) return time;
        int ready = poll(&selected, 1, time);
        if (ready > 0) return selected.revents & POLLNVAL ? NET_IO : 0;
        if (!ready) return NET_TIMEOUT;
        if (errno != EINTR) return NET_IO;
    }
}

static int socket_flags(int fd) {
    return fcntl(fd, F_SETFD, FD_CLOEXEC) < 0 ||
           fcntl(fd, F_SETFL, O_NONBLOCK) < 0 ? NET_IO : 0;
}

static struct sockaddr_in loopback(int32_t port) {
    struct sockaddr_in addr = {0};
#ifdef __APPLE__
    addr.sin_len = sizeof(addr);
#endif
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = htons((uint16_t)port);
    return addr;
}

static struct net_slot *net_lookup(int32_t token, int kind) {
    if (token < NET_SLOTS) return NULL;
    struct net_slot *s = &nets[token % NET_SLOTS];
    return s->kind && (!kind || s->kind == kind) && s->generation == token/NET_SLOTS ? s : NULL;
}

static int32_t net_adopt(int fd, int kind) {
    for (int k = 0; k < NET_SLOTS; ++k) {
        struct net_slot *s = &nets[k];
        if (s->kind || s->generation >= (INT32_MAX - NET_SLOTS)/NET_SLOTS) continue;
        s->fd = fd;
        s->kind = kind;
        s->position = s->length = 0;
        ++s->generation;
        return s->generation * NET_SLOTS + k;
    }
    close(fd);
    return NET_LIMIT;
}

int32_t moraine_net_listen(int32_t port) {
    if (port < 0 || port > 65535) return NET_INVALID;
    int fd = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (fd < 0) return NET_IO;
    struct sockaddr_in addr = loopback(port);
    if (socket_flags(fd) || bind(fd, (struct sockaddr *)&addr, sizeof(addr)) || listen(fd, 8)) {
        close(fd);
        return NET_IO;
    }
    return net_adopt(fd, NET_LISTENER);
}

int32_t moraine_net_port(int32_t token) {
    struct net_slot *s = net_lookup(token, NET_LISTENER);
    if (!s) return NET_INVALID;
    struct sockaddr_in addr;
    socklen_t size = sizeof(addr);
    if (getsockname(s->fd, (struct sockaddr *)&addr, &size) ||
        size != sizeof(addr) || addr.sin_family != AF_INET ||
        addr.sin_addr.s_addr != htonl(INADDR_LOOPBACK)) return NET_IO;
    return ntohs(addr.sin_port);
}

int32_t moraine_net_accept(int32_t token, uint64_t deadline) {
    struct net_slot *s = net_lookup(token, NET_LISTENER);
    if (!s) return NET_INVALID;
    for (;;) {
        int ready = wait_socket(s->fd, POLLIN, deadline);
        if (ready < 0) return ready;
        struct sockaddr_in peer;
        socklen_t length = sizeof(peer);
        int fd = accept(s->fd, (struct sockaddr *)&peer, &length);
        if (fd >= 0) {
            if (length != sizeof(peer) || peer.sin_family != AF_INET ||
                peer.sin_addr.s_addr != htonl(INADDR_LOOPBACK) || socket_flags(fd)) {
                close(fd);
                return NET_IO;
            }
            return net_adopt(fd, NET_STREAM);
        }
        if (errno != EINTR && errno != EAGAIN && errno != EWOULDBLOCK) return NET_IO;
    }
}

int32_t moraine_net_connect(int32_t port, uint64_t deadline) {
    if (port < 1 || port > 65535) return NET_INVALID;
    int available = remaining_ms(deadline);
    if (available < 0) return available;
    int fd = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (fd < 0) return NET_IO;
    if (socket_flags(fd)) { close(fd); return NET_IO; }
    struct sockaddr_in addr = loopback(port);
    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr))) {
        if (errno != EINPROGRESS && errno != EINTR) { close(fd); return NET_IO; }
        int ready = wait_socket(fd, POLLOUT, deadline);
        if (ready < 0) { close(fd); return ready; }
        int error = 0;
        socklen_t size = sizeof(error);
        if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &size) || error) {
            close(fd);
            return NET_IO;
        }
    }
    return net_adopt(fd, NET_STREAM);
}

static uint64_t read_status(int status) {
    return status == NET_TIMEOUT ? 258u : status == NET_INVALID ? 259u : IO_ERROR;
}

uint64_t moraine_net_read_byte(int32_t token, uint64_t deadline) {
    struct net_slot *s = net_lookup(token, NET_STREAM);
    if (!s) return 259u;
    int time = remaining_ms(deadline);
    if (time < 0) return read_status(time);
    if (s->position < s->length) return s->input[s->position++];
    for (;;) {
        int ready = wait_socket(s->fd, POLLIN, deadline);
        if (ready < 0) return read_status(ready);
        ssize_t received = recv(s->fd, s->input, sizeof(s->input), 0);
        if (received > 0) {
            s->length = (size_t)received;
            s->position = 1;
            return s->input[0];
        }
        if (!received) return EOF_BYTE;
        if (errno != EINTR && errno != EAGAIN && errno != EWOULDBLOCK) return IO_ERROR;
    }
}

static int32_t net_write(int32_t token, const void *bytes, size_t size, uint64_t deadline) {
    struct net_slot *s = net_lookup(token, NET_STREAM);
    if (!s) return NET_INVALID;
    int time = remaining_ms(deadline);
    if (time < 0) return time;
    const unsigned char *data = bytes;
    size_t offset = 0;
    while (offset < size) {
        int ready = wait_socket(s->fd, POLLOUT, deadline);
        if (ready < 0) return ready;
        ssize_t sent = send(s->fd, data + offset, size - offset, 0);
        if (sent > 0) offset += (size_t)sent;
        else if (!sent || (errno != EINTR && errno != EAGAIN && errno != EWOULDBLOCK)) return NET_IO;
    }
    return 0;
}

int32_t moraine_net_write_byte(int32_t token, uint64_t byte, uint64_t deadline) {
    if (byte > 255) return NET_INVALID;
    unsigned char value = (unsigned char)byte;
    return net_write(token, &value, 1, deadline);
}

int32_t moraine_net_write_text(int32_t token, const char *text, uint64_t deadline) {
    if (!text) return NET_INVALID;
    size_t size = strnlen(text, 4097);
    if (size > 4096) return NET_LIMIT;
    return net_write(token, text, size, deadline);
}

int32_t moraine_net_close(int32_t token) {
    struct net_slot *s = net_lookup(token, 0);
    if (!s) return NET_INVALID;
    int fd = s->fd;
    s->kind = 0;
    return close(fd) ? NET_IO : 0;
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
    for (int k = 0; k < DIR_SLOTS; ++k) {
        if (dirs[k].dir && closedir(dirs[k].dir) && !result) result = 4;
    }
    for (int k = 0; k < NET_SLOTS; ++k) {
        if (nets[k].kind && close(nets[k].fd) && !result) result = 4;
    }
    if (fflush(stdout) && !result) return 5;
    return result;
}
