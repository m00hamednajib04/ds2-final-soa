"""SQLite persistence with parameterised queries."""

import sqlite3
from contextlib import closing

from library.models import Book


class BookRepository:
    """Stores books in SQLite."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        with closing(self.conn.cursor()) as cur:
            cur.execute("CREATE TABLE IF NOT EXISTS books (isbn TEXT PRIMARY KEY, title TEXT, copies INT)")

    def add(self, book: Book) -> None:
        """Insert or replace a book."""
        with closing(self.conn.cursor()) as cur:
            cur.execute("INSERT OR REPLACE INTO books VALUES (?, ?, ?)", (book.isbn, book.title, book.copies))

    def get(self, isbn: str) -> Book | None:
        """Fetch a book by ISBN."""
        with closing(self.conn.cursor()) as cur:
            row = cur.execute("SELECT isbn, title, copies FROM books WHERE isbn = ?", (isbn,)).fetchone()
        return Book(*row) if row else None
