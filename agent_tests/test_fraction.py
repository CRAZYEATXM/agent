import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from fraction import Fraction


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_Fraction_1(self):
        with self.assertRaises(ZeroDivisionError):
            Fraction(1, 0)

    def test_Fraction_2(self):
        f1 = Fraction(4, 8)
        self.assertEqual(str(f1), '1/2')

    def test_Fraction_3(self):
        f1 = Fraction(1, 2)
        f2 = Fraction(1, 3)
        f3 = f1 + f2
        self.assertEqual(str(f3), '5/6')

    def test_Fraction_4(self):
        f1 = Fraction(1, 2)
        self.assertEqual(str(f1), '1/2')

    def test_Fraction_5(self):
        f5 = Fraction(1, 2)
        f6 = Fraction(1, 3)
        self.assertEqual(f5 == f6, False)

    def test_Fraction_6(self):
        f1 = Fraction(2, 4)
        self.assertEqual(str(f1), '1/2')

    def test_Fraction_7(self):
        f1 = Fraction(3, 6)
        self.assertEqual(str(f1), '1/2')

    def test_Fraction_8(self):
        f1 = Fraction(0, 1)
        self.assertEqual(str(f1), '0/1')

    def test_Fraction_9(self):
        f1 = Fraction(-2, 4)
        self.assertEqual(str(f1), '-1/2')

    def test_Fraction_10(self):
        f1 = Fraction(1, -2)
        self.assertEqual(str(f1), '-1/2')


if __name__ == '__main__':
    unittest.main()
