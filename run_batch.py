"""
批次跑 agent：把下面的題目各跑 REPEATS 次，結果存成一個 txt（直接丟給 Claude 看）。
在 VS Code 按執行鍵就能跑，不用手動輸入。

每一次執行前會先刪掉該題上一輪產生的模組與測試檔，確保每次都是「新建」而不是接著改上一輪的結果。
輸出：
  batch_report.txt  —— 摘要：每次的結果、📊 機制觸發、快速檢查、產出的程式碼，最後是統計總表
  batch_full_log.txt —— 完整 log（有需要再看）
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import time
from datetime import datetime

# ───────────────────────── 設定 ─────────────────────────
REPEATS = 3          # 舊題（會依它們的失敗來改程式）每題跑幾次
HOLDOUT_REPEATS = 3  # 新題（只看不改）每題跑幾次；趕時間可以改成 1
RUN = "all"          # "all" 全部（不含中等題）、"train" 只跑舊題、"holdout" 只跑新題、"bench" 只跑新基準、"medium" 只跑中等題
ONLY=["lru_cache","inventory","stats_fix","text_tools","library","todo"]           # 快篩用：例如 ["shop"] 或 ["shop", "library"]，只跑這些題（不管 RUN）；空的 [] 就照 RUN
ONLY_REPEATS = 5     # ONLY 有填時，每題跑幾次
# 解法庫："store" 只存不用（量基準，順便把庫存起來）；"use" 存也用，但不參考同一題自己存的解法
# （避免拿自己的答案抄自己）；"off" 完全不碰解法庫
LIBRARY = "store"

TASKS = [
    {
        "module": "text_utils",
        "goal": "寫一個 text_utils.py,包含 is_palindrome(s) 忽略大小寫和標點,"
                "以及 word_count(s) 回傳各單字出現次數的 dict,並寫 unittest 測試",
        # 快速檢查：只用來給 Claude 看結果合不合理，不影響 agent 的流程
        "checks": [
            "is_palindrome('A man, a plan, a canal: Panama') is True",
            "is_palindrome('hello') is False",
            "isinstance(word_count('a b a'), dict)",
            "sum(word_count('the cat, the hat!').values()) == 4",
            "is_palindrome('No lemon, no melon') is True",
            "is_palindrome('Was it a car or a cat I saw?') is True",
            "word_count('a b a').get('a') == 2",
        ],
    },
    {
        "module": "stack",
        "goal": "寫 stack 模組:Stack 類別,有 push、pop、peek、is_empty、size;"
                "pop 或 peek 空堆疊要丟 IndexError,並寫測試",
        "checks": [
            "(lambda s: (s.push(1), s.push(2), s.pop(), s.peek(), s.size()))(Stack())[3:] == (1, 1)",
            "Stack().is_empty() is True",
            "(lambda s: (s.push(1), s.is_empty()))(Stack())[1] is False",
            "raises(IndexError, lambda: Stack().pop())",
            "raises(IndexError, lambda: Stack().peek())",
            '(lambda s: (s.push(1), s.peek(), s.size()))(Stack())[2] == 1',
            '(lambda s: (s.push(1), s.push(2), s.push(3), s.pop(), s.pop(), s.pop()))(Stack())[3:] == (3, 2, 1)',
            '(lambda s: (s.push(1), s.pop(), s.is_empty()))(Stack())[2] is True',
        ],
    },
    {
        "module": "shop",
        "goal": "寫 shop 模組:Item(name, price)、Cart(可 add Item、total 回傳總價、"
                "remove 不存在的 Item 要丟 ValueError)、Order(用 Cart 結帳,空的 Cart 結帳要丟 ValueError),並寫測試",
        "checks": [
            "(lambda c: (c.add(Item('a', 1.5)), c.add(Item('b', 2.0)), c.total()))(Cart())[2] == 3.5",
            "(lambda c: (c.add(Item('a', 1)), c.add(Item('a', 1)), c.total()))(Cart())[2] == 2",
            "Item('pen', 10) is not None",
            "raises(ValueError, lambda: Cart().remove(Item('x', 1)))",
            "(lambda c: (c.add(Item('a', 1)), c.remove(Item('a', 1)), c.total()))(Cart())[2] == 0",
            "(lambda a: (a.add(Item('a', 1)), len(getattr(Cart(), 'items', []))))(Cart())[1] == 0",
            'raises(ValueError, lambda: only_method(Order(Cart()))())',
            "(lambda c: (c.add(Item('a', 1)), raises(ValueError, lambda: only_method(Order((c.remove(Item('a', 1)), c)[1]))())))(Cart())[1]",
            "(lambda c: (c.add(Item('a', 2)), c.add(Item('b', 3)), raises(ValueError, lambda: c.remove(Item('z', 1))), c.total()))(Cart())[3] == 5",
        ],
    },
]

# 新題：只拿來量成績，不針對它們的失敗修改 main.py。
# 每次改動都要確認：舊題變好的同時，新題沒有變差；新題也變好，才代表改動是通用的。
HOLDOUT_TASKS = [
    {
        "module": "bank",
        "goal": "寫 bank 模組:BankAccount(owner, balance=0),有 deposit(amount)、withdraw(amount)、get_balance();"
                "存款或提款金額必須大於 0,否則丟 ValueError;提款超過餘額要丟 ValueError,並寫測試",
        "checks": [
            "(lambda a: (a.deposit(100), a.withdraw(30), a.get_balance()))(BankAccount('amy'))[2] == 70",
            "BankAccount('amy', 50).get_balance() == 50",
            "raises(ValueError, lambda: BankAccount('amy', 10).withdraw(20))",
            "raises(ValueError, lambda: BankAccount('amy').deposit(0))",
            "raises(ValueError, lambda: BankAccount('amy').deposit(-5))",
            "(lambda a: (raises(ValueError, lambda: a.withdraw(20)), a.get_balance()))(BankAccount('amy', 10))[1] == 10",
            "(lambda a: (a.withdraw(10), a.get_balance()))(BankAccount('amy', 10))[1] == 0",
            "raises(ValueError, lambda: BankAccount('amy', 10).withdraw(0))",
            "raises(ValueError, lambda: BankAccount('amy', 10).withdraw(-1))",
            "(lambda a: (raises(ValueError, lambda: a.deposit(-1)), a.get_balance()))(BankAccount('amy', 5))[1] == 5",
        ],
    },
    {
        "module": "fraction",
        "goal": "寫 fraction 模組:Fraction(numerator, denominator) 類別,建立時自動約分,分母為 0 要丟 ZeroDivisionError;"
                "支援 + 和 ==,並有 __str__ 回傳像 '1/2' 的字串,並寫測試",
        "checks": [
            "str(Fraction(2, 4)) == '1/2'",
            "Fraction(1, 2) + Fraction(1, 3) == Fraction(5, 6)",
            "Fraction(2, 4) == Fraction(1, 2)",
            "Fraction(1, 2) != Fraction(1, 3)",
            "raises(ZeroDivisionError, lambda: Fraction(1, 0))",
            "str(Fraction(1, 2) + Fraction(1, 2)) in ('1/1', '1')",
            'Fraction(3, 9) == Fraction(1, 3)',
            "str(Fraction(1, 6) + Fraction(1, 3)) == '1/2'",
            "str(Fraction(6, 4)) == '3/2'",
        ],
    },
    {
        "module": "bounded_queue",
        "goal": "寫 bounded_queue 模組:BoundedQueue(capacity) 先進先出佇列,有 enqueue(x)、dequeue()、is_full()、is_empty(),"
                "並支援 len(q);佇列滿了再 enqueue 要丟 OverflowError,空的佇列 dequeue 要丟 IndexError,並寫測試",
        "checks": [
            "(lambda q: (q.enqueue(1), q.enqueue(2), q.dequeue()))(BoundedQueue(2))[2] == 1",
            "(lambda q: (q.enqueue(1), q.is_full()))(BoundedQueue(1))[1] is True",
            "BoundedQueue(3).is_empty() is True",
            "raises(IndexError, lambda: BoundedQueue(2).dequeue())",
            "(lambda q: (q.enqueue(1), raises(OverflowError, lambda: q.enqueue(2))))(BoundedQueue(1))[1]",
            "(lambda q: (q.enqueue('a'), q.enqueue('b'), len(q)))(BoundedQueue(5))[2] == 2",
            '(lambda q: (q.enqueue(1), q.enqueue(2), q.enqueue(3), q.dequeue(), q.dequeue(), q.dequeue()))(BoundedQueue(3))[3:] == (1, 2, 3)',
            '(lambda q: (q.enqueue(1), q.dequeue(), q.is_full(), q.is_empty()))(BoundedQueue(1))[2:] == (False, True)',
            '(lambda q: (q.enqueue(1), raises(OverflowError, lambda: q.enqueue(2)), len(q)))(BoundedQueue(1))[2] == 1',
        ],
    },
    {
        "module": "config_parser",
        "goal": "寫 config_parser 模組:parse_config(text) 把像 'a=1;b=hello' 的字串解析成 dict(值一律是字串),"
                "鍵和值前後的空白要去掉,空字串回傳空 dict,沒有 '=' 的片段要丟 ValueError,並寫測試",
        "checks": [
            "parse_config('a=1;b=hello') == {'a': '1', 'b': 'hello'}",
            "parse_config(' x = 5 ; y=6 ') == {'x': '5', 'y': '6'}",
            "parse_config('') == {}",
            "raises(ValueError, lambda: parse_config('a=1;oops'))",
            "parse_config('k=v') == {'k': 'v'}",
            "parse_config('a=') == {'a': ''}",
            "raises(ValueError, lambda: parse_config('novalue'))",
        ],
    },
    {
        "module": "temperature",
        "goal": "寫 temperature 模組:c_to_f(c) 和 f_to_c(f) 換算攝氏和華氏,"
                "低於絕對零度(-273.15°C,也就是 -459.67°F)要丟 ValueError,並寫測試",
        "checks": [
            "abs(c_to_f(100) - 212) < 1e-9",
            "abs(f_to_c(32)) < 1e-9",
            "abs(c_to_f(-40) + 40) < 1e-9",
            "raises(ValueError, lambda: c_to_f(-300))",
            "raises(ValueError, lambda: f_to_c(-500))",
            "abs(f_to_c(c_to_f(37.5)) - 37.5) < 1e-9",
            'no_raise(lambda: c_to_f(-273.15)) and abs(c_to_f(-273.15) + 459.67) < 1e-6',
            'no_raise(lambda: f_to_c(-459.67)) and abs(f_to_c(-459.67) + 273.15) < 1e-6',
            'no_raise(lambda: f_to_c(-273.15)) and abs(f_to_c(-273.15) + 169.52777777777777) < 1e-6',
            'abs(f_to_c(0) + 17.77777777777778) < 1e-6',
        ],
    },
    {
        "module": "lru_cache",
        "goal": "寫 lru_cache 模組:LRUCache(capacity) 類別,有 get(key) 和 put(key, value);get 不存在的 key 回傳 -1;"
                "超過容量時移除最久沒被使用的項目(get 和 put 都算使用),並寫測試",
        "checks": [
            "(lambda c: (c.put(1, 'a'), c.get(1)))(LRUCache(2))[1] == 'a'",
            "LRUCache(2).get(9) == -1",
            "(lambda c: (c.put(1, 1), c.put(2, 2), c.put(3, 3), c.get(1)))(LRUCache(2))[3] == -1",
            "(lambda c: (c.put(1, 1), c.put(2, 2), c.get(1), c.put(3, 3), c.get(2), c.get(1)))(LRUCache(2))[4:] == (-1, 1)",
            "(lambda c: (c.put(1, 1), c.put(1, 10), c.get(1)))(LRUCache(2))[2] == 10",
            '(lambda c: (c.put(1, 1), c.put(2, 2), c.put(1, 10), c.get(2)))(LRUCache(2))[3] == 2',
            '(lambda c: (c.put(1, 1), c.put(2, 2), c.get(1)))(LRUCache(1))[2] == -1',
            '(lambda c: (c.put(1, 1), c.put(2, 2), c.put(1, 10), c.put(3, 3), c.get(2), c.get(1)))(LRUCache(2))[4:] == (-1, 10)',
        ],
    },
]
for _t in HOLDOUT_TASKS:
    _t["holdout"] = True

# ───────────── 新基準（只看不改）：修改既有檔案、多個類別互相依賴 ─────────────
# 有 "setup" 的題目：每次執行前先把這份既有程式放進 generated_py/，agent 會進入修改模式。
# 快速檢查同時驗證新功能和「原本的功能沒被改壞」
INVENTORY_SETUP = '''class Inventory:
    def __init__(self):
        self.items = {}

    def add(self, name, qty):
        if qty <= 0:
            raise ValueError("qty must be positive")
        self.items[name] = self.items.get(name, 0) + qty

    def count(self, name):
        return self.items.get(name, 0)
'''
STATS_SETUP = '''def average(nums):
    return sum(nums) / len(nums)


def maximum(nums):
    best = nums[0]
    for n in nums[1:]:
        if n > best:
            best = n
    return best


def total(nums):
    return sum(nums)
'''
TEXT_SETUP = '''import re


def slugify(s):
    s = s.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")
'''
BENCH_TASKS = [
    {
        "module": "inventory",
        "setup": INVENTORY_SETUP,
        "goal": "修改 inventory.py:在 Inventory 類別加上 remove(name, qty) 方法,把該物品的數量減少 qty;"
                "qty 必須大於 0,否則丟 ValueError;庫存不夠(包含物品不存在)也要丟 ValueError;"
                "原本的 add 和 count 行為不能改變,並寫測試",
        "checks": [
            "(lambda i: (i.add('a', 5), i.remove('a', 2), i.count('a')))(Inventory())[2] == 3",
            "(lambda i: (i.add('a', 2), i.remove('a', 2), i.count('a')))(Inventory())[2] == 0",
            "raises(ValueError, lambda: Inventory().remove('x', 1))",
            "(lambda i: (i.add('a', 2), raises(ValueError, lambda: i.remove('a', 3)), i.count('a')))(Inventory())[1:] == (True, 2)",
            "(lambda i: (i.add('a', 2), raises(ValueError, lambda: i.remove('a', 0))))(Inventory())[1]",
            "(lambda i: (i.add('a', 1), i.add('a', 4), i.count('a')))(Inventory())[2] == 5",
            "raises(ValueError, lambda: Inventory().add('a', 0))",
            "Inventory().count('zzz') == 0",
        ],
    },
    {
        "module": "stats_fix",
        "setup": STATS_SETUP,
        "goal": "修改 stats_fix.py:average([]) 現在會當掉,改成空 list 回傳 0;"
                "maximum([]) 現在會丟 IndexError,改成丟 ValueError;非空 list 的結果和 total 都不能改變,並寫測試",
        "checks": [
            "average([]) == 0",
            "raises(ValueError, lambda: maximum([]))",
            "average([1, 2, 3]) == 2",
            "abs(average([1, 2]) - 1.5) < 1e-9",
            "maximum([3, 9, 2]) == 9",
            "maximum([-5, -2]) == -2",
            "total([1, 2]) == 3",
            "total([]) == 0",
        ],
    },
    {
        "module": "text_tools",
        "setup": TEXT_SETUP,
        "goal": "修改 text_tools.py:新增 truncate(s, n),字串長度超過 n 時只保留前 n 個字元並在後面加上 '...',"
                "沒有超過就原樣回傳;n 是負數要丟 ValueError;既有的 slugify 不能被改壞,並寫測試",
        "checks": [
            "truncate('hello world', 5) == 'hello...'",
            "truncate('hi', 5) == 'hi'",
            "truncate('hello', 5) == 'hello'",
            "truncate('abc', 0) == '...'",
            "raises(ValueError, lambda: truncate('a', -1))",
            "slugify('Hello World!') == 'hello-world'",
            "slugify('  A  B  ') == 'a-b'",
            "slugify('Python 3.12') == 'python-3-12'",
        ],
    },
    {
        "module": "library",
        "goal": "寫 library 模組:Book(title, author) 類別;Library 類別有 add_book(book)、borrow(title)、return_book(title)、"
                "available() 回傳目前可借的書名 list(依加入順序);借不存在或已借出的書要丟 ValueError,"
                "沒有被借出的書不能還(要丟 ValueError),並寫測試",
        "checks": [
            "(lambda l: (l.add_book(Book('A', 'x')), l.available()))(Library())[1] == ['A']",
            "(lambda l: (l.add_book(Book('A', 'x')), l.add_book(Book('B', 'y')), l.borrow('A'), l.available()))(Library())[3] == ['B']",
            "raises(ValueError, lambda: Library().borrow('Z'))",
            "(lambda l: (l.add_book(Book('A', 'x')), l.borrow('A'), raises(ValueError, lambda: l.borrow('A'))))(Library())[2]",
            "(lambda l: (l.add_book(Book('A', 'x')), l.add_book(Book('B', 'y')), l.borrow('A'), l.return_book('A'), l.available()))(Library())[4] == ['A', 'B']",
            "(lambda l: (l.add_book(Book('A', 'x')), raises(ValueError, lambda: l.return_book('A'))))(Library())[1]",
            "raises(ValueError, lambda: Library().return_book('Z'))",
            "Library().available() == []",
            "(lambda l: (l.add_book(Book('B', 'y')), l.add_book(Book('A', 'x')), l.available()))(Library())[2] == ['B', 'A']",
        ],
    },
    {
        "module": "todo",
        "goal": "寫 todo 模組:Task(name, priority) 類別(priority 是整數,越大越優先);TodoList 類別有 add(task)、"
                "done(name) 把該任務標成完成、pending() 回傳尚未完成的任務名稱 list,依 priority 由高到低,"
                "priority 相同時依加入順序;done 不存在的任務要丟 ValueError,並寫測試",
        "checks": [
            "(lambda t: (t.add(Task('a', 1)), t.add(Task('b', 3)), t.pending()))(TodoList())[2] == ['b', 'a']",
            "(lambda t: (t.add(Task('a', 2)), t.add(Task('b', 2)), t.pending()))(TodoList())[2] == ['a', 'b']",
            "(lambda t: (t.add(Task('a', 5)), t.add(Task('b', 1)), t.add(Task('c', 9)), t.pending()))(TodoList())[3] == ['c', 'a', 'b']",
            "(lambda t: (t.add(Task('a', 1)), t.add(Task('b', 3)), t.done('b'), t.pending()))(TodoList())[3] == ['a']",
            "(lambda t: (t.add(Task('a', 1)), t.done('a'), t.pending()))(TodoList())[2] == []",
            "raises(ValueError, lambda: TodoList().done('x'))",
            "TodoList().pending() == []",
        ],
    },
]

for _t in BENCH_TASKS:
    _t["holdout"] = True
    _t["bench"] = True

# ───────────── 中等題（試 7B 的天花板，只看不改；不算在 "all" 裡，要用 RUN="medium" 或 ONLY 才會跑） ─────────────
ORDER_SETUP = """class Product:
    def __init__(self, sku, name, price):
        if price < 0:
            raise ValueError("price must be >= 0")
        self.sku = sku
        self.name = name
        self.price = price


