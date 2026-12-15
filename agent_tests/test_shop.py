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
        item2 = Item('apple', 2.5)
        self.assertEqual(item1 == item2, False)

    def test_Item_7(self):
        item1 = Item('apple', 1.5)
        item2 = Item('Apple', 1.5)
        self.assertEqual(item1 == item2, False)

    def test_Item_8(self):
        item1 = Item('apple', 1.5)
        item2 = Item('apple', 1.5)
        item2.price = 2.5
        self.assertEqual(item1 == item2, False)

    def test_Item_9(self):
        item1 = Item('apple', 1.5)
        item2 = Item('banana', 1.5)
        item2.price = 1.5
        self.assertEqual(item1 == item2, False)

    def test_Item_10(self):
        item1 = Item('apple', 1.5)
        item2 = Item('Apple', 1.5)
        item2.price = 1.5
        self.assertEqual(item1 == item2, False)

    def test_Item_11(self):
        item1 = Item('apple', 1.5)
        item2 = Item('apple', 1.5)
        item2.name = 'banana'
        self.assertEqual(item1 == item2, False)

    def test_Cart_12(self):
        c = Cart()
        self.assertEqual(c.total(), 0)

    def test_Cart_13(self):
        c = Cart()
        c.total()
        item = Item('apple', 1.5)
        c.add(item)
        self.assertAlmostEqual(c.total(), 1.5)

    def test_Cart_14(self):
        c = Cart()
        c.total()
        item = Item('apple', 1.5)
        c.add(item)
        c.total()
        item = Item('banana', 0.75)
        c.add(item)
        self.assertAlmostEqual(c.total(), 2.25)

    def test_Cart_15(self):
        c = Cart()
        c.total()
        item = Item('apple', 1.5)
        c.add(item)
        c.total()
        item = Item('banana', 0.75)
        c.add(item)
        c.total()
        with self.assertRaises(ValueError):
            c.remove(Item('orange', 0.5))

    def test_Cart_16(self):
        c = Cart()
        item = Item('apple', 100)
        c.add(item)
        self.assertEqual(c.total(), 100)

    def test_Cart_17(self):
        c = Cart()
        item = Item('apple', 1.5)
        c.add(item)
        c.add(item)
        self.assertAlmostEqual(c.total(), 3.0)

    def test_Cart_18(self):
        c = Cart()
        item = Item('apple', 1.5)
        c.add(item)
        c.remove(item)
        self.assertEqual(c.total(), 0)

    def test_Cart_19(self):
        c = Cart()
        item = Item('apple', 1.5)
        c.add(item)
        c.remove(item)
        with self.assertRaises(ValueError):
            c.remove(item)

    def test_Cart_20(self):
        c = Cart()
        item = Item('apple', 0)
        c.add(item)
        self.assertEqual(c.total(), 0)

    def test_Cart_21(self):
        c = Cart()
        item1 = Item('apple', 1.5)
        item2 = Item('apple', 1.5)
        c.add(item1)
        c.add(item2)
        self.assertAlmostEqual(c.total(), 3.0)

    def test_Cart_22(self):
        c = Cart()
        item1 = Item('apple', 1.5)
        item2 = Item('apple', 1.5)
        c.add(item1)
        c.add(item2)
        c.remove(item1)
        self.assertAlmostEqual(c.total(), 1.5)

    def test_Cart_23(self):
        c = Cart()
        item1 = Item('apple', 1.5)
        item2 = Item('apple', 1.5)
        c.add(item1)
        c.add(item2)
        c.remove(item2)
        self.assertAlmostEqual(c.total(), 1.5)

    def test_Cart_24(self):
        c = Cart()
        item1 = Item('apple', 1.5)
        item2 = Item('apple', 1.5)
        c.add(item1)
        c.add(item2)
        c.remove(item1)
        c.remove(item2)
        self.assertEqual(c.total(), 0)

    def test_Order_25(self):
        cart = Cart()
        order = Order(cart)
        with self.assertRaises(ValueError):
            order.checkout()

    def test_Order_26(self):
        item = Item('apple', 1.5)
        cart = Cart()
        cart.add(item)
        order = Order(cart)
        self.assertAlmostEqual(order.checkout(), 1.5)

    def test_Order_27(self):
        item1 = Item('apple', 1.5)
        item2 = Item('banana', 0.5)
        cart = Cart()
        cart.add(item1)
        cart.add(item2)
        order = Order(cart)
        self.assertAlmostEqual(order.checkout(), 2.0)

    def test_Order_28(self):
        item = Item('apple', 1.5)
        cart = Cart()
        cart.add(item)
        cart.remove(item)
        order = Order(cart)
        with self.assertRaises(ValueError):
            order.checkout()

    def test_Order_29(self):
        item = Item('apple', 1.5)
        cart = Cart()
        cart.add(item)
        cart.add(item)
        order = Order(cart)
        self.assertAlmostEqual(order.checkout(), 3.0)

    def test_Order_30(self):
        item = Item('apple!', 1.5)
        cart = Cart()
        cart.add(item)
        order = Order(cart)
        self.assertAlmostEqual(order.checkout(), 1.5)

    def test_Order_31(self):
        item = Item(' apple ', 1.5)
        cart = Cart()
        cart.add(item)
        order = Order(cart)
        self.assertAlmostEqual(order.checkout(), 1.5)


if __name__ == '__main__':
    unittest.main()
