#include <iostream>
#include "shape.hpp"

int main() {
    geo::Circle c(2.0);
    std::cout << c.area() << std::endl;
    return 0;
}
