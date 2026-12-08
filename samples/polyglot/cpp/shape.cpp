#include "shape.hpp"

namespace geo {

std::string Shape::name() const { return "shape"; }

Circle::Circle(double r) : radius_(r) {}

double Circle::area() const { return 3.14159 * radius_ * radius_; }

}  // namespace geo
