import unittest
from lru_cache import LRUCache


class TestGenerated(unittest.TestCase):
    def test_LRUCache_1(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        self.assertEqual(cache.get(1), 1)

    def test_LRUCache_2(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.put(3, 3)
        self.assertEqual(cache.get(1), -1)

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
        self.assertEqual(cache.get(2), -1)

    def test_LRUCache_5(self):
        cache = LRUCache(0)
        with self.assertRaises(ValueError):
            cache.put(1, 1)

    def test_LRUCache_6(self):
        cache = LRUCache(-1)
        with self.assertRaises(ValueError):
            cache.put(1, 1)

    def test_LRUCache_7(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.get(1)
        cache.put(3, 3)
        cache.get(2)
        cache.put(4, 4)
        self.assertEqual(cache.get(1), -1)

    def test_LRUCache_8(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.get(1)
        cache.put(3, 3)
        cache.get(2)
        cache.put(4, 4)
        cache.get(1)
        self.assertEqual(cache.get(3), 3)

    def test_LRUCache_9(self):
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

    def test_LRUCache_10(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.put(3, 3)
        cache.get(1)
        self.assertEqual(cache.get(2), 2)

    def test_LRUCache_11(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        cache.put(3, 3)
        cache.get(1)
        cache.get(2)
        self.assertEqual(cache.get(3), 3)

    def test_LRUCache_12(self):
        cache = LRUCache(1)
        cache.put(2, 1)
        self.assertEqual(cache.get(2), 1)

    def test_LRUCache_13(self):
        cache = LRUCache(1)
        cache.put(2, 1)
        cache.get(2)
        cache.put(3, 2)
        self.assertEqual(cache.get(2), -1)

    def test_LRUCache_14(self):
        cache = LRUCache(1)
        cache.put(2, 1)
        cache.get(2)
        cache.put(3, 2)
        cache.get(2)
        self.assertEqual(cache.get(3), 2)


if __name__ == '__main__':
    unittest.main()
