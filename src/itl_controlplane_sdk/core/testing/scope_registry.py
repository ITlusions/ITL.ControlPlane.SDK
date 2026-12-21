"""In-memory ScopeRegistry for tests: a real, working implementation of the contract (not a mock),
so a test exercises the same read/write behaviour any real implementation must provide.
"""

from itl_controlplane_sdk.models.control import Control, Evidence, Scope, ScopeException
from itl_controlplane_sdk.persistence.state.scope_registry import ScopeRegistry
from itl_controlplane_sdk.core.testing.case import ID_PATTERN


class InMemoryScopeRegistry(ScopeRegistry):
    """Keeps scopes, controls, exceptions and evidence in plain dicts/lists for the life of the process."""

    def __init__(self, scopes=(), controls=()):
        self._scopes = {scope.name: scope for scope in scopes}
        self._controls = {control.id: control for control in controls}
        self._exceptions: list[ScopeException] = []
        self._evidence: list[Evidence] = []
        self._control_tests: set[tuple[str, str]] = set()

    def list_scopes(self) -> tuple[Scope, ...]:
        return tuple(self._scopes.values())

    def get_scope(self, name: str) -> Scope | None:
        return self._scopes.get(name)

    def list_controls(self) -> tuple[Control, ...]:
        return tuple(self._controls.values())

    def get_control(self, control_id: str) -> Control | None:
        return self._controls.get(control_id)

    def record_evidence(self, evidence: Evidence) -> None:
        self._evidence.append(evidence)

    def evidence_for(self, control_id: str) -> tuple[Evidence, ...]:
        """Return every evidence record for one control, oldest first - test-only convenience, not part of the contract."""
        return tuple(item for item in self._evidence if item.control_id == control_id)

    def open_exceptions(self, control_id: str | None = None) -> tuple[ScopeException, ...]:
        active = [item for item in self._exceptions if item.is_active()]
        if control_id is not None:
            active = [item for item in active if item.control_id == control_id]
        return tuple(active)

    def add_exception(self, exception: ScopeException) -> None:
        self._exceptions.append(exception)

    def link_control_test(self, control_id: str, test_id: str) -> None:
        if not ID_PATTERN.fullmatch(test_id):
            raise ValueError(f'test id must match TC-<AREA>-<NNN>: {test_id!r}')
        self._control_tests.add((control_id, test_id))

    def list_tests_for_control(self, control_id: str) -> tuple[str, ...]:
        return tuple(sorted(test_id for linked_control, test_id in self._control_tests if linked_control == control_id))

    def list_controls_for_test(self, test_id: str) -> tuple[str, ...]:
        return tuple(sorted(control_id for control_id, linked_test in self._control_tests if linked_test == test_id))
