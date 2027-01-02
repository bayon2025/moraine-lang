#if defined(__linux__) && !defined(_GNU_SOURCE)
#define _GNU_SOURCE
#endif
#define _POSIX_C_SOURCE 200809L
#define _XOPEN_SOURCE 700
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif
#ifdef __linux__
#include <sys/random.h>
#endif
#include <arpa/inet.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdlib.h>
#include <netinet/in.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/file.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

enum { SLOTS = 4, EOF_BYTE = 256, IO_ERROR = 257 };
static struct { FILE *file; int32_t generation; int writing; } slots[SLOTS];
static int arg_count;
static char **args;
extern int32_t moraine_main(int32_t argc);

uint64_t moraine_clock_read(int32_t kind) {
    struct timespec ts;
    if (kind != 0 && kind != 1) return UINT64_MAX;
    if (clock_gettime(kind == 0 ? CLOCK_REALTIME : CLOCK_MONOTONIC, &ts) ||
        ts.tv_sec < 0 || ts.tv_nsec < 0 || ts.tv_nsec >= 1000000000L) return UINT64_MAX;
    uint64_t seconds = (uint64_t)ts.tv_sec, fraction = (uint64_t)ts.tv_nsec / 1000000;
    if (seconds > (UINT64_MAX - 1 - fraction) / 1000) return UINT64_MAX;
    return seconds * 1000 + fraction;
}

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
/* Explicit opt-in private regular file. Never search credentials/configuration.
 * Canonical absolute parent, current uid, no group/other access, no symlink or
 * extra hard link. Caller still bounds actual reads and closes. This is not
 * protection from hostile same-uid concurrent writers or privileged OS access. */
