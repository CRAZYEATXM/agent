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
        self.assertEqual(b.title(), 'Title')

    def test_Book_4(self):
        b = Book('Title', 'Author')
        self.assertEqual(b.author(), 'Author')

    def test_Library_5(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        self.assertEqual(library.available(), ['1984'])

    def test_Library_6(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        library.available()
        with self.assertRaises(ValueError):
            library.add_book(Book('1984', 'George Orwell'))

    def test_Library_7(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        book = library.borrow('1984')
        self.assertEqual(book.title == '1984' and book.author == 'George Orwell', True)

    def test_Library_8(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        library.available()
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        book = library.borrow('1984')
        with self.assertRaises(ValueError):
            library.return_book('1984')

    def test_Library_9(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        library.add_book(Book('To Kill a Mockingbird', 'Harper Lee'))
        library.borrow('1984')
        self.assertEqual(library.available(), ['To Kill a Mockingbird'])


if __name__ == '__main__':
    unittest.main()
