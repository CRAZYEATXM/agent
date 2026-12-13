import unittest
from fraction import Fraction


class TestGenerated(unittest.TestCase):
    def test_Fraction_1(self):
        with self.assertRaises(ZeroDivisionError):
            Fraction(1, 0)

    def test_Fraction_2(self):
        f1 = Fraction(4, 8)
        self.assertEqual(f1.numerator, 1)

    def test_Fraction_3(self):
        f1 = Fraction(4, 8)
        self.assertEqual(f1.denominator, 2)

    def test_Fraction_4(self):
        f1 = Fraction(1, 2)
        f2 = Fraction(1, 3)
        f3 = f1 + f2
        self.assertEqual(f3.numerator, 5)

    def test_Fraction_5(self):
        f1 = Fraction(1, 2)
        f2 = Fraction(1, 3)
        f3 = f1 + f2
        self.assertEqual(f3.denominator, 6)

    def test_Fraction_6(self):
        f1 = Fraction(1, 2)
        self.assertEqual(str(f1), '1/2')

    def test_Fraction_7(self):
        f1 = Fraction(3, 6)
        self.assertEqual(f1.numerator, 1)

    def test_Fraction_8(self):
        f1 = Fraction(3, 6)
        self.assertEqual(f1.denominator, 2)

    def test_Fraction_9(self):
        f1 = Fraction(1, 2)
        f2 = Fraction(3, 5)
        self.assertEqual(f1 == f2, False)

    def test_Fraction_10(self):
        f1 = Fraction(-1, 2)
        self.assertEqual(str(f1), '-1/2')

    def test_Fraction_11(self):
        f1 = Fraction(1, -2)
        self.assertEqual(f1.numerator, -1)

    def test_Fraction_12(self):
        f1 = Fraction(1, -2)
        self.assertEqual(f1.denominator, 2)

    def test_Fraction_13(self):
        f1 = Fraction(1, 2)
        f2 = Fraction(1, -2)
        f3 = f1 + f2
        self.assertEqual(f3.numerator, 0)


if __name__ == '__main__':
    unittest.main()
