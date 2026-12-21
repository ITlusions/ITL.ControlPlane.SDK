"""Scope governance models: a scope tied to exactly one right, the controls that verify it is
used correctly, the measures that implement a control, time-boxed exceptions, and the evidence
each check run produces.

See the scopes design document for the full policy
this models.
"""

from dataclasses import dataclass, field
from datetime import date, datetime

EVIDENCE_OUTCOMES = ('passed', 'failed', 'exception', 'not_measured')


@dataclass(frozen=True)
class Scope(object):
    """A token-carried label tied to exactly one right in exactly one service."""

    name: str
    service: str
    right: str
    owner: str
    allowed_clients: tuple[str, ...] = ()
    grant_groups: tuple[str, ...] = ()
    # None means permanent; a date means the scope must be reviewed/retired by then.
    lifetime: date | None = None

    def __post_init__(self):
        for field_name in ('name', 'service', 'right', 'owner'):
            if not getattr(self, field_name):
                raise ValueError(f'Scope.{field_name} must not be empty')


@dataclass(frozen=True)
class Control(object):
    """An SC-xx control: what is checked, how, and against which guideline(s)."""

    id: str
    description: str
    guideline_refs: tuple[str, ...]
    owner: str | None = None
    measure_method: str | None = None
    frequency: str | None = None

    def __post_init__(self):
        if not self.id:
            raise ValueError('Control.id must not be empty')
        if not self.description:
            raise ValueError('Control.description must not be empty')
        if not self.guideline_refs:
            raise ValueError(f'Control {self.id!r} must reference at least one guideline')


@dataclass(frozen=True)
class Measure(object):
    """A concrete mitigation that implements one control."""

    control_id: str
    description: str
    method: str
    frequency: str

    def __post_init__(self):
        for field_name in ('control_id', 'description', 'method', 'frequency'):
            if not getattr(self, field_name):
                raise ValueError(f'Measure.{field_name} must not be empty')


@dataclass(frozen=True)
class ScopeException(object):
    """A time-boxed, approved exception for one client or scope against one control.

    Named ScopeException (not Exception) to avoid shadowing the builtin; this is the model the
    plan calls "Exception".
    """

    subject: str
    control_id: str
    reason: str
    approver: str
    expires: date

    def __post_init__(self):
        for field_name in ('subject', 'control_id', 'reason', 'approver'):
            if not getattr(self, field_name):
                raise ValueError(f'ScopeException.{field_name} must not be empty')
        if self.expires is None:
            raise ValueError('ScopeException.expires is required: an exception without an end date is not allowed')

    def is_active(self, today: date | None = None) -> bool:
        """Return True when this exception has not yet expired."""
        return self.expires >= (today or date.today())


@dataclass(frozen=True)
class Evidence(object):
    """The result of one run of one control's check."""

    control_id: str
    outcome: str
    source: str
    detail: str = ''
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def __post_init__(self):
        if not self.control_id:
            raise ValueError('Evidence.control_id must not be empty')
        if self.outcome not in EVIDENCE_OUTCOMES:
            raise ValueError(f'Evidence.outcome must be one of {EVIDENCE_OUTCOMES}, got {self.outcome!r}')
        if not self.source:
            raise ValueError('Evidence.source must not be empty')
