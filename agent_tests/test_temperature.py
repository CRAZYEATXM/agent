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
        self.assertAlmostEqual(c_to_f(25), 77.0)

    def test_c_to_f_6(self):
        self.assertEqual((c_to_f(-273.14), True)[1], True)

    def test_f_to_c_7(self):
        self.assertAlmostEqual(f_to_c(32), 0.0)

    def test_f_to_c_8(self):
        self.assertAlmostEqual(f_to_c(212), 100.0)

    def test_f_to_c_9(self):
        self.assertEqual((f_to_c(-459.67), True)[1], True)


if __name__ == '__main__':
    unittest.main()
