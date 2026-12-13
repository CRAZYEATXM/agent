import unittest
from bank import BankAccount


class TestGenerated(unittest.TestCase):
    def test_BankAccount_1(self):
        b = BankAccount('John')
        self.assertEqual(b.get_balance(), 0)

    def test_BankAccount_2(self):
        b = BankAccount('John')
        b.get_balance()
        with self.assertRaises(ValueError):
            b.deposit(-10)

    def test_BankAccount_3(self):
        b = BankAccount('John')
        b.get_balance()
        with self.assertRaises(ValueError):
            b.withdraw(-10)

    def test_BankAccount_4(self):
        b = BankAccount('John')
        b.get_balance()
        with self.assertRaises(ValueError):
            b.withdraw(10)

    def test_BankAccount_5(self):
        b = BankAccount('John')
        b.get_balance()
        b.deposit(100)
        self.assertEqual(b.get_balance(), 100)

    def test_BankAccount_6(self):
        with self.assertRaises(ValueError):
            BankAccount('', 0)

    def test_BankAccount_7(self):
        with self.assertRaises(ValueError):
            BankAccount('John', -10)

    def test_BankAccount_8(self):
        b = BankAccount('John')
        b.get_balance()
        b.deposit(100)
        b.withdraw(100)
        self.assertEqual(b.get_balance(), 0)

    def test_BankAccount_9(self):
        b = BankAccount('John')
        b.get_balance()
        b.deposit(100)
        b.withdraw(50)
        self.assertEqual(b.get_balance(), 50)

    def test_BankAccount_10(self):
        b = BankAccount('John')
        b.get_balance()
        with self.assertRaises(ValueError):
            b.deposit(0)

    def test_BankAccount_11(self):
        b = BankAccount('John')
        b.get_balance()
        with self.assertRaises(ValueError):
            b.withdraw(0)

    def test_BankAccount_12(self):
        b = BankAccount('John')
        b.get_balance()
        b.deposit(100)
        b.withdraw(50)
        b.deposit(50)
        self.assertEqual(b.get_balance(), 100)

    def test_BankAccount_13(self):
        b = BankAccount('John')
        b.get_balance()
        b.deposit(100)
        b.withdraw(50)
        b.withdraw(25)
        self.assertEqual(b.get_balance(), 25)

    def test_BankAccount_14(self):
        b = BankAccount('John')
        b.get_balance()
        b.deposit(100)
        b.withdraw(50)
        b.deposit(25)
        b.withdraw(25)
        self.assertEqual(b.get_balance(), 50)

    def test_BankAccount_15(self):
        b = BankAccount('John')
        b.get_balance()
        b.deposit(100)
        b.withdraw(50)
        b.deposit(50)
        b.withdraw(50)
        self.assertEqual(b.get_balance(), 50)


if __name__ == '__main__':
    unittest.main()
