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
        self.assertEqual(average([]), 0)

    def test_average_2(self):
        nums = [1, 2, 3, 4, 5]
        self.assertAlmostEqual(average(nums), 3.0)

    def test_average_3(self):
        nums = [10]
        self.assertEqual(maximum(nums), 10)

    def test_average_4(self):
        nums = [1, 2, 3, 4, 5]
        self.assertEqual(maximum(nums), 5)

    def test_average_5(self):
        nums = [5, 4, 3, 2, 1]
        self.assertEqual(maximum(nums), 5)

    def test_average_6(self):
        nums = [10]
        self.assertAlmostEqual(average(nums), 10.0)

    def test_average_7(self):
        nums = []
        self.assertEqual(average(nums), 0)

    def test_average_8(self):
        nums = [1, -1, 1, -1]
        self.assertAlmostEqual(average(nums), 0.0)

    def test_average_9(self):
        nums = [1, 2, 3, 4, 5, 6]
        self.assertAlmostEqual(average(nums), 3.5)

    def test_average_10(self):
        nums = [2.5, 3.5, 4.5]
        self.assertAlmostEqual(average(nums), 3.5)

    def test_maximum_11(self):
        with self.assertRaises(ValueError):
            maximum([])

    def test_maximum_12(self):
        nums = [1, 2, 3, 4, 5]
        self.assertEqual(maximum(nums), 5)

    def test_maximum_13(self):
        nums = []
        with self.assertRaises(ValueError):
            maximum(nums)

    def test_maximum_14(self):
        nums = [5, 4, 3, 2, 1]
        self.assertEqual(maximum(nums), 5)

    def test_maximum_15(self):
        nums = [-1, -2, -3, -4, -5]
        self.assertEqual(maximum(nums), -1)

    def test_maximum_16(self):
        nums = [0]
        self.assertEqual(maximum(nums), 0)

    def test_maximum_17(self):
        nums = [100]
        self.assertEqual(maximum(nums), 100)

    def test_maximum_18(self):
        nums = [3, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5]
        self.assertEqual(maximum(nums), 9)

    def test_maximum_19(self):
        nums = [10, 10, 10, 10, 10]
        self.assertEqual(maximum(nums), 10)

    def test_maximum_20(self):
        nums = [-10, -20, -30, -40, -50]
        self.assertEqual(maximum(nums), -10)

    def test_maximum_21(self):
        nums = [0, 0, 0, 0, 0]
        self.assertEqual(maximum(nums), 0)

    def test_maximum_22(self):
        nums = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
        self.assertEqual(maximum(nums), 1000)

    def test_maximum_23(self):
        nums = [0.1, 0.2, 0.3, 0.4, 0.5]
        self.assertAlmostEqual(maximum(nums), 0.5)

    def test_maximum_24(self):
        nums = [-0.5, -0.25, -0.125, -0.0625]
        self.assertAlmostEqual(maximum(nums), -0.0625)

    def test_maximum_25(self):
        nums = [1000000, 2000000, 3000000, 4000000, 5000000]
        self.assertEqual(maximum(nums), 5000000)

    def test_total_26(self):
        self.assertEqual(total([1, 2, 3]), 6)

    def test_total_27(self):
        self.assertEqual(total([]), 0)

    def test_total_28(self):
        with self.assertRaises(ValueError):
            maximum([])

    def test_total_29(self):
        self.assertEqual(total([-1, -2, -3]), -6)

    def test_total_30(self):
        self.assertEqual(total([-1, 2, -3, 4]), 2)

    def test_total_31(self):
        self.assertAlmostEqual(total([10000000000.0, 20000000000.0, 30000000000.0]), 60000000000.0)

    def test_total_32(self):
        with self.assertRaises(TypeError):
            total(['a', 'b', 'c'])

    def test_total_33(self):
        with self.assertRaises(TypeError):
            total([' ', ' ', ' '])

    def test_total_34(self):
        self.assertEqual(total([1, 1, 1, 1]), 4)


if __name__ == '__main__':
    unittest.main()
