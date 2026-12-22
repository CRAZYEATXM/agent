class Item:
    def __init__(self, name, price):
        if not name:
            raise ValueError
        if price < 0:
            raise ValueError
        self.name = name
        self.price = price

    def __eq__(self, other):
        return self.name == other.name and self.price == other.price


class Cart:
    def __init__(self):
        self.items = []

    def add(self, item):
        self.items.append(item)

    def total(self):
        return sum(item.price for item in self.items)

    def remove(self, item):
        if item in self.items:
            self.items.remove(item)
        else:
            raise ValueError


class Order:
    def __init__(self, cart):
        if not isinstance(cart, Cart):
            raise TypeError
        self.cart = cart

    def checkout(self):
        if not self.cart.items:
            raise ValueError
        return self.cart.total()
