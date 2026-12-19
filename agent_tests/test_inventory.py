import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from inventory import Inventory
from inventory import *  # noqa: F401,F403


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_Inventory_1(self):
        i = Inventory()
        i.add('apple', 10)
        self.assertEqual(i.count('apple'), 10)

    def test_Inventory_2(self):
        i = Inventory()
        i.add('apple', 10)
        i.count('apple')
        with self.assertRaises(ValueError):
            i.remove('apple', 0)

    def test_Inventory_3(self):
        i = Inventory()
        i.add('apple', 10)
        i.count('apple')
        i.remove('apple', 5)
        self.assertEqual(i.count('apple'), 5)

    def test_Inventory_4(self):
        i = Inventory()
        i.add('apple', 10)
        i.count('apple')
        i.remove('apple', 5)
        i.count('apple')
        with self.assertRaises(ValueError):
            i.remove('apple', 10)

    def test_Inventory_5(self):
        i = Inventory()
        i.add('apple', 10)
        i.count('apple')
        i.remove('apple', 5)
        i.count('apple')
        with self.assertRaises(ValueError):
            i.remove('banana', 1)

    def test_Inventory_6(self):
        i = Inventory()
        i.add('apple', 10)
        i.count('apple')
        i.remove('apple', 5)
        i.count('apple')
        with self.assertRaises(ValueError):
            i.remove('apple', 6)

    def test_Inventory_7(self):
        inventory = Inventory()
        inventory.add('apple', 5)
        inventory.remove('apple', 2)
        self.assertEqual(inventory.count('apple'), 3)

    def test_Inventory_8(self):
        inventory = Inventory()
        inventory.add('banana', 3)
        inventory.remove('banana', 3)
        self.assertEqual(inventory.count('banana'), 0)

    def test_Inventory_9(self):
        inventory = Inventory()
        inventory.add('orange', 10)
        inventory.remove('orange', 10)
        self.assertEqual(inventory.count('orange'), 0)

    def test_Inventory_10(self):
        inventory = Inventory()
        inventory.add('grape', 8)
        with self.assertRaises(ValueError):
            inventory.remove('grape', 0)

    def test_Inventory_11(self):
        inventory = Inventory()
        with self.assertRaises(ValueError):
            inventory.remove('grape', 10)

    def test_Inventory_12(self):
        inventory = Inventory()
        inventory.add('pear', 2)
        with self.assertRaises(ValueError):
            inventory.remove('pear', 3)

    def test_Inventory_13(self):
        inventory = Inventory()
        inventory.add('apple', 5)
        inventory.remove('apple', 3)
        self.assertEqual(inventory.count('apple'), 2)

    def test_Inventory_14(self):
        inventory = Inventory()
        inventory.add('apple', 5)
        inventory.remove('apple', 5)
        self.assertEqual(inventory.count('apple'), 0)

    def test_Inventory_15(self):
        inventory = Inventory()
        with self.assertRaises(ValueError):
            inventory.remove('banana', 1)


if __name__ == '__main__':
    unittest.main()
