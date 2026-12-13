import unittest
from text_utils import is_palindrome, word_count


class TestGenerated(unittest.TestCase):
    def test_is_palindrome_1(self):
        s = 'A man, a plan, a canal, Panama'
        self.assertEqual(is_palindrome(s), True)

    def test_is_palindrome_2(self):
        s = 'No lemon, no melon'
        self.assertEqual(is_palindrome(s), True)

    def test_is_palindrome_3(self):
        s = 'Hello, World!'
        self.assertEqual(is_palindrome(s), False)

    def test_is_palindrome_4(self):
        s = ''
        self.assertEqual(is_palindrome(s), True)

    def test_is_palindrome_5(self):
        s = 'Able , was I saw Elba'
        self.assertEqual(is_palindrome(s), True)

    def test_is_palindrome_6(self):
        s = 'Was it a car or a cat I saw?'
        self.assertEqual(is_palindrome(s), True)

    def test_is_palindrome_7(self):
        s = 'Able, was I saw Elba'
        self.assertEqual(is_palindrome(s), True)

    def test_is_palindrome_8(self):
        s = 'Able,, was I saw Elba'
        self.assertEqual(is_palindrome(s), True)

    def test_word_count_9(self):
        s = 'Hello, World!'
        result = word_count(s)
        self.assertEqual(result, {'Hello': 1, 'World': 1})

    def test_word_count_10(self):
        s = 'The quick brown fox jumps over the lazy dog'
        result = word_count(s)
        self.assertEqual(result, {'The': 1, 'quick': 1, 'brown': 1, 'fox': 1, 'jumps': 1, 'over': 1, 'the': 1, 'lazy': 1, 'dog': 1})

    def test_word_count_11(self):
        s = ''
        result = word_count(s)
        self.assertEqual(result, {})

    def test_word_count_12(self):
        s = 'A man, a plan, a canal, Panama'
        result = word_count(s)
        self.assertEqual(result, {'A': 1, 'man': 1, 'a': 2, 'plan': 1, 'canal': 1, 'Panama': 1})

    def test_word_count_13(self):
        s = 'No lemon, no melon'
        result = word_count(s)
        self.assertEqual(result, {'No': 1, 'lemon': 1, 'no': 1, 'melon': 1})

    def test_word_count_14(self):
        s = 'Hello, Hello, World!'
        result = word_count(s)
        self.assertEqual(result, {'Hello': 2, 'World': 1})

    def test_word_count_15(self):
        s = 'One, two, three, four, five, six, seven, eight, nine, ten'
        result = word_count(s)
        self.assertEqual(result, {'One': 1, 'two': 1, 'three': 1, 'four': 1, 'five': 1, 'six': 1, 'seven': 1, 'eight': 1, 'nine': 1, 'ten': 1})

    def test_word_count_16(self):
        s = 'A man, a plan, a canal, Panama, A man, a plan, a canal, Panama'
        result = word_count(s)
        self.assertEqual(result, {'A': 2, 'man': 2, 'a': 4, 'plan': 2, 'canal': 2, 'Panama': 2})


if __name__ == '__main__':
    unittest.main()
