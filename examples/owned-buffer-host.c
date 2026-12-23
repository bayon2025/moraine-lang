#include <stdio.h>
#include "owned-buffer.h"

int main(void) {
    int normal = moraine_buffer_demo(4, 0);
    int early = moraine_buffer_demo(4, 1);
    int zero = moraine_buffer_demo(0, 0);
    int too_large = moraine_buffer_demo(1048577, 0);
    printf("write_move=%d early=%d zero=%d too_large=%d\n",
           normal, early, zero, too_large);
    return normal != 7 || early != -2 || zero != -1 || too_large != -1;
}
