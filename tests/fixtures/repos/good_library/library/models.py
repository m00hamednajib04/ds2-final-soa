"""Domain models."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Book:
    """A catalogue entry."""

    isbn: str
    title: str
    copies: int = 1


@dataclass
class Member:
    """A library member."""

    member_id: int
    name: str
    loans: list[str] = field(default_factory=list)

    @property
    def loan_count(self) -> int:
        """Number of active loans."""
        return len(self.loans)


class Notifier(ABC):
    """Notification port."""

    @abstractmethod
    def notify(self, member: Member, message: str) -> None:
        """Send a message to a member."""


class MemoryNotifier(Notifier):
    """In-memory notifier used by tests."""

    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    def notify(self, member: Member, message: str) -> None:
        """Record the message."""
        self.sent.append((member.member_id, message))
