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
        b = BoundedQueue(1)
        b.enqueue(1)
        with self.assertRaises(OverflowError):
            b.enqueue(2)

    def test_BoundedQueue_3(self):
        with self.assertRaises(IndexError):
            BoundedQueue(1).dequeue()

    def test_BoundedQueue_4(self):
        b = BoundedQueue(2)
        b.enqueue(1)
        b.enqueue(2)
        self.assertEqual(b.is_full(), True)

    def test_BoundedQueue_5(self):
        b = BoundedQueue(2)
        self.assertEqual(b.is_empty(), True)

    def test_BoundedQueue_6(self):
        b = BoundedQueue(2)
        b.enqueue(1)
        self.assertEqual(len(b), 1)

    def test_BoundedQueue_7(self):
        b = BoundedQueue(1)
        b.enqueue(1)
        b.dequeue()
        self.assertEqual(b.is_empty(), True)

    def test_BoundedQueue_8(self):
        b = BoundedQueue(2)
        b.enqueue(1)
        b.enqueue(2)
        b.dequeue()
        b.dequeue()
        self.assertEqual(b.is_empty(), True)

    def test_BoundedQueue_9(self):
        b = BoundedQueue(2)
        b.enqueue(1)
        b.enqueue(2)
        b.dequeue()
        self.assertEqual(b.is_full(), False)

    def test_BoundedQueue_10(self):
        b = BoundedQueue(2)
        b.enqueue(1)
        b.enqueue(2)
        self.assertEqual(len(b), 2)


if __name__ == '__main__':
    unittest.main()
