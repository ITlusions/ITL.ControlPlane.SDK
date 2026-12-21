"""Interfaces for objects that emit events and for hooks that handle them."""

import logging
from abc import ABC, abstractmethod
from typing import ClassVar

from itl_controlplane_sdk.messaging.events.bus import Event, EventBus, default_bus

logger = logging.getLogger(__name__)


class EventSource(ABC):
    """An object that emits events; declare every event name it emits in event_names."""

    event_names: ClassVar[frozenset[str]] = frozenset()

    def emit(self, name: str, **payload: object) -> None:
        if self.event_names and name not in self.event_names:
            logger.warning('%s emitted undeclared event %s', type(self).__name__, name)
        default_bus().emit(name, **payload)


class EventHook(ABC):
    """A hook that handles the events listed in subscribed_events."""

    subscribed_events: ClassVar[frozenset[str]] = frozenset()

    @abstractmethod
    def handle(self, event: Event) -> None:
        """Handle one event."""

    def register(self, bus: EventBus) -> None:
        for name in self.subscribed_events:
            bus.subscribe(name, self.handle)
