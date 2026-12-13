import unittest
from stats_fix import average, maximum, total
from stats_fix import *  # noqa: F401,F403


class TestGenerated(unittest.TestCase):
    def test_average_1(self):
        self.assertEqual(average([]), 0)

    def test_average_2(self):
        nums = [1, 2, 3, 4, 5]
        self.assertAlmostEqual(average(nums), 3.0)

    def test_average_3(self):
        nums = [10, 20, 30, 40, 50]
        self.assertAlmostEqual(average(nums), 30.0)

    def test_average_4(self):
        nums = [-5, -10, -15, -20]
        self.assertAlmostEqual(average(nums), -12.5)

    def test_average_5(self):
        nums = [42]
        self.assertAlmostEqual(average(nums), 42.0)

    def test_average_6(self):
        nums = []
        result = average(nums)
        self.assertEqual(result, 0)

    def test_maximum_7(self):
        with self.assertRaises(ValueError):
            maximum([])

    def test_maximum_8(self):
        nums = [1, 2, 3, 4, 5]
        self.assertEqual(maximum(nums), 5)

    def test_maximum_9(self):
        nums = [-5, -2, -8, -1]
        self.assertEqual(maximum(nums), -1)

    def test_maximum_10(self):
        nums = [10]
        self.assertEqual(maximum(nums), 10)

    def test_maximum_11(self):
        nums = [0, 0, 0, 0]
        self.assertEqual(maximum(nums), 0)

    def test_maximum_12(self):
        nums = [3, 3, 3, 3]
        self.assertEqual(maximum(nums), 3)

    def test_maximum_13(self):
        nums = [-10, -100, -1000, -10000]
        self.assertEqual(maximum(nums), -10)

    def test_maximum_14(self):
        nums = [2, 1, 3, 1, 2]
        self.assertEqual(maximum(nums), 3)

    def test_maximum_15(self):
        nums = [1000000, 1000001]
        self.assertEqual(maximum(nums), 1000001)

    def test_maximum_16(self):
        nums = [1, 1, 1, 1, 2]
        self.assertEqual(maximum(nums), 2)

    def test_maximum_17(self):
        nums = [-1, -1, -1, -1, 0]
        self.assertEqual(maximum(nums), 0)

    def test_maximum_18(self):
        nums = [5, 5, 5, 5, 5]
        self.assertEqual(maximum(nums), 5)

    def test_maximum_19(self):
        nums = [-1000, -1000, -1000, -1000, -999]
        self.assertEqual(maximum(nums), -999)

    def test_maximum_20(self):
        nums = [1000, 1000, 1000, 1000, 1001]
        self.assertEqual(maximum(nums), 1001)

    def test_maximum_21(self):
        nums = [1.5, 1.5, 1.5, 1.5, 2.5]
        self.assertAlmostEqual(maximum(nums), 2.5)

    def test_maximum_22(self):
        nums = [-2.5, -2.5, -2.5, -2.5, -1.5]
        self.assertAlmostEqual(maximum(nums), -1.5)

    def test_maximum_23(self):
        nums = [100, 100, 100, 100, 101]
        self.assertEqual(maximum(nums), 101)

    def test_total_24(self):
        self.assertEqual(total([1, 2, 3]), 6)

    def test_total_25(self):
        self.assertEqual(total([10, 20, 30]), 60)

    def test_total_26(self):
        self.assertEqual(total([-1, -2, -3]), -6)

    def test_total_27(self):
        self.assertEqual(total([0, 0, 0]), 0)

    def test_total_28(self):
        self.assertEqual(total([100]), 100)

    def test_total_29(self):
        self.assertEqual(total([]), 0)

    def test_total_30(self):
        self.assertEqual(total([5]), 5)

    def test_total_31(self):
        self.assertEqual(total([-5, -10, -15]), -30)

    def test_total_32(self):
        self.assertEqual(total([1, -2, 3, -4, 5]), 3)


if __name__ == '__main__':
    unittest.main()
