#include "util.h"

int add(int a, int b) {
    return a + b;
}

void counter_inc(struct counter *c) {
    c->value = add(c->value, 1);
}
