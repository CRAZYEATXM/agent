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
        lru = LRUCache(2)
        lru.put(1, 1)
        lru.put(2, 2)
        lru.get(1)
        lru.put(1, 3)
        lru.get(2)
        self.assertEqual(lru.get(1), 3)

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
        cache1 = LRUCache(2)
        cache1.put(1, 1)
        cache1.put(2, 2)
        cache2 = LRUCache(2)
        cache2.put(1, 1)
        cache2.put(3, 3)
        self.assertEqual(cache1 == cache2, False)

    def test_LRUCache_8(self):
        cache1 = LRUCache(3)
        cache1.put(1, 1)
        cache1.put(2, 2)
        cache1.put(3, 3)
        cache2 = LRUCache(2)
        cache2.put(1, 1)
        cache2.put(2, 2)
        self.assertEqual(cache1 == cache2, False)

    def test_LRUCache_9(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.put(3, 3)
        self.assertEqual(cache.get(1), -1)

    def test_LRUCache_10(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.get(2)
        cache.put(2, 3)
        self.assertEqual(cache.get(2), 3)

    def test_LRUCache_11(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.get(1)
        cache.put(4, 4)
        self.assertEqual(cache.get(2), -1)

    def test_LRUCache_12(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.get(1)
        cache.put(3, 3)
        cache.get(3)
        cache.put(4, 4)
        self.assertEqual(cache.get(1), -1)

    def test_LRUCache_13(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.get(1)
        cache.put(3, 3)
        cache.get(3)
        cache.put(4, 4)
        cache.get(1)
        self.assertEqual(cache.get(2), -1)


if __name__ == '__main__':
    unittest.main()
