"""Interface for persisting the CLI's state snapshot."""

from abc import ABC, abstractmethod
from collections.abc import Callable


class StateStore(ABC):
    """Persists a state snapshot; update must apply the change atomically."""

    @abstractmethod
    def load(self) -> dict:
        """Return the current snapshot, or an empty snapshot when none exists."""

    @abstractmethod
    def save(self, snapshot: dict) -> None:
        """Replace the stored snapshot."""

    @abstractmethod
    def update(self, change: Callable[[dict], dict]) -> dict:
        """Load, apply change, and save the result as one atomic step; return the new snapshot."""
