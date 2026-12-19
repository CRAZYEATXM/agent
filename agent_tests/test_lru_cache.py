import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from lru_cache import LRUCache


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_LRUCache_1(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        self.assertEqual(cache.get(1), 1)

    def test_LRUCache_2(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.get(1)
        cache.put(3, 3)
        self.assertEqual(cache.get(2), -1)

    def test_LRUCache_3(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.put(1, 3)
        self.assertEqual(cache.get(1), 3)

    def test_LRUCache_4(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.get(1)
        cache.put(3, 3)
        cache.get(2)
        cache.put(4, 4)
        self.assertEqual(cache.get(1), -1)

    def test_LRUCache_5(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.get(1)
        cache.put(3, 3)
        cache.get(2)
        cache.put(4, 4)
        cache.get(1)
        self.assertEqual(cache.get(3), 3)

    def test_LRUCache_6(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.get(1)
        cache.put(3, 3)
        cache.get(2)
        cache.put(4, 4)
        cache.get(1)
        cache.get(3)
        self.assertEqual(cache.get(4), 4)

    def test_LRUCache_7(self):
        cache2 = LRUCache(2)
        cache2.put(1, 1)
        cache2.put(2, 2)
        cache2.put(1, 1)
        self.assertEqual(cache2.get(1), 1)

    def test_LRUCache_8(self):
        cache4 = LRUCache(2)
        cache4.put(1, 1)
        cache4.put(2, 2)
        cache4.put(2, 3)
        self.assertEqual(cache4.get(2), 3)

    def test_LRUCache_9(self):
        cache5 = LRUCache(2)
        cache5.put(1, 1)
        cache5.put(2, 2)
        cache5.put(3, 3)
        cache5.put(4, 4)
        self.assertEqual(cache5.get(1), -1)

    def test_LRUCache_10(self):
        cache5 = LRUCache(2)
        cache5.put(1, 1)
        cache5.put(2, 2)
        cache5.put(3, 3)
        cache5.put(4, 4)
        cache5.get(1)
        self.assertEqual(cache5.get(2), -1)

    def test_LRUCache_11(self):
        cache5 = LRUCache(2)
        cache5.put(1, 1)
        cache5.put(2, 2)
        cache5.put(3, 3)
        cache5.put(4, 4)
        cache5.get(1)
        cache5.get(2)
        self.assertEqual(cache5.get(3), 3)

    def test_LRUCache_12(self):
        cache5 = LRUCache(2)
        cache5.put(1, 1)
        cache5.put(2, 2)
        cache5.put(3, 3)
        cache5.put(4, 4)
        cache5.get(1)
        cache5.get(2)
        cache5.get(3)
        self.assertEqual(cache5.get(4), 4)

    def test_LRUCache_13(self):
        cache6 = LRUCache(2)
        cache6.put(1, 1)
        cache6.put(2, 2)
        cache6.put(1, 1)
        cache6.put(2, 2)
        self.assertEqual(cache6.get(1), 1)

    def test_LRUCache_14(self):
        cache6 = LRUCache(2)
        cache6.put(1, 1)
        cache6.put(2, 2)
        cache6.put(1, 1)
        cache6.put(2, 2)
        cache6.get(1)
        self.assertEqual(cache6.get(2), 2)

    def test_LRUCache_15(self):
        cache = LRUCache(1)
        cache.put(1, 1)
        cache.put(2, 2)
        self.assertEqual(cache.get(1), -1)

    def test_LRUCache_16(self):
        cache = LRUCache(1)
        cache.put(1, 1)
        cache.get(1)
        cache.put(2, 2)
        self.assertEqual(cache.get(1), -1)


if __name__ == '__main__':
    unittest.main()
