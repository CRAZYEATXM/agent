import unittest
from shop import Item, Cart, Order


class TestGenerated(unittest.TestCase):
    def test_Item_1(self):
        item = Item('apple', 1.5)
        self.assertEqual(item.name, 'apple')

    def test_Item_2(self):
        item = Item('apple', 1.5)
        self.assertAlmostEqual(item.price, 1.5)

    def test_Item_3(self):
        with self.assertRaises(ValueError):
            Item('', 1.5)

    def test_Item_4(self):
        with self.assertRaises(ValueError):
            Item('apple', -1.5)

    def test_Item_5(self):
        item1 = Item('apple', 1.5)
        item2 = Item('banana', 1.5)
        self.assertEqual(item1 == item2, False)

    def test_Item_6(self):
        item1 = Item('apple', 1.5)
        item2 = Item('apple', 2.0)
        self.assertEqual(item1 == item2, False)

    def test_Cart_7(self):
        c = Cart()
        self.assertEqual(c.total(), 0)

    def test_Cart_8(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        self.assertAlmostEqual(c.total(), 1.5)

    def test_Cart_9(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        self.assertAlmostEqual(c.total(), 2.0)

    def test_Cart_10(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.remove(Item('apple', 1.5))
        self.assertEqual(c.total(), 0)

    def test_Cart_11(self):
        c = Cart()
        with self.assertRaises(ValueError):
            c.remove(Item('apple', 1.5))

    def test_Cart_12(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('apple', 1.5))
        self.assertAlmostEqual(c.total(), 3.0)

    def test_Cart_13(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        c.remove(Item('banana', 0.5))
        self.assertAlmostEqual(c.total(), 1.5)

    def test_Cart_14(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        c.remove(Item('apple', 1.5))
        self.assertAlmostEqual(c.total(), 0.5)

    def test_Cart_15(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('apple', 1.5))
        c.remove(Item('apple', 1.5))
        c.remove(Item('apple', 1.5))
        with self.assertRaises(ValueError):
            c.remove(Item('apple', 1.5))

    def test_Order_16(self):
        cart = Cart()
        order = Order(cart)
        with self.assertRaises(ValueError):
            order.checkout()

    def test_Order_17(self):
        item = Item('apple', 1.5)
        cart = Cart()
        cart.add(item)
        order = Order(cart)
        self.assertAlmostEqual(order.total(), 1.5)

    def test_Order_18(self):
        item1 = Item('apple', 1.5)
        item2 = Item('banana', 0.75)
        cart = Cart()
        cart.add(item1)
        cart.add(item2)
        order = Order(cart)
        self.assertAlmostEqual(order.total(), 2.25)

    def test_Order_19(self):
        item = Item('apple', 0)
        cart = Cart()
        cart.add(item)
        order = Order(cart)
        self.assertEqual(order.total(), 0)


if __name__ == '__main__':
    unittest.main()
