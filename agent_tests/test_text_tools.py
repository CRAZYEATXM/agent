import unittest
from text_tools import truncate
from text_tools import *  # noqa: F401,F403


class TestGenerated(unittest.TestCase):
    def test_truncate_1(self):
        with self.assertRaises(ValueError):
            truncate('example', -1)

    def test_truncate_2(self):
        self.assertEqual(truncate('example', 10), 'example')

    def test_truncate_3(self):
        self.assertEqual(truncate('example', 1), 'e...')

    def test_truncate_4(self):
        self.assertEqual(truncate('a', 1), 'a')

    def test_truncate_5(self):
        self.assertEqual(truncate('', 10), '')

    def test_truncate_6(self):
        self.assertEqual(truncate('example', 100), 'example')

    def test_truncate_7(self):
        self.assertEqual(truncate('example', 4), 'exam...')

    def test_truncate_8(self):
        self.assertEqual(truncate('example', 3), 'exa...')

    def test_truncate_9(self):
        self.assertEqual(truncate('example', 2), 'ex...')


if __name__ == '__main__':
    unittest.main()