int32_t moraine_os_open_private_arg(int32_t index, uint32_t max_bytes) {
    const char *path=argument(index);
    if (!path || path[0]!='/' || !max_bytes || max_bytes>1048576u) return -1;
    size_t n=strnlen(path,4097);
    if (n<3 || n>4096 || path[n-1]=='/') return -1;
    const char *leaf=strrchr(path,'/')+1;
    if (!strcmp(leaf,".") || !strcmp(leaf,"..") || strlen(leaf)>255) return -1;
    size_t parent_len=(size_t)(leaf-path-1);
    if (!parent_len) return -1;
    char parent[4097],resolved[4097];
    memcpy(parent,path,parent_len);parent[parent_len]=0;
    if (!realpath(parent,resolved) || strcmp(parent,resolved)) return -1;
    int dir=open(parent,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    if (dir<0) return -1;
    struct stat ds;
    if (fstat(dir,&ds)||!S_ISDIR(ds.st_mode)||ds.st_uid!=geteuid()||(ds.st_mode&0077)) {close(dir);return -1;}
    int fd=openat(dir,leaf,O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    close(dir);
    if (fd<0) return -1;
    struct stat st;
    if (fstat(fd,&st)||!S_ISREG(st.st_mode)||st.st_uid!=geteuid()||st.st_nlink!=1||(st.st_mode&0077)||st.st_size<0||(uint64_t)st.st_size>max_bytes) {close(fd);return -1;}
    for (int k=0;k<SLOTS;++k) {
        if (slots[k].file||slots[k].generation>=(INT32_MAX-SLOTS)/SLOTS) continue;
        FILE *file=fdopen(fd,"rb");if(!file){close(fd);return -1;}
        slots[k].file=file;slots[k].writing=0;++slots[k].generation;
        return slots[k].generation*SLOTS+k;
    }
    close(fd);return -1;
}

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

/* Open only the observed regular entry, rechecking identity after openat.
 * No path reassembly; the returned handle belongs to the existing read-only IO table. */
int32_t moraine_fs_open_file(int32_t token) {
    struct directory_slot *d = directory(token);
    if (!d || !d->length || !S_ISREG(d->entry.st_mode)) return FS_INVALID;
    int k;
    for (k = 0; k < SLOTS; ++k) {
        if (!slots[k].file && slots[k].generation < (INT32_MAX-SLOTS)/SLOTS) break;
    }
    if (k == SLOTS) return FS_LIMIT;
    struct stat current;
    if (fstatat(dirfd(d->dir), d->name, &current, AT_SYMLINK_NOFOLLOW))
        return errno == ENOENT || errno == ENOTDIR ? FS_CHANGED : fs_error(errno);
    if (!S_ISREG(current.st_mode) || current.st_dev != d->entry.st_dev ||
        current.st_ino != d->entry.st_ino) return FS_CHANGED;
    int fd = openat(dirfd(d->dir), d->name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) {
        int e = errno;
        return e == ENOENT || e == ENOTDIR || e == ELOOP ? FS_CHANGED : fs_error(e);
    }
    if (fstat(fd, &current)) { int e = errno; close(fd); return fs_error(e); }
    if (!S_ISREG(current.st_mode) || current.st_dev != d->entry.st_dev ||
        current.st_ino != d->entry.st_ino) { close(fd); return FS_CHANGED; }
    FILE *file = fdopen(fd, "rb");
    if (!file) { int e = errno; close(fd); return fs_error(e); }
    slots[k].file = file; slots[k].writing = 0; ++slots[k].generation;
    return slots[k].generation * SLOTS + k;
}

uint64_t moraine_fs_modified_seconds(int32_t token) {
    struct directory_slot *d = directory(token);
    if (!d || !d->length || d->entry.st_mtime < 0) return UINT64_MAX;
    return (uint64_t)d->entry.st_mtime;
}

int32_t moraine_fs_close(int32_t token) {
    struct directory_slot *d = directory(token);
    if (!d) return FS_INVALID;
    DIR *dir = d->dir;
    d->dir = NULL;
    d->length = 0;
    return closedir(dir) ? fs_error(errno) : 0;
}

/* Atomic exclusive new file; private same-directory staging. */
enum { ATOMIC_SLOTS=4, ATOMIC_MAX=1048576 };
static struct atomic_slot {
    int active,parent,stage,fd,failed,updating;
    const char *expected;
    struct stat old;
    int32_t generation;
    size_t count;
    struct stat identity;
    char temporary[80],target[FS_COMPONENT+1];
} atomics[ATOMIC_SLOTS];
static uint64_t atomic_nonce;
static struct atomic_slot *atomic_lookup(int32_t token) {
    if(token<ATOMIC_SLOTS) return NULL;
    struct atomic_slot *a=&atomics[token%ATOMIC_SLOTS];
    return a->active && a->generation==token/ATOMIC_SLOTS ? a : NULL;
}
static int atomic_cleanup(struct atomic_slot *a) {
    int bad=0;
    if(a->fd>=0 && close(a->fd)) bad=1;
    if(a->stage>=0) {
        if(unlinkat(a->stage,"data",0) && errno!=ENOENT) bad=1;
        if(close(a->stage)) bad=1;
        struct stat n;
        if(fstatat(a->parent,a->temporary,&n,AT_SYMLINK_NOFOLLOW) ||
            n.st_dev!=a->identity.st_dev || n.st_ino!=a->identity.st_ino ||
            unlinkat(a->parent,a->temporary,AT_REMOVEDIR)) bad=1;
    }
    if(a->parent>=0 && close(a->parent)) bad=1;
    a->active=0;a->parent=a->stage=a->fd=-1;
    return bad ? FS_IO : 0;
}
static int same_version(const struct stat *a,const struct stat *b) {
#ifdef __APPLE__
    return a->st_dev==b->st_dev && a->st_ino==b->st_ino &&
        a->st_size==b->st_size && a->st_mode==b->st_mode &&
        a->st_uid==b->st_uid && a->st_gid==b->st_gid && a->st_nlink==b->st_nlink &&
        a->st_mtimespec.tv_sec==b->st_mtimespec.tv_sec && a->st_mtimespec.tv_nsec==b->st_mtimespec.tv_nsec &&
        a->st_ctimespec.tv_sec==b->st_ctimespec.tv_sec && a->st_ctimespec.tv_nsec==b->st_ctimespec.tv_nsec;
#else
    return a->st_dev==b->st_dev && a->st_ino==b->st_ino &&
        a->st_size==b->st_size && a->st_mode==b->st_mode &&
        a->st_uid==b->st_uid && a->st_gid==b->st_gid && a->st_nlink==b->st_nlink &&
        a->st_mtim.tv_sec==b->st_mtim.tv_sec && a->st_mtim.tv_nsec==b->st_mtim.tv_nsec &&
        a->st_ctim.tv_sec==b->st_ctim.tv_sec && a->st_ctim.tv_nsec==b->st_ctim.tv_nsec;
#endif
}
/* Exact bounded old bytes and identity; caller holds cooperative directory lock. */
static int update_matches(struct atomic_slot *a,int initial) {
    struct stat named,opened,after;
    size_t size=strnlen(a->expected,ATOMIC_MAX+1);
    if(size>ATOMIC_MAX) return 0;
    if(fstatat(a->parent,a->target,&named,AT_SYMLINK_NOFOLLOW) ||
       !S_ISREG(named.st_mode) || (named.st_mode&07777)!=0600 || named.st_uid!=geteuid() ||
       named.st_nlink!=1 || named.st_size<0 || (uint64_t)named.st_size!=size) return 0;
    if(!initial && !same_version(&a->old,&named)) return 0;
    int fd=openat(a->parent,a->target,O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    if(fd<0) return 0;
    int good=!fstat(fd,&opened) && same_version(&named,&opened);
    size_t pos=0;char buf[4096];
    while(good && pos<size) {
        size_t amount=size-pos < sizeof(buf) ? size-pos : sizeof(buf);
        ssize_t n=read(fd,buf,amount);
        if(n<0 && errno==EINTR) continue;
        if(n<=0 || memcmp(buf,a->expected+pos,(size_t)n)) {good=0;break;}
        pos+=(size_t)n;
    }
    if(good) {
        ssize_t n;
        do {n=read(fd,buf,1);} while(n<0 && errno==EINTR);
        good=n==0 && !fstat(fd,&after) && same_version(&named,&after) &&
             !fstatat(a->parent,a->target,&after,AT_SYMLINK_NOFOLLOW) && same_version(&named,&after);
    }
    if(close(fd)) good=0;
    if(good && initial) a->old=named;
    return good;
}
static int32_t atomic_begin_impl(int32_t token,int32_t index,int32_t expected_index) {
    struct directory_slot *dir=directory(token);
    const char *name=argument(index);
    if(!dir || !name || !*name || strchr(name,'/') || !strcmp(name,".") ||
        !strcmp(name,"..") || !strncmp(name,".moraine-stage-",15)) return FS_INVALID;
    if(strnlen(name,FS_COMPONENT+1)>FS_COMPONENT) return FS_LIMIT;
    const char *expected=expected_index>0 ? argument(expected_index) : NULL;
    if(expected_index>0 && !expected) return FS_INVALID;
    if(expected && strnlen(expected,ATOMIC_MAX+1)>ATOMIC_MAX) return FS_LIMIT;
    struct stat current;
    if(!expected) {
        if(!fstatat(dirfd(dir->dir),name,&current,AT_SYMLINK_NOFOLLOW)) return FS_CHANGED;
        if(errno!=ENOENT) return fs_error(errno);
    }
    int k;
    for(k=0;k<ATOMIC_SLOTS;++k)
        if(!atomics[k].active && atomics[k].generation<(INT32_MAX-ATOMIC_SLOTS)/ATOMIC_SLOTS) break;
    if(k==ATOMIC_SLOTS) return FS_LIMIT;
    struct atomic_slot *a=&atomics[k];
    a->parent=openat(dirfd(dir->dir),".",directory_flags);
    if(a->parent<0) return fs_error(errno);
    a->stage=a->fd=-1;a->active=1;a->failed=0;a->count=0;
    strcpy(a->target,name);a->updating=expected!=NULL;a->expected=expected;
    if(a->updating) {
        if(flock(a->parent,LOCK_EX|LOCK_NB)) {atomic_cleanup(a);return FS_CHANGED;}
        if(!update_matches(a,1)) {atomic_cleanup(a);return FS_CHANGED;}
    }
    int created=0;
    for(int i=0;i<64 && atomic_nonce<UINT64_MAX;++i) {
        snprintf(a->temporary,sizeof(a->temporary),".moraine-stage-%ld-%" PRIu64,(long)getpid(),++atomic_nonce);
        if(!mkdirat(a->parent,a->temporary,0700)) {created=1;break;}
        if(errno!=EEXIST) {int e=errno;atomic_cleanup(a);return fs_error(e);}
    }
    if(!created) {atomic_cleanup(a);return FS_LIMIT;}
    if(fstatat(a->parent,a->temporary,&a->identity,AT_SYMLINK_NOFOLLOW)) {
        atomic_cleanup(a);return FS_IO;
    }
    a->stage=openat(a->parent,a->temporary,directory_flags);
    struct stat actual;
    if(a->stage<0 || fstat(a->stage,&actual) || !S_ISDIR(actual.st_mode) ||
       actual.st_dev!=a->identity.st_dev || actual.st_ino!=a->identity.st_ino ||
       (actual.st_mode&077) || actual.st_uid!=geteuid()) {
        if(a->stage>=0) close(a->stage);
        a->stage=-1;
        struct stat n;
        if(!fstatat(a->parent,a->temporary,&n,AT_SYMLINK_NOFOLLOW) &&
            n.st_dev==a->identity.st_dev && n.st_ino==a->identity.st_ino)
            unlinkat(a->parent,a->temporary,AT_REMOVEDIR);
        atomic_cleanup(a);return FS_CHANGED;
    }
    a->fd=openat(a->stage,"data",O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
    if(a->fd<0) {int e=errno;atomic_cleanup(a);return fs_error(e);}
    if(fchmod(a->fd,0600)) {int e=errno;atomic_cleanup(a);return fs_error(e);}
    ++a->generation;return a->generation*ATOMIC_SLOTS+k;
}
int32_t moraine_fs_atomic_begin(int32_t token,int32_t index) {
    return atomic_begin_impl(token,index,0);
}
int32_t moraine_fs_atomic_update_begin(int32_t token,int32_t index,int32_t expected) {
    if(expected<=0) return FS_INVALID;
    return atomic_begin_impl(token,index,expected);
}
int32_t moraine_fs_atomic_write(int32_t token,uint64_t byte) {
    struct atomic_slot *a=atomic_lookup(token);
    if(!a || a->failed) return FS_INVALID;
    if(byte>255 || a->count==ATOMIC_MAX) {a->failed=1;return FS_LIMIT;}
    unsigned char b=(unsigned char)byte;
    ssize_t n;
    do {n=write(a->fd,&b,1);} while(n<0 && errno==EINTR);
    if(n!=1) {a->failed=1;return FS_IO;}
    ++a->count;return 0;
}
int32_t moraine_fs_atomic_abort(int32_t token) {
    struct atomic_slot *a=atomic_lookup(token);
    return a ? atomic_cleanup(a) : FS_INVALID;
}
int32_t moraine_fs_atomic_commit(int32_t token) {
    struct atomic_slot *a=atomic_lookup(token);
    if(!a) return FS_INVALID;
    if(a->failed || fsync(a->fd)) {atomic_cleanup(a);return FS_IO;}
    struct stat opened,named;
    if(fstat(a->fd,&opened) || fstatat(a->stage,"data",&named,AT_SYMLINK_NOFOLLOW) ||
       !S_ISREG(named.st_mode) || named.st_ino!=opened.st_ino || named.st_dev!=opened.st_dev ||
       named.st_nlink!=1) {atomic_cleanup(a);return FS_CHANGED;}
    if(close(a->fd)) {a->fd=-1;atomic_cleanup(a);return FS_IO;}
    a->fd=-1;
    if(a->updating) {
        if(named.st_gid!=a->old.st_gid || !update_matches(a,0)) {atomic_cleanup(a);return FS_CHANGED;}
        if(renameat(a->stage,"data",a->parent,a->target)) {
            int e=errno;atomic_cleanup(a);return fs_error(e);
        }
        return atomic_cleanup(a)==0 ? 0 : 1;
    }
    if(linkat(a->stage,"data",a->parent,a->target,0)) {
        int e=errno;atomic_cleanup(a);return e==EEXIST ? FS_CHANGED : fs_error(e);
    }
    return atomic_cleanup(a)==0 ? 0 : 1;
}

/* Hosted TCP is intentionally limited to IPv4 loopback, including client peers. */
enum {
    NET_SLOTS = 8, NET_LISTENER = 1, NET_STREAM = 2, NET_DATAGRAM = 3, NET_MAX_MS = 30000,
    NET_IO = -1, NET_INVALID = -2, NET_LIMIT = -3, NET_TIMEOUT = -4
};
static struct net_slot {
    int fd, kind;
    int32_t generation;
    size_t position, length;
    int32_t parent, event, cursor, used, claimed;
    uint64_t queued_until;
    int touched;
    uint64_t expires;
    unsigned char input[10240];
} nets[NET_SLOTS];

// Only applications opting into service shutdown change signal handling.
static volatile sig_atomic_t stop_requested;
static void request_stop(int sig) { (void)sig; stop_requested = 1; }
int32_t moraine_net_watch_stop(void) {
    struct sigaction action = {0}, previous;
    action.sa_handler = request_stop;
    sigemptyset(&action.sa_mask);
    if (sigaction(SIGTERM, &action, &previous)) return NET_IO;
    if (sigaction(SIGINT, &action, NULL)) {
        sigaction(SIGTERM, &previous, NULL);
        return NET_IO;
    }
    return 0;
}
int32_t moraine_net_stopping(void) { return stop_requested ? 1 : 0; }

static uint64_t monotonic_ms(void) {
    struct timespec time;
    if (clock_gettime(CLOCK_MONOTONIC, &time)) return 0;
    return (uint64_t)time.tv_sec * 1000 + (uint64_t)time.tv_nsec / 1000000;
}

// One OS random word, with a distinct failure value outside the u32 range.
uint64_t moraine_net_random_word(void) {
    uint32_t word;
#ifdef __APPLE__
    arc4random_buf(&word, sizeof word);
#elif defined(__linux__)
    ssize_t n;
    do { n = getrandom(&word, sizeof word, 0); } while (n < 0 && errno == EINTR);
    if (n != sizeof word) return UINT64_MAX;
#else
    return UINT64_MAX;
#endif
    return word;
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

/* Observe selected directions without consuming data. Lower 8 result bits
 * are readable, upper 8 writable. Terminal events notify only requested
 * directions so the next I/O can report EOF or the actual transport error. */
static int32_t net_wait_io(uint32_t count, const int32_t tokens[NET_SLOTS],
        uint32_t reads, uint32_t writes, uint64_t deadline) {
    if (!count || count > NET_SLOTS) return NET_INVALID;
    unsigned allowed = (1u << count) - 1u;
    if ((reads | writes) != allowed) return NET_INVALID;
    struct pollfd selected[NET_SLOTS];
    unsigned buffered = 0;
    for (uint32_t i = 0; i < count; ++i) {
        struct net_slot *s = net_lookup(tokens[i], 0);
        unsigned bit = 1u << i;
        if (!s || ((writes & bit) && s->kind != NET_STREAM)) return NET_INVALID;
        for (uint32_t j = 0; j < i; ++j)
            if (tokens[j] == tokens[i]) return NET_INVALID;
        short events = ((reads & bit) ? POLLIN : 0) | ((writes & bit) ? POLLOUT : 0);
        selected[i] = (struct pollfd){s->fd, events, 0};
        if ((reads & bit) && s->kind == NET_STREAM && s->position < s->length)
            buffered |= bit;
    }
    for (;;) {
        int time = remaining_ms(deadline);
        if (time < 0) return time;
        int n = poll(selected, count, buffered ? 0 : time);
        if (n < 0) {
            if (errno == EINTR) continue;
            return NET_IO;
        }
        unsigned mask = buffered;
        for (uint32_t i = 0; i < count; ++i) {
            unsigned bit = 1u << i;
            short ready = selected[i].revents;
            if (ready & POLLNVAL) return NET_IO;
            if ((reads & bit) && (ready & (POLLIN | POLLHUP | POLLERR)))
                mask |= bit;
            if ((writes & bit) && (ready & (POLLOUT | POLLHUP | POLLERR)))
                mask |= bit << NET_SLOTS;
        }
        if (mask) return (int32_t)mask;
        if (!n) return NET_TIMEOUT;
    }
}

int32_t moraine_net_wait_readable(uint32_t count, int32_t t0, int32_t t1,
        int32_t t2, int32_t t3, int32_t t4, int32_t t5, int32_t t6,
        int32_t t7, uint64_t deadline) {
    if (!count || count > NET_SLOTS) return NET_INVALID;
    const int32_t tokens[NET_SLOTS] = {t0,t1,t2,t3,t4,t5,t6,t7};
    return net_wait_io(count, tokens, (1u << count) - 1u, 0, deadline);
}

int32_t moraine_net_wait_io(uint32_t count, int32_t t0, int32_t t1,
        int32_t t2, int32_t t3, int32_t t4, int32_t t5, int32_t t6,
        int32_t t7, uint32_t reads, uint32_t writes, uint64_t deadline) {
    const int32_t tokens[NET_SLOTS] = {t0,t1,t2,t3,t4,t5,t6,t7};
    return net_wait_io(count, tokens, reads, writes, deadline);
}

static int32_t net_adopt(int fd, int kind) {
    for (int k = 0; k < NET_SLOTS; ++k) {
        struct net_slot *s = &nets[k];
        if (s->kind || s->generation >= (INT32_MAX - NET_SLOTS)/NET_SLOTS) continue;
        s->fd = fd;
        s->kind = kind;
        s->position = s->length = 0;
        s->parent=s->event=s->cursor=s->used=s->claimed=0;
        s->expires=s->queued_until=0;
        s->touched=0;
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
    /* Allow a new listener after shutdown while accepted sockets are in TIME_WAIT. */
    int reuse = 1;
    if (socket_flags(fd) || setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse)) ||
        bind(fd, (struct sockaddr *)&addr, sizeof(addr)) || listen(fd, 8)) {
        close(fd);
        return NET_IO;
    }
    return net_adopt(fd, NET_LISTENER);
}

int32_t moraine_net_port(int32_t token) {
    struct net_slot *s = net_lookup(token, NET_LISTENER);
    if (!s) s=net_lookup(token,NET_DATAGRAM);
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

/* One listener owns a bounded set of pending receives. A positive return
 * selects a stream until the caller defers, detaches or closes it. No framing
 * or protocol decisions are made here. */
/* Restricted service-worker process admission. The calling service must
 * remain single threaded and must not initialize DB/client state in the
 * parent. No worker can fork another worker; only its claimed stream survives.
 * Parent owns exact child PIDs, not arbitrary process groups. */
enum { WORKER_DEFAULT=2, WORKER_MAX=8 };
static pid_t workers[WORKER_MAX];
static int worker_child;
static int worker_db_initialized;
/* Optional diagnostic events, only on a drained pipe. In this explicit mode
 * access/metric writes are best effort, nonblocking, each <= PIPE_BUF.
 * No paths, SQL, credentials, rows, or native error strings are recorded. */
static int metrics_enabled=-1;
static uint64_t worker_started;
enum { DB_CONNECT, DB_PREPARE, DB_STEP, DB_COMMIT, DB_ROLLBACK, DB_ACQUIRE, DB_RELEASE, DB_PHASES };
static struct { uint64_t count, errors, elapsed; } db_phases[DB_PHASES];
static int metrics_active(void) {
    if(metrics_enabled<0) {
        const char *setting=getenv("MORAINE_WORKER_METRICS");
        struct stat st;
        metrics_enabled=0;
        if(setting && !strcmp(setting,"1") && !fstat(STDOUT_FILENO,&st) && S_ISFIFO(st.st_mode)) {
            int flags=fcntl(STDOUT_FILENO,F_GETFL);
            if(flags>=0 && !fcntl(STDOUT_FILENO,F_SETFL,flags|O_NONBLOCK)) metrics_enabled=1;
        }
    }
    return metrics_enabled;
}
static uint64_t metric_clock(void) {
    struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC,&t)) return 0;
    return (uint64_t)t.tv_sec*1000000u+(uint64_t)t.tv_nsec/1000u;
}
static void metric_event(const char *name,uint64_t count,uint64_t errors,uint64_t elapsed) {
    if(!metrics_active())return;
    char line[192];
    int n=snprintf(line,sizeof line,"{\"metric\":\"%s\",\"count\":%" PRIu64 ",\"errors\":%" PRIu64 ",\"elapsed_us\":%" PRIu64 "}\n",
                   name,count,errors,elapsed);
    if(n>0 && n<(int)sizeof line) {
        /* One atomic best-effort write; no retry on a congested sink. */
        ssize_t ignored=write(STDOUT_FILENO,line,(size_t)n);(void)ignored;
    }
}
uint64_t moraine_host_db_metric_start(void) {
    return worker_child && metrics_active()?metric_clock():0;
}
void moraine_host_db_metric_end(int phase,uint64_t start,int failed) {
    if(!start || phase<0 || phase>=DB_PHASES)return;
    uint64_t end=metric_clock();
    if(end<start)return;
    ++db_phases[phase].count;
    db_phases[phase].errors+=failed!=0;
    db_phases[phase].elapsed+=end-start;
}
static void finish_metrics(int status) {
    if(!metrics_active())return;
    uint64_t end=metric_clock();
    if(worker_started && end>=worker_started)metric_event("worker_total",1,status>=500,end-worker_started);
    static const char *names[DB_PHASES]={"db_connect","db_prepare","db_step","db_commit","db_rollback","db_acquire","db_release"};
    for(int i=0;i<DB_PHASES;i++)
        if(db_phases[i].count)metric_event(names[i],db_phases[i].count,db_phases[i].errors,db_phases[i].elapsed);
}

void moraine_host_db_initialized(void) {worker_db_initialized=1;}
static void worker_event(int method,int status) {
    int best_effort=metrics_active();
    char line[96];
    int n=snprintf(line,sizeof line,"{\"method_code\":%d,\"status\":%d}\n",method,status);
    if(n>0 && n<(int)sizeof line) {
        ssize_t ignored;
        do {ignored=write(STDOUT_FILENO,line,(size_t)n);} while(ignored<0 && errno==EINTR && !best_effort);
    }
}
/* A private stream per child. One readiness byte grants exactly one job.
 * Invalidate all inherited session snapshots on session changes. No replay
 * after sendmsg, including when a child exits before acknowledging the job. */
static struct lane { int channel, listener, ready; uint64_t since; } lanes[WORKER_MAX];
static int inbox=-1, jobs;
static void retire(struct lane *lane) {
    if(lane->listener)close(lane->channel);
    memset(lane,0,sizeof *lane);
}
int32_t moraine_net_worker_rotate(void) {
    for(int i=0;i<WORKER_MAX;i++)retire(&lanes[i]);
    return 0;
}
static void check_lane(struct lane *lane) {
    if(!lane->listener)return;
    if(lane->ready) {
        if(monotonic_ms()-lane->since>=600)retire(lane);
        return;
    }
    char ack;
    ssize_t n=recv(lane->channel,&ack,1,MSG_DONTWAIT);
    if(n==1 && ack=='R') {
        lane->ready=1;
        lane->since=monotonic_ms();
    } else if(!n || (n<0 && errno!=EINTR && errno!=EAGAIN && errno!=EWOULDBLOCK))retire(lane);
}
static void attach_fd(struct msghdr *msg,struct iovec *v,void *control) {
    msg->msg_iov=v;
    msg->msg_iovlen=1;
    msg->msg_control=control;
    msg->msg_controllen=CMSG_SPACE(sizeof(int));
}
union rights_buffer {struct cmsghdr align; unsigned char data[CMSG_SPACE(sizeof(int))];};
static int handoff(struct lane *lane,struct net_slot *s) {
    uint32_t length=(uint32_t)s->length;
    struct iovec v={&length,sizeof length};
    struct msghdr msg={0};
    union rights_buffer control={0};
    attach_fd(&msg,&v,control.data);
    struct cmsghdr *c=CMSG_FIRSTHDR(&msg);
    c->cmsg_level=SOL_SOCKET;c->cmsg_type=SCM_RIGHTS;c->cmsg_len=CMSG_LEN(sizeof(int));
    memcpy(CMSG_DATA(c),&s->fd,sizeof(int));
    lane->ready=0;
    if(sendmsg(lane->channel,&msg,MSG_DONTWAIT)!=sizeof length ||
       send(lane->channel,s->input,length,MSG_DONTWAIT)!=(ssize_t)length) {
        retire(lane);
        return NET_IO;
    }
    close(s->fd);s->kind=0;
    metric_event("worker_reuse",1,0,0);
    return 1;
}
int32_t moraine_net_worker_next(int32_t method,int32_t status) {
    if(!worker_child)return NET_INVALID;
    finish_metrics(status);
    worker_event(method,status);
    if(inbox<0 || status>=500 || ++jobs>=256 || send(inbox,"R",1,0)!=1)return 0;
    uint32_t length=0;
    struct iovec v={&length,sizeof length};
    struct msghdr msg={0};
    union rights_buffer control={0};
    attach_fd(&msg,&v,control.data);
    if(recvmsg(inbox,&msg,MSG_WAITALL)!=sizeof length || !length ||
       length>sizeof nets[0].input || (msg.msg_flags&MSG_CTRUNC))return 0;
    struct cmsghdr *c=CMSG_FIRSTHDR(&msg);
    if(!c || c->cmsg_level!=SOL_SOCKET || c->cmsg_type!=SCM_RIGHTS || c->cmsg_len!=CMSG_LEN(sizeof(int)))return 0;
    int fd;
    memcpy(&fd,CMSG_DATA(c),sizeof fd);
    int token=net_adopt(fd,NET_STREAM);
    if(token<=0)return 0;
    struct net_slot *s=net_lookup(token,NET_STREAM);
    if(recv(inbox,s->input,length,MSG_WAITALL)!=(ssize_t)length)return 0;
    s->length=length;
    memset(db_phases,0,sizeof db_phases);
    worker_started=metrics_active()?metric_clock():0;
    return token;
}
static void reap_workers(void) {
    for (int i=0;i<WORKER_MAX;i++) {
        if (!workers[i]) continue;
        check_lane(&lanes[i]);
        int status;
        pid_t done;
        do {done=waitpid(workers[i],&status,WNOHANG);} while(done<0 && errno==EINTR);
        if (done==workers[i]) {
            if(!WIFEXITED(status) || WEXITSTATUS(status))metric_event("worker_abnormal_exit",1,1,0);
            retire(&lanes[i]);
            workers[i]=0;
        } else if(done<0 && errno==ECHILD) {
            metric_event("worker_reap_missing",1,1,0);
            retire(&lanes[i]);
            workers[i]=0;
        }
    }
}
/* Only complete, parsed, unmodified frames can wait. The queue owns the fd,
 * outside the receive slots. Re-admission always goes through the application
 * parser and current session table, never through a saved authorization. */
enum { QUEUE_MAX=4, QUEUE_MS=100 };
static struct net_slot waiting[QUEUE_MAX];
static int queued;
static int queue_budget(void) {
    const char *v=getenv("MORAINE_QUEUE_MS");
    if(!v || !*v)return QUEUE_MS;
    int ms=0;
    for(;*v;v++) {
        if(*v<'0'||*v>'9')return QUEUE_MS;
        ms=10*ms+(*v-'0');
        if(ms>QUEUE_MS)return QUEUE_MS;
    }
    return ms?ms:QUEUE_MS;
}

static void drop_waiting(int listener) {
    int keep=0;
    for(int i=0;i<queued;i++) {
        if(!listener || waiting[i].claimed==listener) {
            close(waiting[i].fd);
            if(!worker_child)metric_event("queue_shutdown",1,1,0);
        } else waiting[keep++]=waiting[i];
    }
    while(queued>keep)memset(&waiting[--queued],0,sizeof waiting[0]);
}

static int take_waiting(int listener,uint64_t now) {
    int live=0;
    for(int i=0;i<WORKER_MAX;i++)live+=workers[i]!=0 && !(lanes[i].ready && lanes[i].listener==listener);
    for(int i=0;i<queued;i++) {
        struct net_slot *q=&waiting[i];
        if(q->claimed!=listener)continue;
        int expired=now>=q->queued_until;
        if(!expired && live>=q->used)return 0;
        int token=net_adopt(q->fd,NET_STREAM);
        if(token>0) {
            struct net_slot *s=net_lookup(token,NET_STREAM);
            s->parent=listener;
            s->queued_until=q->queued_until;
            if(expired)s->event=NET_LIMIT;
            else {
                s->length=q->length;
                memcpy(s->input,q->input,q->length);
            }
            metric_event(expired?"queue_timeout":"queue_ready",1,expired,0);
        }
        memmove(q,q+1,(queued-i-1)*sizeof *q);
        memset(&waiting[--queued],0,sizeof *q);
        return token;
    }
    return 0;
}

static int32_t start_worker(int32_t listener,int32_t token,int32_t limit,int defer,int reuse) {
    if(worker_child || stop_requested || limit<1 || limit>WORKER_MAX) {metric_event("worker_invalid",1,1,0);return NET_INVALID;}
    if(worker_db_initialized) {metric_event("worker_invalid",1,1,0);return NET_INVALID;}
    struct net_slot *l=net_lookup(listener,NET_LISTENER),*s=net_lookup(token,NET_STREAM);
    if(!l || !s || s->parent || s->event || s->claimed!=listener) {metric_event("worker_invalid",1,1,0);return NET_INVALID;}
    for(int i=0;i<SLOTS;i++) if(slots[i].file) {metric_event("worker_invalid",1,1,0);return NET_INVALID;}
    for(int i=0;i<DIR_SLOTS;i++) if(dirs[i].dir) {metric_event("worker_invalid",1,1,0);return NET_INVALID;}
    for(int i=0;i<ATOMIC_SLOTS;i++) if(atomics[i].active) {metric_event("worker_invalid",1,1,0);return NET_INVALID;}
    reap_workers();
    int free_slot=-1, live=0;
    for(int i=0;i<WORKER_MAX;i++) {
        if(workers[i]) ++live;
        else if(free_slot<0) free_slot=i;
    }
    if(s->queued_until && monotonic_ms()>=s->queued_until) {
        metric_event("queue_timeout",1,1,0);
        return NET_LIMIT;
    }
    reuse=reuse && !s->touched && s->position && s->position==s->length;
    if(reuse && live<=limit)for(int i=0;i<WORKER_MAX;i++)
        if(lanes[i].listener==listener && lanes[i].ready)return handoff(&lanes[i],s);
    if(live>=limit || free_slot<0) {
        if(defer && !s->queued_until && !s->touched && s->position && s->position==s->length) {
            if(queued==QUEUE_MAX) {metric_event("queue_full",1,1,0);return NET_LIMIT;}
            struct net_slot *q=&waiting[queued++];
            *q=*s;
            q->used=limit;
            q->queued_until=moraine_net_deadline(queue_budget());
            s->kind=0;
            metric_event("queue_enter",1,0,0);
            return 1;
        }
        metric_event("worker_capacity",1,1,0);
        return NET_LIMIT;
    }
    if(fflush(stdout) || fflush(stderr)) {metric_event("worker_flush_failed",1,1,0);return NET_IO;}
    int pair[2]={-1,-1};
    if(reuse && socketpair(AF_UNIX,SOCK_STREAM,0,pair))return NET_IO;
    pid_t pid=fork();
    if(pid<0) {
        if(reuse){close(pair[0]);close(pair[1]);}
        metric_event("worker_fork_failed",1,1,0);return NET_IO;}
    if(!pid) {
        worker_child=1;
        moraine_net_worker_rotate();
        if(reuse){close(pair[0]);inbox=pair[1];}
        drop_waiting(0);
        worker_started=metrics_active()?metric_clock():0;
        memset(workers,0,sizeof workers);
        /* Shutdown in parent drains; forced child termination uses default. */
        if (signal(SIGTERM,SIG_DFL)==SIG_ERR || signal(SIGINT,SIG_IGN)==SIG_ERR) _exit(6);
        for(int i=0;i<NET_SLOTS;i++) {
            if(nets[i].kind && &nets[i]!=s) {
                close(nets[i].fd);
                nets[i].kind=0;
            }
        }
        return 0;
    }
    if(reuse) {
        close(pair[1]);
        lanes[free_slot]=(struct lane){pair[0],listener,0,0};
    }
    workers[free_slot]=pid;
    close(s->fd);
    s->kind=0;
    return 1;
}
int32_t moraine_net_worker_start_bounded(int32_t listener,int32_t token,int32_t limit) {
    return start_worker(listener,token,limit,0,0);
}
int32_t moraine_net_worker_dispatch(int32_t listener,int32_t token,int32_t limit) {
    const char *setting=getenv("MORAINE_WORKER_QUEUE");
    const char *reuse=getenv("MORAINE_WORKER_REUSE");
    return start_worker(listener,token,limit,setting && !strcmp(setting,"1"),reuse && !strcmp(reuse,"1"));
}
int32_t moraine_net_worker_start(int32_t listener,int32_t token) {
    return moraine_net_worker_start_bounded(listener,token,WORKER_DEFAULT);
}
int32_t moraine_net_worker_log(int32_t method,int32_t status) {
    worker_event(method,status);
    return 0;
}
int32_t moraine_net_worker_finish(int32_t method,int32_t status) {
    if(!worker_child) return NET_INVALID;
    finish_metrics(status);
    worker_event(method,status);
    _exit(0);
}
/* Drain admitted work for up to 5s, then terminate only tracked child PIDs.
 * A killed transaction is not automatically replayed. */
int32_t moraine_net_worker_drain(void) {
    if(worker_child) return NET_INVALID;
    moraine_net_worker_rotate();
    uint64_t end=monotonic_ms()+5000u;
    for (;;) {
        reap_workers();
        int live=0;
        for(int i=0;i<WORKER_MAX;i++) if(workers[i]) ++live;
        if(!live) return 0;
        if(monotonic_ms()>=end) break;
        struct timespec wait={0,20000000};
        nanosleep(&wait,NULL);
    }
    for(int i=0;i<WORKER_MAX;i++) {
        if(!workers[i]) continue;
        metric_event("worker_forced_stop",1,1,0);
        kill(workers[i],SIGKILL);
        pid_t done;
        do {done=waitpid(workers[i],NULL,0);} while(done<0 && errno==EINTR);
        workers[i]=0;
    }
    return NET_TIMEOUT;
}

static uint32_t pending_streams(int32_t listener) {
    uint32_t n=0;
    for (int i=0;i<NET_SLOTS;i++)
        if (nets[i].kind==NET_STREAM && nets[i].parent==listener) n++;
    return n;
}

int32_t moraine_net_next(int32_t listener, int32_t timeout, int32_t limit) {
    struct net_slot *l=net_lookup(listener,NET_LISTENER);
    if (!l || timeout<1 || timeout>NET_MAX_MS || limit<1 || limit>NET_SLOTS-2) return NET_INVALID;
    (void)metrics_active();
    while (!stop_requested) {
        reap_workers();
        uint64_t now=monotonic_ms();
        if (!now) return NET_IO;
        if(queued) {
            int token=take_waiting(listener,now);
            if(token)return token;
        }
        struct pollfd fds[NET_SLOTS]={{l->fd,POLLIN,0}};
        int slots[NET_SLOTS], n=1, wait=queued?2:100;
        for (int k=0;k<NET_SLOTS;k++) {
            int i=(l->cursor+k)%NET_SLOTS;
            struct net_slot *s=&nets[i];
            if (s->kind!=NET_STREAM || s->parent!=listener) continue;
            if (now>=s->expires) {
                s->event=NET_TIMEOUT;
                return s->generation*NET_SLOTS+i;
            }
            if (s->expires-now<(uint64_t)wait) wait=(int)(s->expires-now);
            slots[n]=i;
            fds[n++]=(struct pollfd){s->fd,POLLIN,0};
        }
        int ready=poll(fds,n,wait);
        if (ready<0 && errno!=EINTR) return NET_IO;
        if (ready<=0 || stop_requested) continue;
        for (int j=1;j<n;j++) {
            if (!fds[j].revents) continue;
            int i=slots[j];
            struct net_slot *s=&nets[i];
            l->cursor=(i+1)%NET_SLOTS;
            int token=s->generation*NET_SLOTS+i;
            if (monotonic_ms()>=s->expires) {s->event=NET_TIMEOUT;return token;}
            if (s->length==sizeof(s->input)) {s->event=NET_LIMIT;metric_event("frame_capacity",1,1,0);return token;}
            ssize_t r=recv(s->fd,s->input+s->length,sizeof(s->input)-s->length,0);
            if (r<0 && (errno==EINTR || errno==EAGAIN || errno==EWOULDBLOCK)) continue;
            if (r<=0) {s->event=NET_IO;return token;}
            s->length+=(size_t)r;
            return token;
        }
        if (fds[0].revents) {
            /* During a burst the SYNs can all arrive before any HTTP data.
             * Give admitted streams one bounded readiness turn before rejecting
             * another connection. Never wait for an individual client. */
            if(n-1>=limit && poll(fds+1,n-1,wait<2?wait:2)>0)continue;
            if(stop_requested)return 0;
            int token=moraine_net_accept(listener,moraine_net_deadline(10));
            if (token==NET_TIMEOUT) continue;
            if (token<0) return token;
            struct net_slot *s=net_lookup(token,NET_STREAM);
            s->parent=listener;
            s->expires=moraine_net_deadline(timeout);
            if (pending_streams(listener)>(uint32_t)limit) {
                /* Drain immediately available bytes before an overload reply. */
                ssize_t r=recv(s->fd,s->input,sizeof(s->input),0);
                if (r>0) s->length=(size_t)r;
                s->event=NET_LIMIT;
                metric_event("pending_capacity",1,1,0);
                return token;
            }
        }
    }
    return 0;
}

int32_t moraine_net_pending(int32_t token) {
    struct net_slot *s=net_lookup(token,NET_STREAM);
    if (!s || !s->parent || s->position) return NET_INVALID;
    return s->event ? s->event : (int32_t)s->length;
}

uint64_t moraine_net_peek(int32_t token,uint32_t offset) {
    struct net_slot *s=net_lookup(token,NET_STREAM);
    return s && s->parent && offset<s->length ? s->input[offset] : 259u;
}

/* Fixed window per listener. Only completed frames consume quota. */
int32_t moraine_net_claim(int32_t listener,int32_t token,int32_t per_second) {
    struct net_slot *l=net_lookup(listener,NET_LISTENER),*s=net_lookup(token,NET_STREAM);
    if (!l || !s || s->parent!=listener || s->event || per_second<1) return NET_INVALID;
    uint64_t now=monotonic_ms();
    if (!now) return NET_IO;
    s->parent=0;
    if(s->queued_until) {s->claimed=listener;return 0;}
    if (now>=l->expires) {l->expires=now+1000;l->used=0;}
    if (l->used>=per_second) {metric_event("rate_limit",1,1,0);return NET_LIMIT;}
    l->used++;
    s->claimed=listener;
    return 0;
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

/* Single nonblocking receive attempt; buffered data is consumed first.
 * Interrupted syscalls and no available data are retryable, never EOF. */
uint64_t moraine_net_try_read_byte(int32_t token) {
    struct net_slot *s = net_lookup(token, NET_STREAM);
    if (!s) return 259u;
    if (s->position < s->length) return s->input[s->position++];
    s->touched=1;
    ssize_t received = recv(s->fd, s->input, 1024, 0);
    if (received > 0) {
        s->length = (size_t)received;
        s->position = 1;
        return s->input[0];
    }
    if (!received) return EOF_BYTE;
    if (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK) return 260u;
    return IO_ERROR;
}

uint64_t moraine_net_read_byte(int32_t token, uint64_t deadline) {
    struct net_slot *s = net_lookup(token, NET_STREAM);
    if (!s) return 259u;
    int time = remaining_ms(deadline);
    if (time < 0) return read_status(time);
    if (s->position < s->length) return s->input[s->position++];
    s->touched=1;
    for (;;) {
        int ready = wait_socket(s->fd, POLLIN, deadline);
        if (ready < 0) return read_status(ready);
        ssize_t received = recv(s->fd, s->input, 1024, 0);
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
    s->touched=1;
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

/* Pack bytes explicitly across the fixed scalar ABI, no pointer from Moraine.
 * One nonblocking send, return the actual prefix accepted. No staging globals. */
int32_t moraine_net_try_write_some(int32_t token, uint32_t count,
        uint64_t w0, uint64_t w1, uint64_t w2, uint64_t w3,
        uint64_t w4, uint64_t w5, uint64_t w6, uint64_t w7) {
    struct net_slot *s = net_lookup(token, NET_STREAM);
    if (!s || !count || count > 64) return NET_INVALID;
    const uint64_t words[8] = {w0,w1,w2,w3,w4,w5,w6,w7};
    unsigned char bytes[64];
    for (uint32_t i = 0; i < count; ++i)
        bytes[i] = (unsigned char)(words[i/8] >> ((i%8)*8));
    s->touched=1;
    ssize_t sent = send(s->fd, bytes, count, 0);
    if (sent > 0) return (int32_t)sent;
    if (sent < 0 && (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK))
        return 0;
    return NET_IO;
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
    if (s->kind==NET_LISTENER) {
        drop_waiting(token);
        for(int i=0;i<WORKER_MAX;i++)if(lanes[i].listener==token)retire(&lanes[i]);
        for (int i=0;i<NET_SLOTS;i++) {
            if (nets[i].kind==NET_STREAM && nets[i].parent==token) {
                close(nets[i].fd);
                nets[i].kind=0;
            }
        }
    }
    int fd = s->fd;
    s->kind = 0;
    return close(fd) ? NET_IO : 0;
}

int main(int argc, char **argv) {
    arg_count = argc;
    args = argv;
    signal(SIGPIPE, SIG_IGN);
    int result = moraine_main(argc);
    if(worker_child) _exit(result);
    if(moraine_net_worker_drain() && !result) result=6;
    for (int k = 0; k < SLOTS; ++k) {
        if (slots[k].file) {
            if (fclose(slots[k].file) && !result) result = 4;
            slots[k].file = NULL;
        }
    }
    for (int k=0;k<ATOMIC_SLOTS;++k) {
        if(atomics[k].active && atomic_cleanup(&atomics[k]) && !result) result=4;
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

static const char *fs_leaf(int32_t index) {
    const char *s = argument(index);
    return s && *s && !strchr(s,'/') && strcmp(s,".") && strcmp(s,"..") &&
        strncmp(s,".moraine-stage-",15) && strlen(s)<=FS_COMPONENT ? s : NULL;
}

int32_t moraine_fs_mkdir_arg(int32_t dir, int32_t name) {
    struct directory_slot *d=directory(dir);
    const char *s=fs_leaf(name);
    if (!d || !s) return FS_INVALID;
    return mkdirat(dirfd(d->dir),s,0700) ? fs_error(errno) : 0;
}

int32_t moraine_fs_move_arg(int32_t dir,int32_t from,int32_t to) {
    struct directory_slot *d=directory(dir);
    const char *src=fs_leaf(from), *dst=fs_leaf(to);
    if (!d || !src || !dst) return FS_INVALID;
    int parent=dirfd(d->dir);
    struct stat st;
    if (fstatat(parent,src,&st,AT_SYMLINK_NOFOLLOW) || !S_ISREG(st.st_mode)) return FS_INVALID;
#ifdef __APPLE__
    return renameatx_np(parent,src,parent,dst,RENAME_EXCL) ? fs_error(errno) : 0;
#elif defined(__linux__)
    return renameat2(parent,src,parent,dst,RENAME_NOREPLACE) ? fs_error(errno) : 0;
#else
    return FS_IO;
#endif
}

int32_t moraine_fs_copy_arg(int32_t dir,int32_t from,int32_t to) {
    struct directory_slot *d=directory(dir);
    const char *src=fs_leaf(from);
    if (!d || !src || !fs_leaf(to)) return FS_INVALID;
    struct stat st,opened;
    int parent=dirfd(d->dir);
    if (fstatat(parent,src,&st,AT_SYMLINK_NOFOLLOW) || !S_ISREG(st.st_mode)) return FS_INVALID;
    if (st.st_size>ATOMIC_MAX) return FS_LIMIT;
    int fd=openat(parent,src,O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    if (fd<0) return fs_error(errno);
    if (fstat(fd,&opened) || !same_version(&st,&opened)) {close(fd);return FS_CHANGED;}
    int32_t txn=moraine_fs_atomic_begin(dir,to);
    if (txn<0) {close(fd);return txn;}
    struct atomic_slot *a=atomic_lookup(txn);
    char buf[16384];
    while (a->count<(size_t)st.st_size) {
        ssize_t n=read(fd,buf,sizeof buf);
        if (n<0 && errno==EINTR) continue;
        if (n<=0 || n+ a->count>ATOMIC_MAX) goto fail;
        for (ssize_t i=0;i<n;) {
            ssize_t wrote=write(a->fd,buf+i,n-i);
            if (wrote<0 && errno==EINTR) continue;
            if (wrote<=0) goto fail;
            i+=wrote;
        }
        a->count+=n;
    }
    if (fstat(fd,&opened) || !same_version(&st,&opened)) goto fail;
    close(fd);
    return moraine_fs_atomic_commit(txn);
fail:
    close(fd);
    moraine_fs_atomic_abort(txn);
    return FS_IO;
}

uint64_t moraine_os_env_byte(int32_t key,uint64_t pos) {
    const char *name=argument(key);
    if (!name || !*name || strchr(name,'=')) return IO_ERROR;
    const char *value=getenv(name);
    if (!value) return IO_ERROR;
    return pos<strlen(value) ? (unsigned char)value[pos] : EOF_BYTE;
}

/* Synchronous single-child capture for CLI programs. No shell or inherited environment. */
static unsigned char captured[65536];
static size_t captured_size;
uint64_t moraine_os_output_byte(uint64_t pos) {
    return pos<captured_size ? captured[pos] : EOF_BYTE;
}
int32_t moraine_os_capture(int32_t first,int32_t ms) {
    captured_size=0;
    const char *exe=argument(first);
    if (!exe || exe[0]!='/' || ms<=0 || ms>60000) return -1;
    int fds[2];
    long limit=sysconf(_SC_OPEN_MAX);
    if (limit<3 || limit>INT32_MAX || pipe(fds)) return -1;
    pid_t child=fork();
    if (!child) {
        char *env[]={NULL};
        close(fds[0]);
        if (dup2(fds[1],1)<0) _exit(126);
        int null=open("/dev/null",O_RDWR);
        if (null<0 || dup2(null,0)<0 || dup2(null,2)<0) _exit(126);
        for (int fd=3;fd<limit;fd++) close(fd);
        execve(exe,args+first,env);
        _exit(127);
    }
    close(fds[1]);
    if (child<0) {close(fds[0]);return -1;}
    uint64_t start=moraine_clock_read(1);
    size_t used=0;
    int eof=0, status=0, result=-2;
    while (start!=UINT64_MAX && moraine_clock_read(1)-start<(uint64_t)ms) {
        if (eof) {
            pid_t done=waitpid(child,&status,WNOHANG);
            if (done==child) {
                close(fds[0]);
                captured_size=used;
                return WIFEXITED(status) ? WEXITSTATUS(status) : -4;
            }
            if (done<0 && errno!=EINTR) {close(fds[0]);return -1;}
            poll(NULL,0,1);
            continue;
        }
        struct pollfd p={fds[0],POLLIN,0};
        int ready=poll(&p,1,5);
        if (!ready || (ready<0 && errno==EINTR)) continue;
        if (ready<0) {result=-1;break;}
        unsigned char excess;
        ssize_t n=used==sizeof captured ? read(fds[0],&excess,1)
                                        : read(fds[0],captured+used,sizeof captured-used);
        if (n<0 && errno==EINTR) continue;
        if (n<0) {result=-1;break;}
        if (!n) {eof=1;continue;}
        if (used==sizeof captured) {result=-3;break;}
        used+=n;
    }
    close(fds[0]);
    kill(child,SIGKILL);
    while (waitpid(child,NULL,0)<0 && errno==EINTR) {}
    return result;
}

/* Per-handle datagrams, separate from the TCP read-ahead buffer. */
enum { PACKET_LIMIT=1200 };
static struct packet {
    int32_t token,port,ws_state;
    uint32_t size;
    unsigned char data[PACKET_LIMIT+1];
} packets[NET_SLOTS];
static struct packet *packet_for(int32_t token) {
    if (!net_lookup(token,NET_DATAGRAM) && !net_lookup(token,NET_STREAM)) return NULL;
    struct packet *p=&packets[token%NET_SLOTS];
    if (p->token!=token) {p->token=token;p->size=0;p->port=0;p->ws_state=0;}
    return p;
}
int32_t moraine_net_udp_bind(int32_t port) {
    if (port<0 || port>65535) return NET_INVALID;
    int fd=socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
    if (fd<0) return NET_IO;
    struct sockaddr_in addr=loopback(port);
    if (socket_flags(fd) || bind(fd,(struct sockaddr *)&addr,sizeof addr)) {
        close(fd);return NET_IO;
    }
    return net_adopt(fd,NET_DATAGRAM);
}
int32_t moraine_net_packet_reset(int32_t t) {
    struct packet *p=packet_for(t);
    if (!p) return NET_INVALID;
    p->size=0;
    return 0;
}
int32_t moraine_net_packet_push(int32_t t,uint64_t byte) {
    struct packet *p=packet_for(t);
    if (!p || byte>255) return NET_INVALID;
    if (p->size==PACKET_LIMIT) return NET_LIMIT;
    p->data[p->size++]=(unsigned char)byte;
    return 0;
}
uint64_t moraine_net_packet_byte(int32_t t,uint32_t pos) {
    struct packet *p=packet_for(t);
    return p && pos<p->size ? p->data[pos] : 256;
}
int32_t moraine_net_udp_peer(int32_t t) {
    struct packet *p=packet_for(t);
    return p && p->port ? p->port : NET_INVALID;
}
int32_t moraine_net_udp_receive(int32_t t,uint64_t until) {
    struct net_slot *s=net_lookup(t,NET_DATAGRAM);
    if (!s) return NET_INVALID;
    struct packet *p=packet_for(t);
    p->size=0;p->port=0;
    int rc=wait_socket(s->fd,POLLIN,until);
    if (rc<0) return rc;
    struct sockaddr_in addr={0};
    socklen_t n=sizeof addr;
    ssize_t len=recvfrom(s->fd,p->data,sizeof p->data,0,(struct sockaddr *)&addr,&n);
    if (len<0 || addr.sin_addr.s_addr!=htonl(INADDR_LOOPBACK)) return NET_IO;
    if (len>PACKET_LIMIT) return NET_LIMIT;
    p->port=ntohs(addr.sin_port);p->size=(uint32_t)len;
    return (int32_t)len;
}
int32_t moraine_net_udp_send(int32_t t,int32_t port) {
    struct net_slot *s=net_lookup(t,NET_DATAGRAM);
    if (!s || port<=0 || port>65535) return NET_INVALID;
    struct packet *p=packet_for(t);
    struct sockaddr_in addr=loopback(port);
    return sendto(s->fd,p->data,p->size,0,(struct sockaddr *)&addr,sizeof addr)==p->size ? 0 : NET_IO;
}
/* Binary messages on a server-side, upgraded stream. Validate the entire
 * message before publishing any bytes, including across control frames. */
/* Validate the reassembled message; a code point can span frames. */
static int ws_utf8(const unsigned char *data,uint32_t n) {
    for(uint32_t i=0;i<n;) {
        unsigned b=data[i++];
        if(b<128)continue;
        if(b<194 || b>244)return 0;
        unsigned extra=b<224?1:b<240?2:3;
        if(n-i<extra)return 0;
        if((b==224 && data[i]<160) || (b==237 && data[i]>=160) ||
           (b==240 && data[i]<144) || (b==244 && data[i]>=144))return 0;
        for(unsigned j=0;j<extra;j++)if((data[i++]&192)!=128)return 0;
    }
    return 1;
}
static int ws_code(unsigned code) {
    return (code>=1000 && code<=1014 && code!=1004 && code!=1005 && code!=1006) ||
           (code>=3000 && code<=4999);
}
int32_t moraine_net_ws_close(int32_t t,int32_t code,uint64_t until) {
    struct packet *p=packet_for(t);
    if(!p || !net_lookup(t,NET_STREAM) || !ws_code((unsigned)code))return NET_INVALID;
    if(p->ws_state)return -5;
    const unsigned char frame[4]={136,2,(unsigned char)(code>>8),(unsigned char)code};
    p->ws_state=1;
    return net_write(t,frame,sizeof frame,until);
}
static int32_t ws_receive_message(int32_t t,uint64_t until,int mixed) {
    if (!net_lookup(t,NET_STREAM)) return NET_INVALID;
    struct packet *p=packet_for(t);
    p->size=0;
    if(p->ws_state==2)return -5;
    uint32_t used=0;
    int fragmented=0,message=0;
    for (int frames=0;frames<64;frames++) {
        uint64_t first=moraine_net_read_byte(t,until);
        if(first==258)return NET_TIMEOUT;
        if (first>255 || (first&112)) return NET_INVALID;
        int final=(first&128)!=0, op=(int)(first&15);
        int control=op>=8;
        if(control) {
            if(!final || op>10)return NET_INVALID;
        } else if(fragmented) {
            if(op!=0)return NET_INVALID;
        } else {
            if(op!=2 && !(mixed && op==1))return NET_INVALID;
            message=op;
        }
        uint64_t header=moraine_net_read_byte(t,until);
        if(header==258)return NET_TIMEOUT;
        if (header<128 || header>254) return NET_INVALID;
        uint32_t n=(uint32_t)header-128;
        if (n==126) {
            if (control) return NET_INVALID;
            uint64_t hi=moraine_net_read_byte(t,until);
            uint64_t lo=moraine_net_read_byte(t,until);
            if(hi==258 || lo==258)return NET_TIMEOUT;
            if (hi>255 || lo>255) return NET_IO;
            n=(uint32_t)(hi*256+lo);
            if (n<126) return NET_INVALID;
        }
        if (!control && n>PACKET_LIMIT-used) return NET_LIMIT;
        unsigned char mask[4],reply[127]={138,(unsigned char)n};
        unsigned char *out=control ? reply+2 : p->data+used;
        for (uint32_t i=0;i<n+4;i++) {
            uint64_t b=moraine_net_read_byte(t,until);
            if(b==258)return NET_TIMEOUT;
            if (b>255) return NET_IO;
            if (i<4) mask[i]=(unsigned char)b;
            else out[i-4]=(unsigned char)b^mask[i%4];
        }
        if (op==8) {
            if (n==1) return NET_INVALID;
            if(n>=2) {
                unsigned code=out[0]*256u+out[1];
                if(!ws_code(code) || !ws_utf8(out+2,n-2))return NET_INVALID;
            }
            int respond=p->ws_state==0;
            p->ws_state=2;
            reply[0]=136;
            int status=respond?net_write(t,reply,n+2,until):0;
            return status?status:-5;
        }
        if (control) {
            if (op==9 && net_write(t,reply,n+2,until)) return NET_IO;
            continue;
        }
        if(p->ws_state)return NET_INVALID;
        used+=n;
        if(final) {
            if(message==1 && !ws_utf8(p->data,used))return NET_INVALID;
            p->size=used;
            return mixed?message:(int32_t)used;
        }
        fragmented=1;
    }
    return NET_LIMIT;
}
int32_t moraine_net_ws_receive(int32_t t,uint64_t until) {return ws_receive_message(t,until,0);}
int32_t moraine_net_ws_message(int32_t t,uint64_t until) {return ws_receive_message(t,until,1);}
int32_t moraine_net_packet_size(int32_t t) {
    struct packet *p=packet_for(t);
    return p?(int32_t)p->size:NET_INVALID;
}
int32_t moraine_net_ws_write(int32_t t,int32_t kind,uint64_t until) {
    struct packet *p=packet_for(t);
    if (!p || !net_lookup(t,NET_STREAM)) return NET_INVALID;
    if(p->ws_state)return -5;
    if(kind!=1 && kind!=2)return NET_INVALID;
    if(kind==1 && !ws_utf8(p->data,p->size))return NET_INVALID;
    unsigned char frame[PACKET_LIMIT+4]={(unsigned char)(128+kind),(unsigned char)p->size};
    uint32_t prefix=2;
    if (p->size>125) {
        frame[1]=126;frame[2]=(unsigned char)(p->size>>8);frame[3]=(unsigned char)p->size;
        prefix=4;
    }
    memcpy(frame+prefix,p->data,p->size);
    return net_write(t,frame,p->size+prefix,until);
}

/* A record is a two-byte network-order size followed by that many bytes.
   Consume the stream's existing read-ahead before touching the socket. */
static int32_t stream_exact(int32_t t,unsigned char *out,size_t n,uint64_t until) {
    struct net_slot *s=net_lookup(t,NET_STREAM);
    if(!s)return NET_INVALID;
    while(n) {
        int status=remaining_ms(until);
        if(status<0)return status;
        if(s->position<s->length) {
            size_t copy=s->length-s->position;
            if(copy>n)copy=n;
            memcpy(out,s->input+s->position,copy);
            s->position+=copy;out+=copy;n-=copy;
            continue;
        }
        status=wait_socket(s->fd,POLLIN,until);
        if(status<0)return status;
        s->touched=1;
        ssize_t got=recv(s->fd,out,n,0);
        if(got<0 && (errno==EINTR || errno==EAGAIN || errno==EWOULDBLOCK))continue;
        if(got<=0)return NET_IO;
        out+=got;n-=(size_t)got;
    }
    return 0;
}
int32_t moraine_net_receive_record(int32_t t,uint64_t until) {
    struct packet *p=packet_for(t);
    if(!p || !net_lookup(t,NET_STREAM))return NET_INVALID;
    p->size=0;
    unsigned char header[2];
    int status=stream_exact(t,header,2,until);
    if(status)return status;
    uint32_t n=header[0]*256u+header[1];
    if(n>PACKET_LIMIT)return NET_LIMIT;
    status=stream_exact(t,p->data,n,until);
    if(status)return status;
    p->size=n;
    return (int32_t)n;
}
int32_t moraine_net_send_record(int32_t t,uint64_t until) {
    struct packet *p=packet_for(t);
    if(!p || !net_lookup(t,NET_STREAM))return NET_INVALID;
    unsigned char frame[PACKET_LIMIT+2]={(unsigned char)(p->size>>8),(unsigned char)p->size};
    memcpy(frame+2,p->data,p->size);
    return net_write(t,frame,p->size+2,until);
}

int32_t moraine_net_ws_send(int32_t t,uint64_t until) {return moraine_net_ws_write(t,2,until);}

/* A file uses a uint32 big-endian byte count, raw contents and a final
   commit byte. Destination names come exclusively from local arguments. */
int32_t moraine_fs_receive_file(int32_t t,int32_t dir,int32_t index,uint64_t until) {
    unsigned char header[4],buf[16384];
    int status=stream_exact(t,header,sizeof header,until);
    if(status)return status;
    uint32_t n=0;
    for(unsigned i=0;i<4;i++)n=n*256u+header[i];
    if(n>ATOMIC_MAX)return NET_LIMIT;
    int32_t txn=moraine_fs_atomic_begin(dir,index);
    if(txn<0)return NET_IO;
    struct atomic_slot *a=atomic_lookup(txn);
    while(a->count<n) {
        size_t chunk=n-a->count;
        if(chunk>sizeof buf)chunk=sizeof buf;
        status=stream_exact(t,buf,chunk,until);
        if(status)goto fail;
        for(size_t off=0;off<chunk;) {
            ssize_t wrote=write(a->fd,buf+off,chunk-off);
            if(wrote<0 && errno==EINTR)continue;
            if(wrote<=0){status=NET_IO;goto fail;}
            off+=(size_t)wrote;
        }
        a->count+=chunk;
    }
    status=stream_exact(t,buf,1,until);
    if(status)goto fail;
    if(buf[0]!=1){status=NET_INVALID;goto fail;}
    status=moraine_fs_atomic_commit(txn);
    return status<0?NET_IO:status;
fail:
    moraine_fs_atomic_abort(txn);
    return status;
}

int32_t moraine_fs_send_file(int32_t t,int32_t dir,int32_t index,uint64_t until) {
    struct directory_slot *d=directory(dir);
    const char *src=fs_leaf(index);
    if(!d || !src || !net_lookup(t,NET_STREAM))return NET_INVALID;
    int parent=dirfd(d->dir);
    struct stat st,opened;
    if(fstatat(parent,src,&st,AT_SYMLINK_NOFOLLOW) || !S_ISREG(st.st_mode))return NET_INVALID;
    if(st.st_size<0 || st.st_size>ATOMIC_MAX)return NET_LIMIT;
    int fd=openat(parent,src,O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    if(fd<0)return NET_IO;
    int status=NET_IO;
    if(fstat(fd,&opened) || !same_version(&st,&opened))goto done;
    uint32_t n=(uint32_t)st.st_size;
    unsigned char header[4]={(unsigned char)(n>>24),(unsigned char)(n>>16),
                             (unsigned char)(n>>8),(unsigned char)n};
    unsigned char buf[16384];
    status=net_write(t,header,4,until);
    while(!status && n) {
        ssize_t got=read(fd,buf,n<sizeof buf?n:sizeof buf);
        if(got<0 && errno==EINTR)continue;
        if(got<=0){status=NET_IO;break;}
        status=net_write(t,buf,(size_t)got,until);
        n-=(uint32_t)got;
    }
    if(!status && (fstat(fd,&opened) || !same_version(&st,&opened)))status=NET_IO;
done:
    if(close(fd) && !status)status=NET_IO;
    const unsigned char complete=1;
    return status?status:net_write(t,&complete,1,until);
}
