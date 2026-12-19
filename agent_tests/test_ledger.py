import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from ledger import Ledger


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_Ledger_1(self):
        ledger = Ledger('test.json')
        self.assertAlmostEqual(ledger.balance(), 0.0)

    def test_Ledger_2(self):
        ledger = Ledger('test.json')
        ledger.add('Salary', 1000.0)
        ledger.add('Expenses', -200.0)
        self.assertAlmostEqual(ledger.balance(), 800.0)

    def test_Ledger_3(self):
        ledger = Ledger('test.json')
        ledger.balance()
        ledger = Ledger('test.json')
        ledger.add('Salary', 1000.0)
        ledger.add('Expenses', -200.0)
        ledger.balance()
        with self.assertRaises(ValueError):
            ledger.remove(1)

    def test_Ledger_4(self):
        ledger = Ledger('test.json')
        ledger.add('Salary', 1000.0)
        ledger.remove(1)
        self.assertAlmostEqual(ledger.balance(), 0.0)


if __name__ == '__main__':
    unittest.main()
