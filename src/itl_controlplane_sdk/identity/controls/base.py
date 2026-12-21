"""Generic, domain-agnostic check/controls-engine abstractions.

Built for the scope-governance SC-xx controls (see
the scopes design document's "plugin/base.py" section),
but deliberately independent of scopes: `Check` and `ControlsEngine` are parameterized on a
context type, so the same engine can run any family of checks against any context - a different
kind of compliance control, a suite of smoke tests, anything that produces an `Evidence` record.
"""

from abc import ABC, abstractmethod
from typing import Generic, TypeVar

from itl_controlplane_sdk.models.control import Evidence

ContextT = TypeVar('ContextT')


class Check(ABC, Generic[ContextT]):
    """One automated check: given a context, produce the Evidence of whether it passed."""

    #: The control (or test, or other tracked item) this check's Evidence is recorded against.
    control_id: str

    @abstractmethod
    def run(self, context: ContextT) -> Evidence:
        """Execute the check against context and return the resulting Evidence.

        Must not raise for a failing check - a failing check is a normal Evidence with
        outcome='failed'. Raising is reserved for a genuine error running the check itself
        (e.g. the system under test being unreachable).
        """


class EvidenceSink(ABC):
    """Anything that can persist Evidence - e.g. a ScopeRegistry, or any other register."""

    @abstractmethod
    def record_evidence(self, evidence: Evidence) -> None:
        """Append one evidence record."""


class ControlsEngine(Generic[ContextT]):
    """Runs a collection of Check instances against one context and records their Evidence.

    Reusable across domains: construct one with the Check implementations and the EvidenceSink
    for a given domain (scope governance, or anything else), then call run() per execution.
    """

    def __init__(self, checks: list[Check[ContextT]], sink: EvidenceSink):
        """Store the checks to run and the sink their Evidence is recorded to.

        Args:
            checks: The Check instances this engine can run, in registration order.
            sink: Where each check's Evidence is recorded.
        """
        ids = [check.control_id for check in checks]
        duplicates = {control_id for control_id in ids if ids.count(control_id) > 1}
        if duplicates:
            raise ValueError(f'duplicate control_id(s) registered with this engine: {sorted(duplicates)}')
        self._checks = list(checks)
        self._sink = sink

    @property
    def control_ids(self) -> tuple[str, ...]:
        """Return the control ids this engine can run, in registration order."""
        return tuple(check.control_id for check in self._checks)

    def run(self, context: ContextT, control_ids: list[str] | None = None) -> list[Evidence]:
        """Run every registered check (or only the named ones), record evidence, return the results.

        Args:
            context: Passed unchanged to each check's run().
            control_ids: When given, run only the checks with these ids, in the order given here
                (not registration order) - an unknown id raises. When omitted, every registered
                check runs, in registration order.

        Returns:
            The Evidence of each check that ran, in the order it ran.
        """
        if control_ids is None:
            selected = list(self._checks)
        else:
            by_id = {check.control_id: check for check in self._checks}
            unknown = [control_id for control_id in control_ids if control_id not in by_id]
            if unknown:
                raise ValueError(f'unknown control_id(s) for this engine: {unknown}')
            selected = [by_id[control_id] for control_id in control_ids]

        results = []
        for check in selected:
            evidence = check.run(context)
            self._sink.record_evidence(evidence)
            results.append(evidence)
        return results

    @staticmethod
    def failed(results: list[Evidence]) -> bool:
        """Return True when any of the given results has outcome='failed'."""
        return any(item.outcome == 'failed' for item in results)
