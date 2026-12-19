"""會員價規則：在購物金額上套用會員等級折扣。

- MemberPricing(subtotal) 建立；subtotal 不能是負數（ValueError）
- set_level(level)：'gold' 打 85 折、'silver' 打 95 折，其他等級丟 ValueError；
  只能設定一次，再設定要丟 ValueError
- final() 回傳折扣後金額（四捨五入到小數 2 位）；沒設定等級時就是原價
- describe() 回傳「原價 -> 折扣後」的字串，例如 '100 -> 85.0'
"""

RATES = {"gold": 0.85, "silver": 0.95}


class MemberPricing:
    def __init__(self, subtotal):
        if subtotal < 0:
            raise ValueError("subtotal 不能是負數")
        self.subtotal = subtotal
        self.level = None

    def set_level(self, level):
        if level not in RATES:
            raise ValueError(f"不認得的等級：{level}")
        if self.level is not None:
            raise ValueError("等級只能設定一次")
        self.level = level

    def final(self):
        if self.level is None:
            return self.subtotal
        return round(self.subtotal * RATES[self.level], 2)

    def describe(self):
        return f"{self.subtotal} -> {self.final()}"
