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
        if book in self.books:
            raise ValueError
        self.books.append(book)

    def borrow(self, title):
        if title not in self.books or title in self.borrowed:
            raise ValueError
        self.borrowed[title] = True

    def return_book(self, title):
        if title not in self.books or title not in self.borrowed:
            raise ValueError
        del self.borrowed[title]

    def available(self):
        return [book.title for book in self.books if book.title not in self.borrowed]
