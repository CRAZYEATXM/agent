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
        inventory.remove('apple', 5)
        self.assertEqual(inventory.count('apple'), 5)

    def test_Inventory_4(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        inventory.remove('apple', 5)
        inventory.count('apple')
        with self.assertRaises(ValueError):
            inventory.remove('apple', 10)

    def test_Inventory_5(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        inventory.remove('apple', 5)
        inventory.count('apple')
        with self.assertRaises(ValueError):
            inventory.remove('banana', 1)

    def test_Inventory_6(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        with self.assertRaises(ValueError):
            inventory.remove('apple', 11)

    def test_Inventory_7(self):
        inventory = Inventory()
        inventory.add('apple', 10)
        inventory.count('apple')
        with self.assertRaises(ValueError):
            inventory.remove('apple', -1)


if __name__ == '__main__':
    unittest.main()
