import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from text_utils import is_palindrome, word_count


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_is_palindrome_1(self):
        self.assertEqual(is_palindrome('A man, a plan, a canal, Panama'), True)

    def test_is_palindrome_2(self):
        self.assertEqual(is_palindrome('Hello, World!'), False)

    def test_is_palindrome_3(self):
        self.assertEqual(is_palindrome(''), True)

    def test_is_palindrome_4(self):
        self.assertEqual(is_palindrome('No lemon, no melon'), True)

    def test_is_palindrome_5(self):
        self.assertEqual(is_palindrome('Was it a car or a cat I saw?'), True)

    def test_is_palindrome_6(self):
        self.assertEqual(is_palindrome('Not a palindrome'), False)

    def test_is_palindrome_7(self):
        self.assertEqual(is_palindrome('Able , was I saw Elba'), True)

    def test_is_palindrome_8(self):
        self.assertEqual(is_palindrome('Able , was I saw Elba!'), True)

    def test_is_palindrome_9(self):
        self.assertEqual(is_palindrome('A man, a plan, a canal, Panama!'), True)

    def test_is_palindrome_10(self):
        self.assertEqual(is_palindrome('No lemon, no melon!'), True)

    def test_is_palindrome_11(self):
        self.assertEqual(is_palindrome('Not a palindrome!'), False)

    def test_word_count_12(self):
        s = 'Hello, World!'
        result = word_count(s)
        self.assertEqual(result, {'Hello': 1, 'World': 1})

    def test_word_count_13(self):
        s = ''
        result = word_count(s)
        self.assertEqual(result, {})

    def test_word_count_14(self):
        s = 'One word'
        result = word_count(s)
        self.assertEqual(result, {'One': 1, 'word': 1})

    def test_word_count_15(self):
        s = 'Case insensitive'
        result = word_count(s)
        self.assertEqual(result, {'Case': 1, 'insensitive': 1})

    def test_word_count_16(self):
        s = 'Multiple   spaces'
        result = word_count(s)
        self.assertEqual(result, {'Multiple': 1, 'spaces': 1})

    def test_word_count_17(self):
        s = 'Punctuation, like: commas, and; semicolons; and periods.'
        result = word_count(s)
        self.assertEqual(result, {'Punctuation': 1, 'like': 1, 'commas': 1, 'and': 2, 'semicolons': 1, 'periods': 1})

    def test_word_count_18(self):
        s = 'Numbers12345  67890'
        result = word_count(s)
        self.assertEqual(result, {'Numbers12345': 1, '67890': 1})

    def test_word_count_19(self):
        s = '  Leading and trailing spaces  '
        result = word_count(s)
        self.assertEqual(result, {'Leading': 1, 'and': 1, 'trailing': 1, 'spaces': 1})

    def test_word_count_20(self):
        s = 'Duplicate   words   '
        result = word_count(s)
        self.assertEqual(result, {'Duplicate': 1, 'words': 1})

    def test_word_count_21(self):
        s = 'CamelCaseWord'
        result = word_count(s)
        self.assertEqual(result, {'CamelCaseWord': 1})


if __name__ == '__main__':
    unittest.main()
