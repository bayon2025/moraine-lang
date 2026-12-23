#include <stdio.h>
#include "report.h"

static FILE *active;
static int opens, closes, reads, duplicate_close;

void *fixture_open(int mode) {
    if (mode == 2 || active) return NULL;
    active = tmpfile();
    if (!active) return NULL;
    if (mode != 3 && fputc(40, active) < 0) {
        fclose(active);
        active = NULL;
        return NULL;
    }
    rewind(active);
    ++opens;
    return active;
}

int fixture_read(void *file) {
    ++reads;
    return file == active ? fgetc(file) : -1;
}

void fixture_close(void *file) {
    if (!active || file != active) { ++duplicate_close; return; }
    FILE *closing = active;
    active = NULL;
    if (fclose(closing) == 0) ++closes;
}

int main(void) {
    int normal = moraine_report(0);
    int early = moraine_report(1);
    int no_file = moraine_report(2);
    int empty = moraine_report(3);
    printf("normal=%d early=%d open_failed=%d empty=%d opens=%d closes=%d reads=%d duplicate=%d\n",
           normal, early, no_file, empty, opens, closes, reads, duplicate_close);
    return normal != 42 || early != -2 || no_file != -1 || empty != -3 ||
           opens != 3 || closes != 3 || reads != 2 || duplicate_close != 0 || active != NULL;
}
