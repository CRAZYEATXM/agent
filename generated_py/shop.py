class Item:
    def __init__(self, name, price):
        if not isinstance(name, str) or name == '':
            raise ValueError("Name must be a non-empty string")
        if not isinstance(price, (int, float)) or price < 0:
            raise ValueError("Price must be a non-negative number")
        self.name = name
        self.price = price

    def __eq__(self, other):
        if isinstance(other, Item):
            return self.name == other.name and self.price == other.price
        return False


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
            raise ValueError("Item not found in cart")


class Order:
    def __init__(self, cart):
        self.cart = cart

    def checkout(self):
        if not self.cart.items:
            raise ValueError
        return self.cart.total()
