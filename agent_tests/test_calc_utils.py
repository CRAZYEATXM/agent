import unittest
from generated_py.calc_utils import calculate_average

class TestCalcUtils(unittest.TestCase):
    def test_calculate_average(self):
        self.assertEqual(calculate_average([1, 2, 3, 4, 5]), 3.0)
        self.assertEqual(calculate_average([10, 20, 30]), 20.0)
        self.assertEqual(calculate_average([]), 0)
        self.assertEqual(calculate_average([5]), 5.0)

if __name__ == '__main__':
    unittest.main()