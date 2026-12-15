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
        nums = []
        self.assertEqual(average(nums), 0)

    def test_average_4(self):
        nums = [10]
        self.assertAlmostEqual(average(nums), 10.0)

    def test_average_5(self):
        nums = [-1, -2, -3]
        self.assertAlmostEqual(average(nums), -2.0)

    def test_average_6(self):
        nums = [1.5, 2.5, 3.5]
        self.assertAlmostEqual(average(nums), 2.5)

    def test_average_7(self):
        nums = [0, 0, 0]
        self.assertAlmostEqual(average(nums), 0.0)

    def test_maximum_8(self):
        with self.assertRaises(ValueError):
            maximum([])

    def test_maximum_9(self):
        nums = [1, 2, 3, 4, 5]
        self.assertEqual(maximum(nums), 5)

    def test_maximum_10(self):
        nums = []
        with self.assertRaises(ValueError):
            maximum(nums)

    def test_maximum_11(self):
        nums = [10, 20, 30, 40, 50]
        self.assertEqual(maximum(nums), 50)

    def test_maximum_12(self):
        nums = [-5, -10, -15, -20]
        self.assertEqual(maximum(nums), -5)

    def test_maximum_13(self):
        nums = [0, 0, 0, 0]
        self.assertEqual(maximum(nums), 0)

    def test_maximum_14(self):
        nums = [1]
        self.assertEqual(maximum(nums), 1)

    def test_maximum_15(self):
        nums = [1, 2, 3, 4, 5, 5]
        self.assertEqual(maximum(nums), 5)

    def test_maximum_16(self):
        nums = [5, 4, 3, 2, 1]
        self.assertEqual(maximum(nums), 5)

    def test_maximum_17(self):
        nums = [1, 3, 2, 4, 5]
        self.assertEqual(maximum(nums), 5)

    def test_maximum_18(self):
        nums = [5, 3, 4, 2, 1]
        self.assertEqual(maximum(nums), 5)

    def test_maximum_19(self):
        nums = [1, 1, 1, 1, 1]
        self.assertEqual(maximum(nums), 1)

    def test_maximum_20(self):
        nums = [-1, -2, -3, -4, -5]
        self.assertEqual(maximum(nums), -1)

    def test_maximum_21(self):
        nums = [-5, -3, -4, -2, -1]
        self.assertEqual(maximum(nums), -1)

    def test_maximum_22(self):
        nums = [1, -1, 2, -2, 3, -3]
        self.assertEqual(maximum(nums), 3)

    def test_total_23(self):
        self.assertEqual(total([]), 0)

    def test_total_24(self):
        self.assertEqual(total([1, 2, 3]), 6)

    def test_total_25(self):
        self.assertEqual(total([10, 20, 30]), 60)

    def test_total_26(self):
        self.assertEqual(total([-5, 0, 5]), 0)

    def test_total_27(self):
        self.assertEqual(total([100]), 100)

    def test_total_28(self):
        self.assertEqual(total([-1, -2, -3]), -6)

    def test_total_29(self):
        self.assertAlmostEqual(total([1.5, 2.5, 3.5]), 7.5)

    def test_total_30(self):
        self.assertEqual(total([0, 0, 0]), 0)

    def test_total_31(self):
        self.assertEqual(total([1000, 2000, 3000]), 6000)

    def test_total_32(self):
        self.assertEqual(total([-1000, -2000, -3000]), -6000)

    def test_total_33(self):
        nums = []
        self.assertEqual(total(nums), 0)

    def test_total_34(self):
        nums = [-10, -20, -30]
        self.assertEqual(total(nums), -60)

    def test_total_35(self):
        nums = [0, 0, 0]
        self.assertEqual(total(nums), 0)

    def test_total_36(self):
        nums = [1, 2, 3, 4, 5]
        self.assertEqual(total(nums), 15)

    def test_total_37(self):
        nums = [1000000, 2000000, 3000000]
        self.assertEqual(total(nums), 6000000)

    def test_total_38(self):
        nums = [-1000000, -2000000, -3000000]
        self.assertEqual(total(nums), -6000000)

    def test_total_39(self):
        nums = [0.1, 0.2, 0.3]
        self.assertAlmostEqual(total(nums), 0.6)

    def test_total_40(self):
        nums = [1, -1, 1, -1]
        self.assertEqual(total(nums), 0)

    def test_total_41(self):
        nums = [0]
        self.assertEqual(total(nums), 0)


if __name__ == '__main__':
    unittest.main()
