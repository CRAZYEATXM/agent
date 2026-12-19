import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from temperature import c_to_f, f_to_c


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_c_to_f_1(self):
        with self.assertRaises(ValueError):
            c_to_f(-459.67)

    def test_c_to_f_2(self):
        self.assertAlmostEqual(c_to_f(0), 32.0)

    def test_c_to_f_3(self):
        self.assertAlmostEqual(c_to_f(100), 212.0)

    def test_c_to_f_4(self):
        self.assertEqual((c_to_f(-273.15), True)[1], True)

    def test_c_to_f_5(self):
        with self.assertRaises(ValueError):
            c_to_f(-459.66)

    def test_c_to_f_6(self):
        with self.assertRaises(ValueError):
            c_to_f(-459.68)

    def test_c_to_f_7(self):
        self.assertAlmostEqual(c_to_f(-100), -148.0)

    def test_f_to_c_8(self):
        self.assertAlmostEqual(f_to_c(32), 0.0)

    def test_f_to_c_9(self):
        self.assertAlmostEqual(f_to_c(212), 100.0)

    def test_f_to_c_10(self):
        self.assertEqual((f_to_c(-459.67), True)[1], True)

    def test_f_to_c_11(self):
        f = 0
        self.assertAlmostEqual(f_to_c(f), -17.77777777777778)

    def test_f_to_c_12(self):
        f = 98.6
        self.assertAlmostEqual(f_to_c(f), 37.0)


if __name__ == '__main__':
    unittest.main()
