import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from library import Book, Library


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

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

    def test_Book_5(self):
        b = Book('Title!', 'Author@')
        self.assertEqual(b.title(), 'Title!')

    def test_Book_6(self):
        b = Book('Title!', 'Author@')
        b.title()
        self.assertEqual(b.author(), 'Author@')

    def test_Book_7(self):
        b = Book(' Title ', ' Author ')
        self.assertEqual(b.title(), ' Title ')

    def test_Book_8(self):
        b = Book(' Title ', ' Author ')
        b.title()
        self.assertEqual(b.author(), ' Author ')

    def test_Library_9(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        self.assertEqual(library.available(), ['1984'])

    def test_Library_10(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        library.available()
        with self.assertRaises(ValueError):
            library.add_book(Book('1984', 'George Orwell'))

    def test_Library_11(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        library.borrow('1984')
        with self.assertRaises(ValueError):
            library.borrow('1984')

    def test_Library_12(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        library.borrow('1984')
        library.return_book('1984')
        with self.assertRaises(ValueError):
            library.return_book('1984')

    def test_Library_13(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        library.add_book(Book('To Kill a Mockingbird', 'Harper Lee'))
        library.borrow('1984')
        self.assertEqual(library.available(), ['To Kill a Mockingbird'])

    def test_Library_14(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        library.add_book(Book('To Kill a Mockingbird', 'Harper Lee'))
        library.borrow('1984')
        library.return_book('1984')
        self.assertEqual(library.available(), ['1984', 'To Kill a Mockingbird'])

    def test_Library_15(self):
        library = Library()
        library.add_book(Book('1984', 'George Orwell'))
        library.borrow('1984')
        library.return_book('1984')
        library.add_book(Book('To Kill a Mockingbird', 'Harper Lee'))
        library.borrow('To Kill a Mockingbird')
        with self.assertRaises(ValueError):
            library.add_book(Book('To Kill a Mockingbird', 'Harper Lee'))


if __name__ == '__main__':
    unittest.main()
