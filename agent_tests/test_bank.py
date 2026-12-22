import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from bank import BankAccount


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_BankAccount_1(self):
        b = BankAccount('John')
        self.assertEqual(b.get_balance(), 0)

    def test_BankAccount_2(self):
        b = BankAccount('John')
        b.get_balance()
        with self.assertRaises(ValueError):
            b.deposit(-10)

    def test_BankAccount_3(self):
        b = BankAccount('John')
        b.get_balance()
        with self.assertRaises(ValueError):
            b.withdraw(-10)

    def test_BankAccount_4(self):
        b = BankAccount('John')
        b.get_balance()
        with self.assertRaises(ValueError):
            b.withdraw(10)

    def test_BankAccount_5(self):
        b = BankAccount('John')
        b.get_balance()
        b.deposit(100)
        self.assertEqual(b.get_balance(), 100)

    def test_BankAccount_6(self):
        b = BankAccount('John')
        b.get_balance()
        b.deposit(100)
        b.get_balance()
        with self.assertRaises(ValueError):
            b.withdraw(110)

    def test_BankAccount_7(self):
        b = BankAccount('John')
        b.get_balance()
        with self.assertRaises(ValueError):
            b.deposit(0)

    def test_BankAccount_8(self):
        b = BankAccount('John')
        b.get_balance()
        with self.assertRaises(ValueError):
            b.withdraw(0)

    def test_BankAccount_9(self):
        b = BankAccount('John')
        b.get_balance()
        b.deposit(100)
        b.get_balance()
        with self.assertRaises(ValueError):
            b.withdraw(150)


if __name__ == '__main__':
    unittest.main()
