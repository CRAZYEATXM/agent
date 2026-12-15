class Inventory:
    def __init__(self):
        self.items = {}

    def add(self, name, qty):
        if qty <= 0:
            raise ValueError("qty must be positive")
        self.items[name] = self.items.get(name, 0) + qty

    def count(self, name):
        return self.items.get(name, 0)

    def remove(self, name, qty):
        if qty <= 0:
            raise ValueError("qty must be positive")
        if name not in self.items or self.items[name] < qty:
            raise ValueError("not enough items in inventory")
        self.items[name] -= qty
