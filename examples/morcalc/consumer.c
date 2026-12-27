#include "morcalc.h"
#include <stdint.h>
#include <stdio.h>

int main(void) {
    if (morcalc_abi_version() != 1) return 1;
    printf("square(42)=%lld\n", (long long)morcalc_square(42));
    printf("square(65535)=%lld\n", (long long)morcalc_square(65535));
    printf("square(65536)=%lld\n", (long long)morcalc_square(65536));
    return morcalc_square(42) == 1764 && morcalc_square(65535) == 4294836225LL
        && morcalc_square(65536) == -1 ? 0 : 2;
}
