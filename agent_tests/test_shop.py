import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from shop import Item, Cart, Order


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_Item_1(self):
        with self.assertRaises(ValueError):
            Item('', 10)

    def test_Item_2(self):
        with self.assertRaises(ValueError):
            Item('apple', -5)

    def test_Item_3(self):
        item1 = Item('apple', 10)
        self.assertEqual(item1.name, 'apple')

    def test_Item_4(self):
        item1 = Item('apple', 10)
        self.assertEqual(item1.price, 10)

    def test_Item_5(self):
        item2 = Item('banana', 0)
        self.assertEqual(item2.name, 'banana')

    def test_Item_6(self):
        item2 = Item('banana', 0)
        self.assertEqual(item2.price, 0)

    def test_Item_7(self):
        item5 = Item('apple', 10)
        item6 = Item('banana', 10)
        self.assertEqual(item5 == item6, False)

    def test_Cart_8(self):
        c = Cart()
        self.assertEqual(c.total(), 0)

    def test_Cart_9(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        self.assertAlmostEqual(c.total(), 2.0)

    def test_Cart_10(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        c.remove(Item('apple', 1.5))
        self.assertAlmostEqual(c.total(), 0.5)

    def test_Cart_11(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        with self.assertRaises(ValueError):
            c.remove(Item('banana', 0.5))

    def test_Cart_12(self):
        with self.assertRaises(ValueError):
            Item('apple', -1.5)

    def test_Cart_13(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        c.add(Item('banana', 0.5))
        self.assertAlmostEqual(c.total(), 2.5)

    def test_Cart_14(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        c.remove(Item('apple', 1.5))
        c.remove(Item('banana', 0.5))
        self.assertAlmostEqual(c.total(), 0.0)

    def test_Cart_15(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        c.add(Item('apple', 1.5))
        c.remove(Item('apple', 1.5))
        c.remove(Item('apple', 1.5))
        self.assertAlmostEqual(c.total(), 0.5)

    def test_Cart_16(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        c.add(Item('apple', 1.5))
        c.remove(Item('banana', 0.5))
        c.remove(Item('apple', 1.5))
        self.assertAlmostEqual(c.total(), 1.5)

    def test_Cart_17(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        c.add(Item('apple', 1.5))
        c.remove(Item('banana', 0.5))
        c.remove(Item('apple', 1.5))
        c.remove(Item('apple', 1.5))
        self.assertAlmostEqual(c.total(), 0.0)

    def test_Order_18(self):
        with self.assertRaises(TypeError):
            Order('not a cart')

    def test_Order_19(self):
        cart = Cart()
        with self.assertRaises(ValueError):
            Order(cart).checkout()

    def test_Order_20(self):
        item1 = Item('apple', 1.5)
        item2 = Item('banana', 0.5)
        cart = Cart()
        cart.add(item1)
        cart.add(item2)
        order = Order(cart)
        self.assertAlmostEqual(order.checkout(), 2.0)

    def test_Order_21(self):
        cart = Cart()
        item = Item('apple', 1.5)
        cart.add(item)
        cart.add(item)
        order = Order(cart)
        self.assertAlmostEqual(order.checkout(), 3.0)

    def test_Order_22(self):
        cart = Cart()
        item1 = Item('apple', 1.5)
        item2 = Item('banana', 0.5)
        cart.add(item1)
        cart.add(item2)
        cart.remove(item1)
        order = Order(cart)
        self.assertAlmostEqual(order.checkout(), 0.5)

    def test_Order_23(self):
        cart = Cart()
        item = Item('apple', 1.5)
        cart.add(item)
        order = Order(cart)
        cart.remove(item)
        with self.assertRaises(ValueError):
            order.checkout()


if __name__ == '__main__':
    unittest.main()
