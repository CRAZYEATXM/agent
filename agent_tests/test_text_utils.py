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
        self.assertEqual(is_palindrome('No lemon, no melon'), True)

    def test_is_palindrome_3(self):
        self.assertEqual(is_palindrome('Hello, World!'), False)

    def test_is_palindrome_4(self):
        self.assertEqual(is_palindrome(''), True)

    def test_is_palindrome_5(self):
        s1 = '   '
        self.assertEqual(is_palindrome(s1), True)

    def test_is_palindrome_6(self):
        s2 = 'a'
        self.assertEqual(is_palindrome(s2), True)

    def test_is_palindrome_7(self):
        s3 = 'Racecar'
        self.assertEqual(is_palindrome(s3), True)

    def test_is_palindrome_8(self):
        s4 = 'Was it a car or a cat I saw?'
        self.assertEqual(is_palindrome(s4), True)

    def test_is_palindrome_9(self):
        s1 = '12321'
        self.assertEqual(is_palindrome(s1), True)

    def test_is_palindrome_10(self):
        s2 = 'Able was I ere I saw Elba'
        self.assertEqual(is_palindrome(s2), True)

    def test_is_palindrome_11(self):
        s5 = 'No lemon, no melon'
        self.assertEqual(is_palindrome(s5), True)

    def test_is_palindrome_12(self):
        s6 = 'A man, a plan, a canal, Panama'
        self.assertEqual(is_palindrome(s6), True)

    def test_is_palindrome_13(self):
        s7 = 'Hello, World!'
        self.assertEqual(is_palindrome(s7), False)

    def test_word_count_14(self):
        s = 'Hello, World!'
        result = word_count(s)
        self.assertEqual(result, {'Hello': 1, 'World': 1})

    def test_word_count_15(self):
        s = 'The quick brown fox jumps over the lazy dog'
        result = word_count(s)
        self.assertEqual(result, {'The': 1, 'quick': 1, 'brown': 1, 'fox': 1, 'jumps': 1, 'over': 1, 'the': 1, 'lazy': 1, 'dog': 1})

    def test_word_count_16(self):
        s = ''
        result = word_count(s)
        self.assertEqual(result, {})

    def test_word_count_17(self):
        s = 'A man, a plan, a canal, Panama'
        result = word_count(s)
        self.assertEqual(result, {'A': 1, 'man': 1, 'a': 2, 'plan': 1, 'canal': 1, 'Panama': 1})

    def test_word_count_18(self):
        s = 'No lemon, no melon'
        result = word_count(s)
        self.assertEqual(result, {'No': 1, 'lemon': 1, 'no': 1, 'melon': 1})

    def test_word_count_19(self):
        s = 'One word'
        result = word_count(s)
        self.assertEqual(result, {'One': 1, 'word': 1})

    def test_word_count_20(self):
        s = 'Multiple   spaces'
        result = word_count(s)
        self.assertEqual(result, {'Multiple': 1, 'spaces': 1})

    def test_word_count_21(self):
        s = 'Case Insensitive'
        result = word_count(s)
        self.assertEqual(result, {'Case': 1, 'Insensitive': 1})

    def test_word_count_22(self):
        s = 'Special!@#Characters'
        result = word_count(s)
        self.assertEqual(result, {'Special': 1, 'Characters': 1})

    def test_word_count_23(self):
        s = '  Leading and trailing spaces  '
        result = word_count(s)
        self.assertEqual(result, {'Leading': 1, 'and': 1, 'trailing': 1, 'spaces': 1})

    def test_word_count_24(self):
        s = 'Duplicate   words'
        result = word_count(s)
        self.assertEqual(result, {'Duplicate': 1, 'words': 1})

    def test_word_count_25(self):
        s = 'Single'
        result = word_count(s)
        self.assertEqual(result, {'Single': 1})

    def test_word_count_26(self):
        s = '1234567890'
        result = word_count(s)
        self.assertEqual(result, {'1234567890': 1})

    def test_word_count_27(self):
        s = 'With- hyphens'
        result = word_count(s)
        self.assertEqual(result, {'With': 1, 'hyphens': 1})

    def test_word_count_28(self):
        s = 'MixedCASE'
        result = word_count(s)
        self.assertEqual(result, {'MixedCASE': 1})

    def test_word_count_29(self):
        s = 'Numbers123'
        result = word_count(s)
        self.assertEqual(result, {'Numbers123': 1})


if __name__ == '__main__':
    unittest.main()