class Catalog:
    def __init__(self):
        self._items = {}

    def add(self, product):
        if product.sku in self._items:
            raise ValueError("duplicate sku")
        self._items[product.sku] = product

    def get(self, sku):
        if sku not in self._items:
            raise KeyError(sku)
        return self._items[sku]

    def skus(self):
        return sorted(self._items)


class Order:
    def __init__(self, catalog):
        self.catalog = catalog
        self.lines = {}

    def add_item(self, sku, qty=1):
        if qty <= 0:
            raise ValueError("qty must be positive")
        self.catalog.get(sku)
        self.lines[sku] = self.lines.get(sku, 0) + qty

    def remove_item(self, sku):
        if sku not in self.lines:
            raise KeyError(sku)
        del self.lines[sku]

    def subtotal(self):
        return round(sum(self.catalog.get(s).price * q for s, q in self.lines.items()), 2)

    def total(self):
        return self.subtotal()

    def summary(self):
        rows = []
        for sku in sorted(self.lines):
            p = self.catalog.get(sku)
            rows.append(f"{p.name} x{self.lines[sku]} = {round(p.price * self.lines[sku], 2)}")
        rows.append(f"total = {self.total()}")
        return "\\n".join(rows)
"""
_TMP = "__import__('os').path.join(__import__('tempfile').mkdtemp(), 'ledger.json')"   # 每個檢查用全新的檔案路徑
_CAT = "(lambda c: (c.add(Product('a', 'Apple', 10)), c.add(Product('b', 'Bread', 2.5)), c)[2])(Catalog())"
MEDIUM_TASKS = [
    {
        "module": "csv_report",
        "goal": "寫 csv_report 模組:summarize(csv_text, key, value) 讀入有標題列的 CSV 文字(要能處理用雙引號包起來、裡面有逗號的欄位),"
                "依 key 欄分組,把 value 欄轉成 float 加總,回傳 dict;key 或 value 欄位不存在要丟 ValueError;"
                "format_report(summary) 回傳多行字串,每行是「分組: 總和」,依總和由大到小排序,總和相同時依分組名稱排序,並寫測試",
        "checks": [
            "summarize('name,dept,amount\\na,x,10\\nb,y,5\\nc,x,2.5\\n', 'dept', 'amount') == {'x': 12.5, 'y': 5.0}",
            "summarize('dept,amount\\n', 'dept', 'amount') == {}",
            "summarize('dept,amount\\n\"x, inc\",3\\n', 'dept', 'amount') == {'x, inc': 3.0}",
            "raises(ValueError, lambda: summarize('a,b\\n1,2\\n', 'c', 'b'))",
            "raises(ValueError, lambda: summarize('a,b\\n1,2\\n', 'a', 'z'))",
            "format_report({'x': 12.5, 'y': 5.0}) == 'x: 12.5\\ny: 5.0'",
            "format_report({'y': 5.0, 'x': 12.5}) == 'x: 12.5\\ny: 5.0'",
            "format_report({'b': 1.0, 'a': 1.0}) == 'a: 1.0\\nb: 1.0'",
        ],
    },
    {
        "module": "ledger",
        "goal": "寫 ledger 模組:Ledger(path) 記帳本,資料存在 path 指定的 JSON 檔(檔案不存在就當作空的);"
                "add(desc, amount) 新增一筆並回傳編號(從 1 開始遞增,刪除後編號也不重複使用);remove(id) 刪除該筆,不存在要丟 ValueError;"
                "balance() 回傳所有 amount 的總和;find(keyword) 回傳 desc 含有 keyword(不分大小寫)的 desc list(依新增順序);"
                "每次 add、remove 後都要立刻寫回檔案,用同一個 path 建立新的 Ledger 要看得到之前的資料,並寫測試",
        "checks": [
            f"(lambda l: (l.add('lunch', -120), l.add('salary', 30000), l.balance()))(Ledger({_TMP}))[2] == 29880",
            f"(lambda l: (l.add('a', 1), l.add('b', 2)))(Ledger({_TMP})) == (1, 2)",
            f"Ledger({_TMP}).balance() == 0",
            f"(lambda p: (Ledger(p).add('a', 5), Ledger(p).balance()))({_TMP})[1] == 5",
            f"(lambda l: (l.add('a', 1), l.add('b', 2), l.remove(2), l.add('c', 3)))(Ledger({_TMP}))[3] == 3",
            f"(lambda p: (lambda l: (l.add('a', 1), l.add('b', 2), l.remove(1)))(Ledger(p)) and Ledger(p).balance())({_TMP}) == 2",
            f"raises(ValueError, lambda: Ledger({_TMP}).remove(99))",
            f"(lambda l: (l.add('Lunch at cafe', -80), l.add('dinner', -200), l.find('lunch')))(Ledger({_TMP}))[2] == ['Lunch at cafe']",
        ],
    },
    {
        "module": "order_system",
        "setup": ORDER_SETUP,
        "goal": "修改 order_system.py:在 Order 加上 apply_coupon(code):'SAVE10' 打 9 折、'SAVE20' 打 8 折,其他代碼丟 ValueError;"
                "一張訂單只能套用一個優惠碼,再套用第二個要丟 ValueError;套用後 total() 回傳折扣後金額(四捨五入到小數 2 位),"
                "subtotal() 不變;summary() 最後一行的 total 也要是折扣後金額;原本其他行為都不能改變,並寫測試",
        "checks": [
            f"(lambda o: (o.add_item('a', 2), o.add_item('b'), o.apply_coupon('SAVE10'), o.total()))(Order({_CAT}))[3] == 20.25",
            f"(lambda o: (o.add_item('a', 2), o.add_item('b'), o.apply_coupon('SAVE20'), o.total()))(Order({_CAT}))[3] == 18.0",
            f"(lambda o: (o.add_item('a', 2), o.add_item('b'), o.apply_coupon('SAVE10'), o.subtotal()))(Order({_CAT}))[3] == 22.5",
            f"raises(ValueError, lambda: Order({_CAT}).apply_coupon('FREE'))",
            f"(lambda o: (o.add_item('a'), o.apply_coupon('SAVE10'), raises(ValueError, lambda: o.apply_coupon('SAVE20'))))(Order({_CAT}))[2]",
            f"(lambda o: (o.add_item('a', 2), o.add_item('b'), o.apply_coupon('SAVE10'), o.summary().splitlines()[-1]))(Order({_CAT}))[3] == 'total = 20.25'",
            f"(lambda o: (o.add_item('a', 2), o.add_item('b'), o.total(), o.summary()))(Order({_CAT}))[2:] == (22.5, 'Apple x2 = 20\\nBread x1 = 2.5\\ntotal = 22.5')",
            f"raises(KeyError, lambda: Order({_CAT}).add_item('zzz'))",
            "raises(ValueError, lambda: (lambda c: (c.add(Product('a', 'A', 1)), c.add(Product('a', 'B', 2))))(Catalog()))",
        ],
    },
]
for _t in MEDIUM_TASKS:
    _t["holdout"] = True
    _t["medium"] = True

REPORT_FILE = "batch_report.txt"
FULL_LOG_FILE = "batch_full_log.txt"
SHOW_CODE = True   # 報告裡附上每次產出的模組程式碼


# ───────────────────────── 以下不用改 ─────────────────────────
class _Tee(io.TextIOBase):
    """畫面照常顯示，同時記下來"""

    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            st.write(s)
        return len(s)

    def flush(self):
        for st in self.streams:
            st.flush()


class _LiveFile(io.TextIOBase):
    """邊跑邊把輸出接在檔案後面，每次都馬上寫進磁碟（當機時才看得到停在哪一步）"""

    def __init__(self, path):
        self.path = path

    def write(self, s):
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(s)
                f.flush()
                os.fsync(f.fileno())
        except OSError:
            pass
        return len(s)


_CHECK_SCRIPT = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
def raises(err, fn):
    try:
        fn()
    except err:
        return True
    except Exception:
        return False
    return False
def no_raise(fn):
    try:
        fn()
        return True
    except Exception:
        return False
def only_method(obj):
    """題目沒指定方法名稱時用：取這個物件的類別自己定義、唯一的公開方法（有兩個以上就不算）"""
    names = [k for k, v in vars(type(obj)).items() if callable(v) and not k.startswith("_")]
    if len(names) != 1:
        raise AttributeError(f"公開方法不只一個：{names}")
    return getattr(obj, names[0])
out = []
try:
    mod = __import__(sys.argv[2])
    ns = {k: getattr(mod, k) for k in dir(mod) if not k.startswith("_")}
    ns["raises"] = raises
    ns["no_raise"] = no_raise
    ns["only_method"] = only_method
except Exception as e:
    print(json.dumps([["(匯入模組)", False, f"{type(e).__name__}: {e}"]]))
    sys.exit(0)
for expr in json.loads(sys.argv[3]):
    try:
        ok = bool(eval(expr, ns))
        out.append([expr, ok, ""])
    except Exception as e:
        out.append([expr, False, f"{type(e).__name__}: {str(e)[:80]}"])
print(json.dumps(out, ensure_ascii=False))
'''


def quick_checks(code_dir: str, module: str, checks: list[str]) -> list[tuple[str, bool, str]]:
    if not checks or not os.path.exists(os.path.join(code_dir, f"{module}.py")):
        return []
    try:
        p = subprocess.run([sys.executable, "-c", _CHECK_SCRIPT, os.path.abspath(code_dir), module,
                            json.dumps(checks)], capture_output=True, text=True, timeout=30)
        return [tuple(x) for x in json.loads(p.stdout.strip().splitlines()[-1])]
    except Exception as e:
        return [("(快速檢查本身失敗)", False, str(e)[:100])]


def clean(module: str, code_dir: str, test_dir: str) -> None:
    """刪掉上一輪的產出，讓這一輪一定是新建"""
    paths = [os.path.join(code_dir, f"{module}.py")]
    if os.path.isdir(test_dir):
        paths += [os.path.join(test_dir, f) for f in os.listdir(test_dir)
                  if f.startswith(f"test_{module}") and f.endswith(".py")]
    for p in paths:
        if os.path.exists(p):
            os.remove(p)


def parse_stats(text: str) -> dict[str, int]:
    stats: dict[str, int] = {}
    for line in text.splitlines():
        if line.strip().startswith("📊 機制觸發："):
            for part in line.split("：", 1)[1].split("、"):
                name, _, num = part.strip().rpartition(" ")
                if name and num.isdigit():
                    stats[name] = int(num)
    return stats


KIND_LABEL = {
    "pass": "✅ 通過",
    "own_tests_wrong": "⚠ 程式正確，但自己的測試有錯",
    "code_wrong": "❌ 程式有錯",
}


def classify(passed: bool, checks: list) -> str:
    """✅ agent 的測試全過；⚠ 測試沒全過，但快速檢查全對（錯在 agent 自己寫的期望）；❌ 快速檢查有錯（或沒有產出）。
    測試全過但快速檢查有錯，也算 ❌：agent 以為對，其實不對"""
    checks_ok = bool(checks) and all(ok for _, ok, _ in checks)
    if not checks_ok:
        return "code_wrong"
    return "pass" if passed else "own_tests_wrong"


def selected_tasks(run: str = RUN, only: list = None) -> list[dict]:
    only = ONLY if only is None else only
    if only:
        pool = TASKS + HOLDOUT_TASKS + BENCH_TASKS + MEDIUM_TASKS
        unknown = [m for m in only if m not in {t["module"] for t in pool}]
        if unknown:
            print(f"⚠ ONLY 裡找不到這些題目：{unknown}（可用的有：{[t['module'] for t in pool]}）")
        return [t for t in pool if t["module"] in only]
    return ((TASKS if run in ("all", "train") else []) + (HOLDOUT_TASKS if run in ("all", "holdout") else [])
            + (BENCH_TASKS if run in ("all", "bench") else []) + (MEDIUM_TASKS if run == "medium" else []))


def run_batch(agent=None, tasks=None, repeats=REPEATS, report_file=REPORT_FILE, full_log_file=FULL_LOG_FILE,
              holdout_repeats=HOLDOUT_REPEATS):
    if tasks is None:
        tasks = selected_tasks()
    from workspace_paths import GENERATED_CODE_DIR, GENERATED_TEST_DIR
    if agent is None:
        from main import CodeAgent
        agent = CodeAgent()
    lib = getattr(agent, "solutions", None)
    if lib is not None:
        if LIBRARY == "off":
            agent.solutions = None
        else:
            lib.use = LIBRARY == "use"
            lib.exclude_same_module = True

    report: list[str] = [f"批次執行：{datetime.now():%Y-%m-%d %H:%M}，"
                         + (f"快篩 ONLY={ONLY} 每題 {ONLY_REPEATS} 次，" if ONLY else f"舊題每題 {repeats} 次、新題每題 {holdout_repeats} 次，")
                         + f"解法庫 {LIBRARY}（開始時可用 {len(lib.active()) if lib is not None and LIBRARY != 'off' else 0} 條）", ""]
    full_log: list[str] = []
    _save(full_log_file, [f"（批次 {datetime.now():%Y-%m-%d %H:%M} 開始，跑完每一次會整理成完整內容）"])
    totals: dict[str, int] = {}
    per_task: dict[str, list[str]] = {}
    check_totals: dict[str, list[int]] = {}

    holdout_names = {t["module"] for t in tasks if t.get("holdout") and not t.get("bench") and not t.get("medium")}
    bench_names = {t["module"] for t in tasks if t.get("bench")}
    medium_names = {t["module"] for t in tasks if t.get("medium")}
    for t in tasks:
        n_rep = ONLY_REPEATS if ONLY else holdout_repeats if t.get("holdout") else repeats
        for k in range(1, n_rep + 1):
            tag = f"{'【中等】' if t.get('medium') else '【新基準】' if t.get('bench') else '【新題】' if t.get('holdout') else ''}{t['module']} 第 {k}/{n_rep} 次"
            print(f"\n{'=' * 20} {tag} {'=' * 20}")
            clean(t["module"], GENERATED_CODE_DIR, GENERATED_TEST_DIR)
            if t.get("setup"):   # 修改模式的題目：先放好既有檔案
                os.makedirs(GENERATED_CODE_DIR, exist_ok=True)
                with open(os.path.join(GENERATED_CODE_DIR, f"{t['module']}.py"), "w", encoding="utf-8") as f:
                    f.write(t["setup"])
            buf = io.StringIO()
            start = time.time()
            err = ""
            live = _LiveFile(full_log_file)
            live.write(f"\n{'=' * 20} {tag}（{datetime.now():%H:%M:%S} 開始）{'=' * 20}\n")
            with contextlib.redirect_stdout(_Tee(sys.stdout, buf, live)):
                try:
                    agent.run(t["goal"])
                except Exception as e:   # 單次失敗不要中斷整批
                    err = f"{type(e).__name__}: {e}"
                    print(f"💥 執行時發生例外：{err}")
            secs = time.time() - start
            log = buf.getvalue()
            full_log += [f"\n{'=' * 20} {tag} {'=' * 20}", log]

            summary = getattr(agent, "last_run_summary", None) or {}
            passed = bool(summary.get("test_passed")) and not err
            stats = parse_stats(log)
            for n, v in stats.items():
                totals[n] = totals.get(n, 0) + v
            checks = quick_checks(GENERATED_CODE_DIR, t["module"], t.get("checks", []))
            ok_n = sum(1 for _, ok, _ in checks if ok)
            kind = classify(passed, checks)
            per_task.setdefault(t["module"], []).append(kind)

            report.append(f"{'=' * 20} {tag}：{KIND_LABEL[kind]}（{secs:.0f} 秒）")
            if err:
                report.append(f"💥 {err}")
            # 每個元件的結果、失敗的範例
            for line in log.splitlines():
                s = line.strip()
                if s.startswith(("✅", "❌", "✗", "期望", "📘", "🔎", "🔁", "💾", "🗑", "📚", "📗")) or "依賴的" in s:
                    report.append("  " + s[:220])
            report.append("  📊 " + ("、".join(f"{n} {v}" for n, v in stats.items() if v) or "（全部 0）"))

            c = check_totals.setdefault(t["module"], [0, 0])
            c[0] += ok_n
            c[1] += len(checks)
            if checks:
                report.append(f"  快速檢查 {ok_n}/{len(checks)}：")
                for expr, ok, msg in checks:
                    report.append(f"    {'✓' if ok else '✗'} {expr}" + (f"  → {msg}" if msg else ""))
            if SHOW_CODE:
                path = os.path.join(GENERATED_CODE_DIR, f"{t['module']}.py")
                if os.path.exists(path):
                    with open(path, encoding="utf-8") as f:
                        report += ["  ── 產出的程式碼 ──", f.read().rstrip(), "  ──────────────"]
            report.append("")

            # 每跑完一次就存檔，中途關掉也不會全部白跑
            _save(report_file, report + _footer(per_task, check_totals, totals, holdout_names, bench_names, medium_names))
            _save(full_log_file, full_log)

    print(f"\n完成，報告：{os.path.abspath(report_file)}")
    return per_task, totals


def _footer(per_task, check_totals, totals, holdout_names=frozenset(), bench_names=frozenset(),
            medium_names=frozenset()) -> list[str]:
    out = ["", "=" * 50, "總表", "=" * 50]
    for title, group in (("舊題（會依失敗來改程式）", [m for m in per_task if m not in holdout_names | bench_names | medium_names]),
                         ("新題（只看不改）", [m for m in per_task if m in holdout_names]),
                         ("新基準（只看不改；修改既有檔案、多類別）", [m for m in per_task if m in bench_names]),
                         ("中等題（試天花板，只看不改）", [m for m in per_task if m in medium_names])):
        if not group:
            continue
        out.append(f"── {title}")
        sub = {k: 0 for k in KIND_LABEL}
        for m in group:
            results = per_task[m]
            c = check_totals.get(m, [0, 0])
            for r in results:
                sub[r] += 1
            out.append(f"  {m}：{_kinds(results)}（共 {len(results)} 次），快速檢查 {c[0]}/{c[1]}")
        out.append(f"  小計：✅ {sub['pass']}、⚠ {sub['own_tests_wrong']}、❌ {sub['code_wrong']}")
    out += ["", "（✅ 通過；⚠ 程式正確，但 agent 自己寫的測試有錯的期望；❌ 程式有錯。改動要看的重點是 ❌ 有沒有變少）"]
    out += ["", "機制觸發總計（全部執行加總，0 代表這批完全沒用到）："]
    from_stats = sorted(totals.items(), key=lambda kv: -kv[1])
    out += [f"  {n}：{v}" for n, v in from_stats]
    return out


def _kinds(results: list[str]) -> str:
    return "、".join(f"{KIND_LABEL[k][0]} {results.count(k)}" for k in KIND_LABEL)


def _save(path: str, lines: list[str]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    run_batch()