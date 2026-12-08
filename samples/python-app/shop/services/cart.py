from ..models.product import Product
from . import pricing


class Cart:
    def __init__(self):
        self.items: list[Product] = []

    def add(self, product: Product):
        self.items.append(product)

    def total(self):
        return pricing.total_price(self)
