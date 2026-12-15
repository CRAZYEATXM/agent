import unittest
from stack import Stack


class TestGenerated(unittest.TestCase):
    def test_Stack_1(self):
        s = Stack()
        self.assertEqual(s.is_empty(), True)

    def test_Stack_2(self):
        s = Stack()
        s.push(1)
        self.assertEqual(s.peek(), 1)

    def test_Stack_3(self):
        s = Stack()
        s.push(1)
        self.assertEqual(s.pop(), 1)

    def test_Stack_4(self):
        s = Stack()
        with self.assertRaises(IndexError):
            s.pop()

    def test_Stack_5(self):
        s = Stack()
        with self.assertRaises(IndexError):
            s.peek()

    def test_Stack_6(self):
        s = Stack()
        s.push(1)
        self.assertEqual(s.size(), 1)

    def test_Stack_7(self):
        s = Stack()
        s.push(1)
        s.push(2)
        self.assertEqual(s.pop(), 2)

    def test_Stack_8(self):
        s = Stack()
        s.push(1)
        s.pop()
        self.assertEqual(s.is_empty(), True)

    def test_Stack_9(self):
        s = Stack()
        s.push(1)
        s.push(2)
        s.push(3)
        self.assertEqual(s.size(), 3)

    def test_Stack_10(self):
        s = Stack()
        s.push(None)
        self.assertEqual(s.pop(), None)

    def test_Stack_11(self):
        s = Stack()
        s.push('a')
        s.push('b')
        self.assertEqual(s.pop(), 'b')

    def test_Stack_12(self):
        s = Stack()
        s.push('a')
        s.push('b')
        self.assertEqual(s.peek(), 'b')

    def test_Stack_13(self):
        s = Stack()
        s.push('a')
        s.push('b')
        s.push('c')
        self.assertEqual(s.size(), 3)

    def test_Stack_14(self):
        s = Stack()
        s.push('')
        self.assertEqual(s.peek(), '')


if __name__ == '__main__':
    unittest.main()
