import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from text_tools import truncate
from text_tools import *  # noqa: F401,F403


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_truncate_1(self):
        with self.assertRaises(ValueError):
            truncate('hello', -1)

    def test_truncate_2(self):
        self.assertEqual(truncate('hello', 3), 'hel...')

    def test_truncate_3(self):
        self.assertEqual(truncate('hello', 5), 'hello')

    def test_truncate_4(self):
        self.assertEqual(truncate('hello', 1), 'h...')

    def test_truncate_5(self):
        self.assertEqual(truncate('hello', 10), 'hello')

    def test_truncate_6(self):
        self.assertEqual(truncate('hello world', 2), 'he...')

    def test_truncate_7(self):
        self.assertEqual(truncate('', 5), '')

    def test_truncate_8(self):
        self.assertEqual(truncate('hello', 100), 'hello')

    def test_truncate_9(self):
        self.assertEqual(truncate('hello', 2), 'he...')

    def test_truncate_10(self):
        self.assertEqual(truncate('hello', 4), 'hell...')


if __name__ == '__main__':
    unittest.main()
