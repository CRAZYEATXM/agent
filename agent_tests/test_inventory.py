import unittest
from inventory import Inventory
from inventory import *  # noqa: F401,F403


class TestGenerated(unittest.TestCase):
    def test_Inventory_1(self):
        i = Inventory()
        i.add('apple', 5)
        self.assertEqual(i.count('apple'), 5)

    def test_Inventory_2(self):
        i = Inventory()
        i.add('apple', 5)
        i.count('apple')
        with self.assertRaises(ValueError):
            i.remove('apple', 0)

    def test_Inventory_3(self):
        i = Inventory()
        i.add('apple', 5)
        i.count('apple')
        with self.assertRaises(ValueError):
            i.remove('banana', 1)

    def test_Inventory_4(self):
        i = Inventory()
        i.add('apple', 5)
        i.count('apple')
        i.remove('apple', 3)
        self.assertEqual(i.count('apple'), 2)

    def test_Inventory_5(self):
        i = Inventory()
        i.add('apple', 5)
        i.count('apple')
        i.remove('apple', 3)
        i.count('apple')
        with self.assertRaises(ValueError):
            i.remove('apple', 3)

    def test_Inventory_6(self):
        i = Inventory()
        i.add('apple', 5)
        i.count('apple')
        with self.assertRaises(ValueError):
            i.remove('apple', 6)

    def test_Inventory_7(self):
        i = Inventory()
        i.add('apple', 5)
        i.count('apple')
        i.remove('apple', 2)
        self.assertEqual(i.count('apple'), 3)

    def test_Inventory_8(self):
        i = Inventory()
        i.add('apple', 5)
        i.count('apple')
        i.remove('apple', 5)
        self.assertEqual(i.count('apple'), 0)

    def test_Inventory_9(self):
        i = Inventory()
        i.add('apple', 5)
        i.count('apple')
        i.remove('apple', 5)
        with self.assertRaises(ValueError):
            i.remove('apple', 1)

    def test_Inventory_10(self):
        i = Inventory()
        i.add('apple', 5)
        i.count('apple')
        with self.assertRaises(ValueError):
            i.remove('apple', -1)

    def test_Inventory_11(self):
        i = Inventory()
        i.add('apple', 5)
        i.count('apple')
        i.remove('apple', 4)
        self.assertEqual(i.count('apple'), 1)

    def test_Inventory_12(self):
        i = Inventory()
        i.add('apple', 5)
        i.count('apple')
        i.remove('apple', 1)
        self.assertEqual(i.count('apple'), 4)


if __name__ == '__main__':
    unittest.main()
