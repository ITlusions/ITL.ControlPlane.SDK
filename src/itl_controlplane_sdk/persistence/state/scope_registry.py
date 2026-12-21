"""Repository contract for the scope governance register: scopes, controls, exceptions and
evidence. The concrete implementation (e.g. a database) lives in the consuming plugin, not here -
see spot-cli-scopes.
"""

from abc import ABC, abstractmethod

from itl_controlplane_sdk.models.control import Control, Evidence, Scope, ScopeException


class ScopeRegistry(ABC):
    """Reads and writes the scope governance register."""

    @abstractmethod
    def list_scopes(self) -> tuple[Scope, ...]:
        """Return every registered scope."""

    @abstractmethod
    def get_scope(self, name: str) -> Scope | None:
        """Return one scope by name, or None when it is not registered."""

    @abstractmethod
    def list_controls(self) -> tuple[Control, ...]:
        """Return every registered control."""

    @abstractmethod
    def get_control(self, control_id: str) -> Control | None:
        """Return one control by id, or None when it is not registered."""

    @abstractmethod
    def record_evidence(self, evidence: Evidence) -> None:
        """Append one evidence record for a control run."""

    @abstractmethod
    def open_exceptions(self, control_id: str | None = None) -> tuple[ScopeException, ...]:
        """Return the exceptions still active today, optionally filtered to one control."""

    @abstractmethod
    def add_exception(self, exception: ScopeException) -> None:
        """Register a new, approved exception."""

    @abstractmethod
    def link_control_test(self, control_id: str, test_id: str) -> None:
        """Record that the automated test `test_id` (a `TC-<AREA>-<NNN>` tracking id, see
        `itl_controlplane_sdk.core.testing.case`) verifies `control_id`. One control can be linked to several
        tests and vice versa; linking the same pair twice is a no-op.
        """

    @abstractmethod
    def list_tests_for_control(self, control_id: str) -> tuple[str, ...]:
        """Return the tracking ids of the tests that verify one control."""

    @abstractmethod
    def list_controls_for_test(self, test_id: str) -> tuple[str, ...]:
        """Return the ids of the controls that one test verifies."""
