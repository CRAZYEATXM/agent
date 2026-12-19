class Product:
    def __init__(self, sku, name, price):
        if price < 0:
            raise ValueError("price must be >= 0")
        self.sku = sku
        self.name = name
        self.price = price


class Catalog:
    def __init__(self):
        self._items = {}

    def add(self, product):
        if product.sku in self._items:
            raise ValueError("duplicate sku")
        self._items[product.sku] = product

    def get(self, sku):
        if sku not in self._items:
            raise KeyError(sku)
        return self._items[sku]

    def skus(self):
        return sorted(self._items)


class Order:
    def __init__(self, catalog):
        self.catalog = catalog
        self.lines = {}

    def add_item(self, sku, qty=1):
        if qty <= 0:
            raise ValueError("qty must be positive")
        self.catalog.get(sku)
        self.lines[sku] = self.lines.get(sku, 0) + qty

    def remove_item(self, sku):
        if sku not in self.lines:
            raise KeyError(sku)
        del self.lines[sku]

    def subtotal(self):
        return round(sum(self.catalog.get(s).price * q for s, q in self.lines.items()), 2)

    def total(self):
        return self.subtotal()

    def summary(self):
        rows = []
        for sku in sorted(self.lines):
            p = self.catalog.get(sku)
            rows.append(f"{p.name} x{self.lines[sku]} = {round(p.price * self.lines[sku], 2)}")
        rows.append(f"total = {self.total()}")
        return "\n".join(rows)
