import pytest

from library.models import Book, MemoryNotifier, Member
from library.repository import BookRepository
from library.service import LendingService, LoanError


@pytest.fixture
def service():
    repo = BookRepository()
    repo.add(Book("111", "Dune"))
    repo.add(Book("222", "Emma"))
    return LendingService(repo, MemoryNotifier())


def test_lend_records_loan_and_notifies(service):
    member = Member(1, "Amira")
    service.lend(member, "111")
    assert member.loans == ["111"]
    assert service.notifier.sent == [(1, "You borrowed Dune")]


def test_unknown_book_rejected(service):
    with pytest.raises(LoanError):
        service.lend(Member(2, "Sami"), "999")


def test_loan_limit(service):
    member = Member(3, "Ines", loans=["a", "b", "c"])
    with pytest.raises(LoanError):
        service.lend(member, "111")


def test_titles(service):
    assert service.titles(["111", "x", "222"]) == ["Dune", "Emma"]
