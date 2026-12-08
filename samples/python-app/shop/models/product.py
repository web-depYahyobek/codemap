from .base import Model


class Product(Model):
    def __init__(self, ident, name, price):
        super().__init__(ident)
        self.name = name
        self.price = price

    def to_dict(self):
        data = super().to_dict()
        data.update(name=self.name, price=self.price)
        return data


class DigitalProduct(Product):
    def download_url(self):
        return f"/downloads/{self.ident}"
