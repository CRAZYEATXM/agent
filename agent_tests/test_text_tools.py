import unittest
from text_tools import truncate
from text_tools import *  # noqa: F401,F403


class TestGenerated(unittest.TestCase):
    def test_truncate_1(self):
        with self.assertRaises(ValueError):
            truncate('hello', -1)

    def test_truncate_2(self):
        self.assertEqual(truncate('hello', 3), 'hel...')

    def test_truncate_3(self):
        self.assertEqual(truncate('hello', 5), 'hello')

    def test_truncate_4(self):
        self.assertEqual(truncate('hello', 0), '...')

    def test_truncate_5(self):
        self.assertEqual(truncate('hello', 1), 'h...')

    def test_truncate_6(self):
        self.assertEqual(truncate('hello', 2), 'he...')

    def test_truncate_7(self):
        self.assertEqual(truncate('hello, world!', 5), 'hello...')

    def test_truncate_8(self):
        self.assertEqual(truncate('aaaaa', 2), 'aa...')

    def test_truncate_9(self):
        self.assertEqual(truncate('hello', 100), 'hello')

    def test_truncate_10(self):
        s = 'hello'
        s = truncate(s, 3)
        self.assertEqual(s, 'hel...')

    def test_truncate_11(self):
        s = 'hello'
        s = truncate(s, 5)
        self.assertEqual(s, 'hello')

    def test_truncate_12(self):
        s = 'hello'
        s = truncate(s, 0)
        self.assertEqual(s, '...')

    def test_truncate_13(self):
        s = 'hello'
        s = truncate(s, 1)
        self.assertEqual(s, 'h...')


if __name__ == '__main__':
    unittest.main()
