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
        self._borrowed = []

    def add_book(self, book):
        if book.title() in [b.title() for b in self._books]:
            raise ValueError
        self._books.append(book)

    def borrow(self, title):
        if title not in [b.title() for b in self._books]:
            raise ValueError
        if title in [b.title() for b in self._borrowed]:
            raise ValueError
        self._borrowed.append(title)

    def return_book(self, title):
        if title not in [b.title() for b in self._books]:
            raise ValueError
        if title not in [b.title() for b in self._borrowed]:
            raise ValueError
        self._borrowed.remove(title)

    def available(self):
        return [b.title() for b in self._books if b.title() not in [b.title() for b in self._borrowed]]
