#include <stdio.h>
#include "util.h"

int main(void) {
    struct counter c = {0};
    counter_inc(&c);
    printf("%d\n", add(c.value, 2));
    return 0;
}
