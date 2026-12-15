import unittest
from bounded_queue import BoundedQueue


class TestGenerated(unittest.TestCase):
    def test_BoundedQueue_1(self):
        with self.assertRaises(ValueError):
            BoundedQueue(0)

    def test_BoundedQueue_2(self):
        b = BoundedQueue(1)
        with self.assertRaises(OverflowError):
            (b.enqueue(1), b.enqueue(2))

    def test_BoundedQueue_3(self):
        with self.assertRaises(IndexError):
            ((b := BoundedQueue(1)), b.dequeue())

    def test_BoundedQueue_4(self):
        b = BoundedQueue(1)
        b.enqueue(1)
        self.assertEqual(b.is_full(), True)

    def test_BoundedQueue_5(self):
        b = BoundedQueue(1)
        self.assertEqual(b.is_empty(), True)

    def test_BoundedQueue_6(self):
        b = BoundedQueue(1)
        b.enqueue(1)
        self.assertEqual(len(b), 1)

    def test_BoundedQueue_7(self):
        b3 = BoundedQueue(3)
        b3.enqueue(1)
        b3.enqueue(2)
        b3.enqueue(3)
        b4 = BoundedQueue(3)
        b4.enqueue(1)
        b4.enqueue(2)
        b4.enqueue(4)
        self.assertEqual(b3 == b4, False)

    def test_BoundedQueue_8(self):
        b5 = BoundedQueue(3)
        b5.enqueue(1)
        b5.enqueue(2)
        b5.enqueue(3)
        b6 = BoundedQueue(4)
        b6.enqueue(1)
        b6.enqueue(2)
        b6.enqueue(3)
        b6.enqueue(4)
        self.assertEqual(b5 == b6, False)

    def test_BoundedQueue_9(self):
        b = BoundedQueue(1)
        with self.assertRaises(IndexError):
            b.dequeue()

    def test_BoundedQueue_10(self):
        b = BoundedQueue(2)
        b.enqueue(1)
        self.assertEqual(b.is_full(), False)

    def test_BoundedQueue_11(self):
        b = BoundedQueue(1)
        b.enqueue(1)
        self.assertEqual(b.is_empty(), False)

    def test_BoundedQueue_12(self):
        b = BoundedQueue(2)
        b.enqueue(1)
        self.assertEqual(len(b), 1)

    def test_BoundedQueue_13(self):
        b = BoundedQueue(2)
        b.enqueue(1)
        b.enqueue(2)
        self.assertEqual(len(b), 2)

    def test_BoundedQueue_14(self):
        b = BoundedQueue(3)
        b.enqueue(1)
        b.enqueue(2)
        b.enqueue(3)
        self.assertEqual(b.is_full(), True)

    def test_BoundedQueue_15(self):
        with self.assertRaises(ValueError):
            BoundedQueue(-1)


if __name__ == '__main__':
    unittest.main()
