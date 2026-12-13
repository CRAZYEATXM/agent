class Book:
    def __init__(self, title, author):
        if not title or not author:
            raise ValueError
        self._title = title
        self._author = author

    def title(self):
        return self._title

    def author(self):
        return self._author


class Library:
    def __init__(self):
        self._books = []

    def add_book(self, book):
        if book in self._books:
            raise ValueError
        self._books.append(book)

    def borrow(self, title):
        for book in self._books:
            if book.title() == title:
                self._books.remove(book)
                return book
        raise ValueError

    def return_book(self, title):
        for book in self._books:
            if book.title() == title:
                self._books.append(book)
                return
        raise ValueError

    def available(self):
        return [book.title() for book in self._books]
