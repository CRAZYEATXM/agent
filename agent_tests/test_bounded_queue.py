import unittest
from bounded_queue import BoundedQueue


class TestGenerated(unittest.TestCase):
    def test_BoundedQueue_1(self):
        with self.assertRaises(ValueError):
            BoundedQueue(0)

    def test_BoundedQueue_2(self):
        b = BoundedQueue(1)
        b.enqueue(1)
        with self.assertRaises(OverflowError):
            b.enqueue(2)

    def test_BoundedQueue_3(self):
        b = BoundedQueue(1)
        with self.assertRaises(IndexError):
            b.dequeue()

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
        b = BoundedQueue(1)
        b.enqueue('!')
        self.assertEqual(b.queue, ['!'])

    def test_BoundedQueue_8(self):
        b = BoundedQueue(1)
        b.enqueue(' ')
        self.assertEqual(b.queue, [' '])

    def test_BoundedQueue_9(self):
        b = BoundedQueue(2)
        b.enqueue(1)
        b.enqueue(1)
        self.assertEqual(b.queue, [1, 1])

    def test_BoundedQueue_10(self):
        b = BoundedQueue(1)
        b.enqueue(None)
        self.assertEqual(b.queue, [None])

    def test_BoundedQueue_11(self):
        b = BoundedQueue(2)
        b.enqueue(1)
        b.enqueue(2)
        b.dequeue()
        self.assertEqual(b.queue, [2])

    def test_BoundedQueue_12(self):
        with self.assertRaises(ValueError):
            BoundedQueue(-1)


if __name__ == '__main__':
    unittest.main()
