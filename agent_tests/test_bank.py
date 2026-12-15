import unittest
from bank import BankAccount


class TestGenerated(unittest.TestCase):
    def test_BankAccount_1(self):
        b = BankAccount('John', 100.0)
        self.assertAlmostEqual(b.get_balance(), 100.0)

    def test_BankAccount_2(self):
        with self.assertRaises(ValueError):
            BankAccount('John', -100.0)

    def test_BankAccount_3(self):
        b = BankAccount('John', 100.0)
        b.get_balance()
        with self.assertRaises(ValueError):
            b.deposit(-50.0)

    def test_BankAccount_4(self):
        b = BankAccount('John', 100.0)
        b.get_balance()
        with self.assertRaises(ValueError):
            b.withdraw(-50.0)

    def test_BankAccount_5(self):
        b = BankAccount('John', 100.0)
        b.get_balance()
        with self.assertRaises(ValueError):
            b.withdraw(150.0)

    def test_BankAccount_6(self):
        b = BankAccount('John', 100.0)
        b.deposit(50.0)
        self.assertAlmostEqual(b.get_balance(), 150.0)

    def test_BankAccount_7(self):
        b = BankAccount('John', 100.0)
        b.withdraw(50.0)
        self.assertAlmostEqual(b.get_balance(), 50.0)

    def test_BankAccount_8(self):
        b = BankAccount('John', 100.0)
        with self.assertRaises(ValueError):
            b.withdraw(150.0)

    def test_BankAccount_9(self):
        b = BankAccount('John', 0.0)
        with self.assertRaises(ValueError):
            b.withdraw(1.0)


if __name__ == '__main__':
    unittest.main()
