import unittest
from stack import Stack


class TestGenerated(unittest.TestCase):
    def test_Stack_1(self):
        s = Stack()
        self.assertEqual(s.items, [])

    def test_Stack_2(self):
        s = Stack()
        s.push(1)
        self.assertEqual(s.items, [1])

    def test_Stack_3(self):
        s = Stack()
        s.push(1)
        item = s.pop()
        self.assertEqual(item, 1)

    def test_Stack_4(self):
        s = Stack()
        s.push(1)
        item = s.pop()
        self.assertEqual(s.items, [])

    def test_Stack_5(self):
        s = Stack()
        s.push(1)
        item = s.peek()
        self.assertEqual(item, 1)

    def test_Stack_6(self):
        s = Stack()
        s.push(1)
        item = s.peek()
        self.assertEqual(s.items, [1])

    def test_Stack_7(self):
        s = Stack()
        self.assertEqual(s.is_empty(), True)

    def test_Stack_8(self):
        s = Stack()
        s.push(1)
        self.assertEqual(s.size(), 1)

    def test_Stack_9(self):
        s = Stack()
        with self.assertRaises(IndexError):
            s.pop()

    def test_Stack_10(self):
        s = Stack()
        with self.assertRaises(IndexError):
            s.peek()

    def test_Stack_11(self):
        s = Stack()
        s.push(1)
        s.pop()
        with self.assertRaises(IndexError):
            s.pop()

    def test_Stack_12(self):
        s = Stack()
        s.push(1)
        s.push(2)
        s.pop()
        s.pop()
        with self.assertRaises(IndexError):
            s.peek()

    def test_Stack_13(self):
        s = Stack()
        s.push('')
        self.assertEqual(s.items, [''])

    def test_Stack_14(self):
        s = Stack()
        s.push(0)
        self.assertEqual(s.items, [0])

    def test_Stack_15(self):
        s = Stack()
        s.push(True)
        self.assertEqual(s.items, [True])

    def test_Stack_16(self):
        s = Stack()
        s.push({})
        self.assertEqual(s.items, [{}])

    def test_Stack_17(self):
        s = Stack()
        s.push([])
        self.assertEqual(s.items, [[]])

    def test_Stack_18(self):
        s = Stack()
        s.push(3.14)
        self.assertEqual(s.items, [3.14])

    def test_Stack_19(self):
        s = Stack()
        s.push(-1)
        self.assertEqual(s.items, [-1])

    def test_Stack_20(self):
        s = Stack()
        s.push('abc')
        self.assertEqual(s.items, ['abc'])


if __name__ == '__main__':
    unittest.main()
