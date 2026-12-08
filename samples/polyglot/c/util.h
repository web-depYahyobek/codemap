#ifndef UTIL_H
#define UTIL_H

struct counter {
    int value;
};

int add(int a, int b);
void counter_inc(struct counter *c);

#endif
