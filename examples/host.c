#include <stdio.h>
extern int moraine_score(int);
int c_scale(int value) { return value * 3; }
int main(void) {
    int result = moraine_score(5);
    printf("%d\n", result);
    return result != 22;
}
