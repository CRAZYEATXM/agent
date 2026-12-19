import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from config_parser import parse_config


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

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
        result = parse_config('a=1; b=hello; c=;d=2')
        self.assertEqual(result, {'a': '1', 'b': 'hello', 'c': '', 'd': '2'})

    def test_parse_config_8(self):
        result = parse_config('a=1; b=hello; c=;d=2;')
        self.assertEqual(result, {'a': '1', 'b': 'hello', 'c': '', 'd': '2'})

    def test_parse_config_9(self):
        result = parse_config(' a=1; b=hello; c=;d=2 ')
        self.assertEqual(result, {'a': '1', 'b': 'hello', 'c': '', 'd': '2'})

    def test_parse_config_10(self):
        result = parse_config('a=1; b=hello; c=;d=2;a=3')
        self.assertEqual(result, {'a': '3', 'b': 'hello', 'c': '', 'd': '2'})

    def test_parse_config_11(self):
        with self.assertRaises(ValueError):
            parse_config('a=1; b=hello; c=;d=2;e')

    def test_parse_config_12(self):
        result = parse_config('a=1; b=hello; c=;d=2;a=3; b=world')
        self.assertEqual(result, {'a': '3', 'b': 'world', 'c': '', 'd': '2'})

    def test_parse_config_13(self):
        with self.assertRaises(ValueError):
            parse_config('a=1; b=hello; c=;d=2;a=3; b=world; e')

    def test_parse_config_14(self):
        result = parse_config('a=1; b=hello; c=;d=2;a=3; b=world; c=4')
        self.assertEqual(result, {'a': '3', 'b': 'world', 'c': '4', 'd': '2'})

    def test_parse_config_15(self):
        with self.assertRaises(ValueError):
            parse_config('a=1; b=hello; c=;d=2;a=3; b=world; c=4; e')


if __name__ == '__main__':
    unittest.main()
