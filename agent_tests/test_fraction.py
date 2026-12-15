import unittest
from fraction import Fraction


class TestGenerated(unittest.TestCase):
    def test_Fraction_1(self):
        with self.assertRaises(ZeroDivisionError):
            Fraction(1, 0)

    def test_Fraction_2(self):
        f1 = Fraction(2, 4)
        self.assertEqual(f1.numerator, 1)

    def test_Fraction_3(self):
        f1 = Fraction(2, 4)
        self.assertEqual(f1.denominator, 2)

    def test_Fraction_4(self):
        f1 = Fraction(2, 4)
        f2 = Fraction(1, 2)
        f3 = f1 + f2
        self.assertEqual(f3.numerator, 1)

    def test_Fraction_5(self):
        f1 = Fraction(2, 4)
        f2 = Fraction(1, 2)
        f3 = f1 + f2
        self.assertEqual(f3.denominator, 1)

    def test_Fraction_6(self):
        f6 = Fraction(1, 2)
        self.assertEqual(str(f6), '1/2')

    def test_Fraction_7(self):
        f1 = Fraction(3, 6)
        self.assertEqual(f1.numerator, 1)

    def test_Fraction_8(self):
        f1 = Fraction(3, 6)
        self.assertEqual(f1.denominator, 2)

    def test_Fraction_9(self):
        f1 = Fraction(1, 3)
        f2 = Fraction(1, 3)
        f3 = f1 + f2
        self.assertEqual(f3.numerator, 2)

    def test_Fraction_10(self):
        f1 = Fraction(1, 3)
        f2 = Fraction(1, 3)
        f3 = f1 + f2
        self.assertEqual(f3.denominator, 3)

    def test_Fraction_11(self):
        f9 = Fraction(2, 4)
        f10 = Fraction(3, 5)
        self.assertEqual(f9 == f10, False)

    def test_Fraction_12(self):
        f12 = Fraction(4, 8)
        self.assertEqual(str(f12), '1/2')

    def test_Fraction_13(self):
        f1 = Fraction(1, -1)
        self.assertEqual(f1.numerator, -1)

    def test_Fraction_14(self):
        f1 = Fraction(1, -1)
        self.assertEqual(f1.denominator, 1)

    def test_Fraction_15(self):
        f1 = Fraction(1, -1)
        f2 = Fraction(1, 2)
        f3 = f1 + f2
        self.assertEqual(f3.denominator, 2)

    def test_Fraction_16(self):
        f1 = Fraction(1, -1)
        self.assertEqual(str(f1), '-1/1')

    def test_Fraction_17(self):
        f1 = Fraction(2, -4)
        self.assertEqual(f1.numerator, -1)

    def test_Fraction_18(self):
        f1 = Fraction(2, -4)
        self.assertEqual(f1.denominator, 2)

    def test_Fraction_19(self):
        f1 = Fraction(-1, 3)
        f2 = Fraction(1, 3)
        f3 = f1 + f2
        self.assertEqual(f3.numerator, 0)


if __name__ == '__main__':
    unittest.main()
