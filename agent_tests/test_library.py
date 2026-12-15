import unittest
from library import Book, Library


class TestGenerated(unittest.TestCase):
    def test_Book_1(self):
        with self.assertRaises(ValueError):
            Book('', 'Author')

    def test_Book_2(self):
        with self.assertRaises(ValueError):
            Book('Title', '')

    def test_Book_3(self):
        b = Book('Title', 'Author')
        self.assertEqual(b.title, 'Title')

    def test_Book_4(self):
        b = Book('Title', 'Author')
        self.assertEqual(b.author, 'Author')

    def test_Book_5(self):
        b = Book('Title!', 'Author')
        self.assertEqual(b.title, 'Title!')

    def test_Book_6(self):
        b = Book('Title!', 'Author')
        self.assertEqual(b.author, 'Author')

    def test_Book_7(self):
        with self.assertRaises(ValueError):
            Book(None, 'Author')

    def test_Book_8(self):
        with self.assertRaises(ValueError):
            Book('Title', None)

    def test_Library_9(self):
        lib = Library()
        lib.add_book(Book('1984', 'George Orwell'))
        self.assertEqual(lib.available(), ['1984'])

    def test_Library_10(self):
        lib = Library()
        lib.add_book(Book('1984', 'George Orwell'))
        lib.available()
        with self.assertRaises(ValueError):
            lib.add_book(Book('1984', 'George Orwell'))

    def test_Library_11(self):
        lib = Library()
        lib.add_book(Book('1984', 'George Orwell'))
        with self.assertRaises(ValueError):
            lib.borrow('1984')

    def test_Library_12(self):
        lib = Library()
        lib.add_book(Book('1984', 'George Orwell'))
        lib.borrow('1984')
        with self.assertRaises(ValueError):
            lib.return_book('1984')

    def test_Library_13(self):
        lib = Library()
        lib.add_book(Book('1984', 'George Orwell'))
        lib.add_book(Book('To Kill a Mockingbird', 'Harper Lee'))
        lib.borrow('1984')
        self.assertEqual(lib.available(), ['To Kill a Mockingbird'])


if __name__ == '__main__':
    unittest.main()
