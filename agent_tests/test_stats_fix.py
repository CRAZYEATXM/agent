import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from stats_fix import average, maximum, total
from stats_fix import *  # noqa: F401,F403


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_average_1(self):
        nums = []
        self.assertEqual(average(nums), 0)

    def test_average_2(self):
        nums = [1, 2, 3, 4, 5]
        self.assertAlmostEqual(average(nums), 3.0)

    def test_average_3(self):
        nums = [10, 20, 30]
        self.assertAlmostEqual(average(nums), 20.0)

    def test_average_4(self):
        nums = [-5, -10, -15]
        self.assertAlmostEqual(average(nums), -10.0)

    def test_average_5(self):
        nums = [100, 200, 300, 400, 500]
        self.assertAlmostEqual(average(nums), 300.0)

    def test_average_6(self):
        nums = [0, 0, 0, 0, 0]
        self.assertAlmostEqual(average(nums), 0.0)

    def test_average_7(self):
        nums = [0, 1, 2, 3, 4, 5]
        self.assertAlmostEqual(average(nums), 2.5)

    def test_average_8(self):
        nums = [-1, 0, 1]
        self.assertAlmostEqual(average(nums), 0.0)

    def test_average_9(self):
        nums = [1000, 2000, 3000]
        self.assertAlmostEqual(average(nums), 2000.0)

    def test_average_10(self):
        nums = [-100, -200, -300]
        self.assertAlmostEqual(average(nums), -200.0)

    def test_average_11(self):
        nums = [1, 1, 1, 1, 1]
        self.assertAlmostEqual(average(nums), 1.0)

    def test_maximum_12(self):
        with self.assertRaises(ValueError):
            maximum([])

    def test_maximum_13(self):
        nums = [1, 2, 3, 4, 5]
        self.assertEqual(maximum(nums), 5)

    def test_maximum_14(self):
        nums = [-5, -2, -3, -1]
        self.assertEqual(maximum(nums), -1)

    def test_maximum_15(self):
        nums = [10]
        self.assertEqual(maximum(nums), 10)

    def test_maximum_16(self):
        nums = [1, 2, 2, 3, 4, 4, 5, 5]
        self.assertEqual(maximum(nums), 5)

    def test_maximum_17(self):
        nums = [0, -1, -2, -3, -4, -5]
        self.assertEqual(maximum(nums), 0)

    def test_maximum_18(self):
        nums = [100, 200, 300, 400, 500]
        self.assertEqual(maximum(nums), 500)

    def test_maximum_19(self):
        nums = [-10, -20, -30, -40, -50]
        self.assertEqual(maximum(nums), -10)

    def test_maximum_20(self):
        nums = []
        with self.assertRaises(ValueError):
            maximum(nums)

    def test_total_21(self):
        self.assertEqual(total([1, 2, 3]), 6)

    def test_total_22(self):
        self.assertEqual(total([]), 0)

    def test_total_23(self):
        nums = []
        self.assertEqual(total(nums), 0)

    def test_total_24(self):
        nums = [-1, -2, -3]
        self.assertEqual(total(nums), -6)

    def test_total_25(self):
        nums = [1000000, 2000000, 3000000]
        self.assertEqual(total(nums), 6000000)

    def test_total_26(self):
        nums = [1.5, 2.5, 3.5]
        self.assertAlmostEqual(total(nums), 7.5)

    def test_total_27(self):
        nums = [1, 2, 3, 4, 5]
        self.assertEqual(total(nums), 15)

    def test_total_28(self):
        nums = [0, 0, 0]
        self.assertEqual(total(nums), 0)

    def test_total_29(self):
        nums = [10, -5, 15]
        self.assertEqual(total(nums), 20)

    def test_total_30(self):
        nums = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
        self.assertEqual(total(nums), 5500)

    def test_total_31(self):
        nums = [1000000000, 2000000000, 3000000000]
        self.assertEqual(total(nums), 6000000000)

    def test_total_32(self):
        nums = [1.1, 2.2, 3.3, 4.4, 5.5]
        self.assertAlmostEqual(total(nums), 16.5)

    def test_total_33(self):
        nums = [-1.1, -2.2, -3.3, -4.4, -5.5]
        self.assertAlmostEqual(total(nums), -16.5)

    def test_total_34(self):
        nums = [1, -1, 1, -1]
        self.assertEqual(total(nums), 0)


if __name__ == '__main__':
    unittest.main()
