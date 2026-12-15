import unittest
from text_utils import is_palindrome, word_count


class TestGenerated(unittest.TestCase):
    def test_is_palindrome_1(self):
        self.assertEqual(is_palindrome('A man, a plan, a canal, Panama'), True)

    def test_is_palindrome_2(self):
        self.assertEqual(is_palindrome('No lemon, no melon'), True)

    def test_is_palindrome_3(self):
        self.assertEqual(is_palindrome('Hello, World!'), False)

    def test_is_palindrome_4(self):
        self.assertEqual(is_palindrome(''), True)

    def test_is_palindrome_5(self):
        text = '   '
        self.assertEqual(is_palindrome(text), True)

    def test_is_palindrome_6(self):
        text = '     '
        self.assertEqual(is_palindrome(text), True)

    def test_is_palindrome_7(self):
        text = 'Able, was I saw Elba'
        self.assertEqual(is_palindrome(text), True)

    def test_is_palindrome_8(self):
        text = "Madam, in Eden, I'm Adam"
        self.assertEqual(is_palindrome(text), True)

    def test_is_palindrome_9(self):
        text = 'No lemon, no melon'
        self.assertEqual(is_palindrome(text), True)

    def test_is_palindrome_10(self):
        text = 'Hello, World!'
        self.assertEqual(is_palindrome(text), False)

    def test_is_palindrome_11(self):
        text = ''
        self.assertEqual(is_palindrome(text), True)

    def test_is_palindrome_12(self):
        text = 'Was it a car or a cat I saw?'
        self.assertEqual(is_palindrome(text), True)

    def test_word_count_13(self):
        s = 'Hello, World!'
        result = word_count(s)
        self.assertEqual(result, {'Hello': 1, 'World': 1})

    def test_word_count_14(self):
        s = 'The quick brown fox jumps over the lazy dog'
        result = word_count(s)
        self.assertEqual(result, {'The': 1, 'quick': 1, 'brown': 1, 'fox': 1, 'jumps': 1, 'over': 1, 'the': 1, 'lazy': 1, 'dog': 1})

    def test_word_count_15(self):
        s = ''
        result = word_count(s)
        self.assertEqual(result, {})

    def test_word_count_16(self):
        s = '  The   quick   brown fox  '
        result = word_count(s)
        self.assertEqual(result, {'The': 1, 'quick': 1, 'brown': 1, 'fox': 1})

    def test_word_count_17(self):
        s = 'One word'
        result = word_count(s)
        self.assertEqual(result, {'One': 1, 'word': 1})

    def test_word_count_18(self):
        s = '  Leading and trailing spaces  '
        result = word_count(s)
        self.assertEqual(result, {'Leading': 1, 'and': 1, 'trailing': 1, 'spaces': 1})

    def test_word_count_19(self):
        s = '12345 67890'
        result = word_count(s)
        self.assertEqual(result, {'12345': 1, '67890': 1})

    def test_word_count_20(self):
        s = 'Case INSENSITIVE case insensitive'
        result = word_count(s)
        self.assertEqual(result, {'Case': 1, 'INSENSITIVE': 1, 'case': 1, 'insensitive': 1})


if __name__ == '__main__':
    unittest.main()
