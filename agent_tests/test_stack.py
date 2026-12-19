import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from stack import Stack


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_Stack_1(self):
        s = Stack()
        self.assertEqual(s.is_empty(), True)

    def test_Stack_2(self):
        s = Stack()
        s.is_empty()
        self.assertEqual(s.size(), 0)

    def test_Stack_3(self):
        s = Stack()
        s.is_empty()
        s.size()
        s.push(1)
        self.assertEqual(s.is_empty(), False)

    def test_Stack_4(self):
        s = Stack()
        s.is_empty()
        s.size()
        s.push(1)
        s.is_empty()
        self.assertEqual(s.size(), 1)

    def test_Stack_5(self):
        s = Stack()
        s.is_empty()
        s.size()
        s.push(1)
        s.is_empty()
        s.size()
        s.pop()
        self.assertEqual(s.is_empty(), True)

    def test_Stack_6(self):
        s = Stack()
        s.is_empty()
        s.size()
        s.push(1)
        s.is_empty()
        s.size()
        s.pop()
        s.is_empty()
        self.assertEqual(s.size(), 0)

    def test_Stack_7(self):
        s = Stack()
        s.is_empty()
        s.size()
        s.push(1)
        s.is_empty()
        s.size()
        s.pop()
        s.is_empty()
        s.size()
        with self.assertRaises(IndexError):
            s.pop()

    def test_Stack_8(self):
        s = Stack()
        s.is_empty()
        s.size()
        s.push(1)
        s.is_empty()
        s.size()
        s.pop()
        s.is_empty()
        s.size()
        s.push(2)
        self.assertEqual(s.peek(), 2)

    def test_Stack_9(self):
        s = Stack()
        s.is_empty()
        s.size()
        s.push(1)
        s.is_empty()
        s.size()
        s.pop()
        s.is_empty()
        s.size()
        s.push(2)
        s.peek()
        self.assertEqual(s.size(), 1)

    def test_Stack_10(self):
        s = Stack()
        s.is_empty()
        s.size()
        s.push(1)
        s.is_empty()
        s.size()
        s.pop()
        s.is_empty()
        s.size()
        s.push(2)
        s.peek()
        s.size()
        s.push(3)
        self.assertEqual(s.is_empty(), False)

    def test_Stack_11(self):
        s = Stack()
        s.push(1)
        s.push(2)
        s.push(3)
        self.assertEqual(s.size(), 3)

    def test_Stack_12(self):
        s = Stack()
        s.push(1)
        s.push(2)
        s.push(3)
        s.pop()
        s.pop()
        s.pop()
        self.assertEqual(s.is_empty(), True)

    def test_Stack_13(self):
        s = Stack()
        s.push(1)
        s.push(2)
        s.push(3)
        s.pop()
        s.pop()
        s.pop()
        s.push(4)
        self.assertEqual(s.peek(), 4)

    def test_Stack_14(self):
        s = Stack()
        s.push(1)
        s.push(2)
        s.push(3)
        s.pop()
        s.pop()
        s.pop()
        s.push(4)
        s.push(5)
        s.push(6)
        self.assertEqual(s.size(), 3)

    def test_Stack_15(self):
        s = Stack()
        s.push(None)
        self.assertEqual(s.peek(), None)

    def test_Stack_16(self):
        s = Stack()
        s.push(None)
        s.pop()
        self.assertEqual(s.size(), 0)

    def test_Stack_17(self):
        s = Stack()
        s.push('')
        self.assertEqual(s.peek(), '')

    def test_Stack_18(self):
        s = Stack()
        s.push('')
        s.pop()
        self.assertEqual(s.size(), 0)

    def test_Stack_19(self):
        s = Stack()
        s.push('a')
        s.push('b')
        s.push('c')
        s.pop()
        s.pop()
        s.push('d')
        self.assertEqual(s.peek(), 'd')


if __name__ == '__main__':
    unittest.main()
