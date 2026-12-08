"""Lending service."""

from library.models import Member, Notifier
from library.repository import BookRepository


class LoanError(Exception):
    """Raised when a loan is not possible."""


class LendingService:
    """Coordinates loans between members and the catalogue."""

    MAX_LOANS = 3

    def __init__(self, books: BookRepository, notifier: Notifier) -> None:
        self.books = books
        self.notifier = notifier

    def lend(self, member: Member, isbn: str) -> None:
        """Lend a book if available and the member is below the loan limit."""
        book = self.books.get(isbn)
        if book is None:
            raise LoanError(f"unknown book {isbn}")
        if member.loan_count >= self.MAX_LOANS:
            raise LoanError("loan limit reached")
        member.loans.append(isbn)
        self.notifier.notify(member, f"You borrowed {book.title}")

    def titles(self, isbns: list[str]) -> list[str]:
        """Return known titles for a list of ISBNs."""
        return [b.title for b in (self.books.get(i) for i in isbns) if b is not None]
