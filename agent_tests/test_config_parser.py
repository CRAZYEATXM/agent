import unittest
from config_parser import parse_config


class TestGenerated(unittest.TestCase):
    def test_parse_config_1(self):
        result = parse_config('')
        self.assertEqual(result, {})

    def test_parse_config_2(self):
        result = parse_config('a=1;b=hello')
        self.assertEqual(result, {'a': '1', 'b': 'hello'})

    def test_parse_config_3(self):
        result = parse_config('a=1; b=hello;')
        self.assertEqual(result, {'a': '1', 'b': 'hello'})

    def test_parse_config_4(self):
        result = parse_config('a=1; b=hello;a=2')
        self.assertEqual(result, {'a': '2', 'b': 'hello'})

    def test_parse_config_5(self):
        with self.assertRaises(ValueError):
            parse_config('a=1; b=hello; c')

    def test_parse_config_6(self):
        result = parse_config('a = 1; b = hello')
        self.assertEqual(result, {'a': '1', 'b': 'hello'})

    def test_parse_config_7(self):
        result = parse_config('a=1; b=hello; c=world')
        self.assertEqual(result, {'a': '1', 'b': 'hello', 'c': 'world'})

    def test_parse_config_8(self):
        result = parse_config('a=1; b=hello; c = ')
        self.assertEqual(result, {'a': '1', 'b': 'hello', 'c': ''})

    def test_parse_config_9(self):
        result = parse_config('a=1; b=hello; c =123')
        self.assertEqual(result, {'a': '1', 'b': 'hello', 'c': '123'})

    def test_parse_config_10(self):
        result = parse_config('a=1; b=hello; c = 123; d=456')
        self.assertEqual(result, {'a': '1', 'b': 'hello', 'c': '123', 'd': '456'})

    def test_parse_config_11(self):
        with self.assertRaises(ValueError):
            parse_config('a=1; b=hello; c =123; d')


if __name__ == '__main__':
    unittest.main()
