class BankAccount:
    def __init__(self, owner, balance=0):
        if not owner:
            raise ValueError
        if balance < 0:
            raise ValueError
        self.owner = owner
        self.balance = balance

    def deposit(self, amount):
        if amount <= 0:
            raise ValueError
        self.balance += amount

    def withdraw(self, amount):
        if amount <= 0:
            raise ValueError
        if amount > self.balance:
            raise ValueError
        self.balance -= amount

    def get_balance(self):
        return self.balance
