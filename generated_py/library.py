class Book:
    def __init__(self, title, author):
        if not title or not author:
            raise ValueError
        self.title = title
        self.author = author

    def title(self):
        return self.title

    def author(self):
        return self.author


class Library:
    def __init__(self):
        self.books = []
        self.borrowed = {}

    def add_book(self, book):
        if book.title in (b.title for b in self.books):
            raise ValueError
        self.books.append(book)

    def borrow(self, title):
        if title not in (b.title for b in self.books):
            raise ValueError
        if title in self.borrowed:
            raise ValueError
        self.borrowed[title] = True

    def return_book(self, title):
        if title not in (b.title for b in self.books):
            raise ValueError
        if title not in self.borrowed:
            raise ValueError
        del self.borrowed[title]

    def available(self):
        return [b.title for b in self.books if b.title not in self.borrowed]
