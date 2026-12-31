#include <stdint.h>
extern int32_t clamp_level(int32_t);
int main(void) {
    return clamp_level(-1) != 0 || clamp_level(42) != 42 || clamp_level(101) != 100;
}
