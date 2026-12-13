import unittest
from temperature import c_to_f, f_to_c


class TestGenerated(unittest.TestCase):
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
        self.assertAlmostEqual(c_to_f(-273.15), -459.67)

    def test_c_to_f_6(self):
        self.assertEqual((c_to_f(-273.15), False)[1], False)

    def test_c_to_f_7(self):
        self.assertEqual((c_to_f(0), True)[1], True)

    def test_c_to_f_8(self):
        self.assertEqual((c_to_f(100), True)[1], True)

    def test_f_to_c_9(self):
        self.assertAlmostEqual(f_to_c(32), 0.0)

    def test_f_to_c_10(self):
        self.assertAlmostEqual(f_to_c(212), 100.0)

    def test_f_to_c_11(self):
        self.assertEqual((f_to_c(-459.67), True)[1], True)

    def test_f_to_c_12(self):
        self.assertAlmostEqual(f_to_c(100), 37.77777777777778)

    def test_f_to_c_13(self):
        self.assertAlmostEqual(f_to_c(0), -17.77777777777778)


if __name__ == '__main__':
    unittest.main()
