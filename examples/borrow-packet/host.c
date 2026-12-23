#include <stdio.h>
#include "borrow-packet.h"
int main(void) {
    int good = moraine_packet_demo(3, 0);
    int truncated = moraine_packet_demo(1, 0);
    int malformed = moraine_packet_demo(3, 1);
    int invalid_alloc = moraine_packet_demo(0, 0);
    printf("checksum=%d truncated=%d malformed=%d invalid_alloc=%d\n",
           good, truncated, malformed, invalid_alloc);
    return good != 32 || truncated != -2 || malformed != -2 || invalid_alloc != -1;
}
