import unittest
from inventory import Inventory
from inventory import *  # noqa: F401,F403


class TestGenerated(unittest.TestCase):
    def test_Inventory_1(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        self.assertEqual(inventory.count('apple'), 10)

    def test_Inventory_2(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        with self.assertRaises(ValueError):
            inventory.remove('apple', 0)

    def test_Inventory_3(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        with self.assertRaises(ValueError):
            inventory.remove('banana', 5)

    def test_Inventory_4(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        inventory.remove('apple', 5)
        self.assertEqual(inventory.count('apple'), 5)

    def test_Inventory_5(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        inventory.remove('apple', 5)
        inventory.count('apple')
        with self.assertRaises(ValueError):
            inventory.remove('apple', 10)

    def test_Inventory_6(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        with self.assertRaises(ValueError):
            inventory.remove('apple', -1)

    def test_Inventory_7(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        with self.assertRaises(ValueError):
            inventory.remove('apple', 15)

    def test_Inventory_8(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        inventory.remove('apple', 10)
        self.assertEqual(inventory.count('apple'), 0)

    def test_Inventory_9(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        inventory.remove('apple', 10)
        inventory.count('apple')
        with self.assertRaises(ValueError):
            inventory.remove('apple', 1)

    def test_Inventory_10(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        inventory.remove('apple', 10)
        inventory.count('apple')
        with self.assertRaises(ValueError):
            inventory.remove('apple', -1)

    def test_Inventory_11(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        inventory.remove('apple', 10)
        inventory.count('apple')
        with self.assertRaises(ValueError):
            inventory.remove('apple', 15)


if __name__ == '__main__':
    unittest.main()
