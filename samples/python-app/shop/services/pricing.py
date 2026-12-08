from shop.config import settings

from .cart import Cart  # intentional import cycle: cart -> pricing -> cart


def total_price(cart: Cart) -> float:
    subtotal = sum(item.price for item in cart.items)
    return round(subtotal * (1 + settings["tax_rate"]), 2)
