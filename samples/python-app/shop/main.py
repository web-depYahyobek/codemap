import sys

from shop.models import DigitalProduct, Product
from shop.services.cart import Cart
from shop.utils import currency


def build_cart():
    cart = Cart()
    cart.add(Product(1, "Book", 12.5))
    cart.add(DigitalProduct(2, "E-book", 7.0))
    return cart


def main(argv=None):
    cart = build_cart()
    print(f"Total: {cart.total()} {currency()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
