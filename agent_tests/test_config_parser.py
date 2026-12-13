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
        result = parse_config(' a=1; b=hello ')
        self.assertEqual(result, {'a': '1', 'b': 'hello'})

    def test_parse_config_7(self):
        result = parse_config('a=1;b=hello;c=world')
        self.assertEqual(result, {'a': '1', 'b': 'hello', 'c': 'world'})

    def test_parse_config_8(self):
        with self.assertRaises(ValueError):
            parse_config('a=1; b=hello; =world')

    def test_parse_config_9(self):
        with self.assertRaises(ValueError):
            parse_config('a=1; b=hello; c=world; d=;e=2')

    def test_parse_config_10(self):
        result = parse_config('a=1; b=hello; c=world; d=123;e=456;f=789;g=0')
        self.assertEqual(result, {'a': '1', 'b': 'hello', 'c': 'world', 'd': '123', 'e': '456', 'f': '789', 'g': '0'})

    def test_parse_config_11(self):
        with self.assertRaises(ValueError):
            parse_config('a=1; b=hello; c=world; d=123;e=456;f=789;g=0;h')


if __name__ == '__main__':
    unittest.main()
