#include <inttypes.h>
#include <stdio.h>
extern uint32_t packet_demo(void);
extern uint32_t malformed_demo(void);
int main(void) {
    uint32_t result = packet_demo(), malformed = malformed_demo();
    printf("items=%" PRIu32 " total=%" PRIu32 " malformed=%s\n",
           result / 100, result % 100, malformed ? "accepted" : "rejected");
    return result != 318 || malformed != 0;
}
