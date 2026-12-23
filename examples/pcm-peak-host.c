#include <inttypes.h>
#include <stdio.h>
#include "pcm-peak.h"

int main(void) {
    int16_t samples[] = {0, 800, -2400, 1500};
    int16_t edge[] = {-32768};
    int32_t peak = moraine_pcm_peak(samples, 4);
    int32_t edge_peak = moraine_pcm_peak(edge, 1);
    int32_t empty = moraine_pcm_peak(NULL, 0);
    int32_t invalid = moraine_pcm_peak(NULL, 1);
    printf("peak=%" PRId32 " edge=%" PRId32 " empty=%" PRId32 " invalid=%" PRId32 "\n",
           peak, edge_peak, empty, invalid);
    return peak != 2400 || edge_peak != 32768 || empty != 0 || invalid != -1;
}
