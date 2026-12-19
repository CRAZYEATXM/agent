import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from bounded_queue import BoundedQueue


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_BoundedQueue_1(self):
        with self.assertRaises(ValueError):
            BoundedQueue(0)

    def test_BoundedQueue_2(self):
        q = BoundedQueue(1)
        q.enqueue(1)
        with self.assertRaises(OverflowError):
            q.enqueue(2)

    def test_BoundedQueue_3(self):
        q = BoundedQueue(1)
        with self.assertRaises(IndexError):
            q.dequeue()

    def test_BoundedQueue_4(self):
        q = BoundedQueue(1)
        q.enqueue(1)
        self.assertEqual(q.is_full(), True)

    def test_BoundedQueue_5(self):
        q = BoundedQueue(1)
        self.assertEqual(q.is_empty(), True)

    def test_BoundedQueue_6(self):
        q = BoundedQueue(1)
        q.enqueue(1)
        self.assertEqual(len(q), 1)

    def test_BoundedQueue_7(self):
        q = BoundedQueue(3)
        q.enqueue(1)
        q.enqueue(2)
        q.enqueue(3)
        self.assertEqual(q.is_full(), True)

    def test_BoundedQueue_8(self):
        q = BoundedQueue(3)
        q.enqueue(1)
        q.enqueue(2)
        q.enqueue(3)
        with self.assertRaises(OverflowError):
            q.enqueue(4)

    def test_BoundedQueue_9(self):
        q = BoundedQueue(3)
        self.assertEqual(q.is_empty(), True)

    def test_BoundedQueue_10(self):
        q = BoundedQueue(3)
        q.enqueue(1)
        q.enqueue(2)
        q.enqueue(3)
        q.dequeue()
        q.dequeue()
        q.dequeue()
        self.assertEqual(q.is_empty(), True)

    def test_BoundedQueue_11(self):
        q = BoundedQueue(1)
        q.enqueue(1)
        q.dequeue()
        with self.assertRaises(IndexError):
            q.dequeue()

    def test_BoundedQueue_12(self):
        q = BoundedQueue(2)
        q.enqueue(1)
        q.enqueue(2)
        self.assertEqual(q.is_full(), True)

    def test_BoundedQueue_13(self):
        q = BoundedQueue(2)
        q.enqueue(1)
        q.enqueue(2)
        q.is_full()
        q.dequeue()
        q.enqueue(3)
        self.assertEqual(q.is_full(), True)

    def test_BoundedQueue_14(self):
        q = BoundedQueue(2)
        q.enqueue(1)
        q.enqueue(2)
        self.assertEqual(q.is_empty(), False)

    def test_BoundedQueue_15(self):
        q = BoundedQueue(2)
        q.enqueue(1)
        q.enqueue(2)
        q.dequeue()
        q.dequeue()
        self.assertEqual(q.is_empty(), True)

    def test_BoundedQueue_16(self):
        q = BoundedQueue(2)
        q.enqueue(1)
        q.enqueue(2)
        q.dequeue()
        q.dequeue()
        q.is_empty()
        q.enqueue(1)
        q.enqueue(2)
        q.dequeue()
        q.dequeue()
        with self.assertRaises(IndexError):
            q.dequeue()


if __name__ == '__main__':
    unittest.main()
