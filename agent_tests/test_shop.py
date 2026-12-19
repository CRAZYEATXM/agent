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

    def test_Cart_5(self):
        c = Cart()
        self.assertEqual(c.total(), 0)

    def test_Cart_6(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        self.assertAlmostEqual(c.total(), 1.5)

    def test_Cart_7(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        self.assertAlmostEqual(c.total(), 2.0)

    def test_Cart_8(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        with self.assertRaises(ValueError):
            c.remove(Item('banana', 0.5))

    def test_Cart_9(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.remove(Item('apple', 1.5))
        self.assertEqual(c.total(), 0)

    def test_Cart_10(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('apple', 1.5))
        self.assertAlmostEqual(c.total(), 3.0)

    def test_Cart_11(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        c.remove(Item('apple', 1.5))
        self.assertAlmostEqual(c.total(), 0.5)

    def test_Cart_12(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        c.remove(Item('banana', 0.5))
        self.assertAlmostEqual(c.total(), 1.5)

    def test_Cart_13(self):
        c = Cart()
        c.add(Item('apple', 1.5))
        c.add(Item('banana', 0.5))
        c.remove(Item('apple', 1.5))
        c.remove(Item('banana', 0.5))
        self.assertEqual(c.total(), 0)

    def test_Order_14(self):
        cart = Cart()
        order = Order(cart)
        with self.assertRaises(ValueError):
            order.checkout()

    def test_Order_15(self):
        item = Item('apple', 1.5)
        cart = Cart()
        cart.add(item)
        order = Order(cart)
        self.assertAlmostEqual(order.checkout(), 1.5)

    def test_Order_16(self):
        item = Item('apple', 1.5)
        cart = Cart()
        cart.add(item)
        cart.add(item)
        order = Order(cart)
        self.assertAlmostEqual(order.checkout(), 3.0)

    def test_Order_17(self):
        cart = Cart()
        item1 = Item('apple', 1.5)
        item2 = Item('banana', 0.5)
        cart.add(item1)
        cart.add(item2)
        order = Order(cart)
        self.assertAlmostEqual(order.checkout(), 2.0)

    def test_Order_18(self):
        cart = Cart()
        item = Item('apple', 1.5)
        cart.add(item)
        cart.remove(item)
        with self.assertRaises(ValueError):
            cart.remove(item)

    def test_Order_19(self):
        cart = Cart()
        item = Item('apple', 1.5)
        cart.add(item)
        cart.remove(item)
        order = Order(cart)
        with self.assertRaises(ValueError):
            order.checkout()


if __name__ == '__main__':
    unittest.main()
