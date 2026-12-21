"""Synchronous, in-process event bus for command plugins and the CLI."""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


class EventName:
    CLI_STARTED = 'cli.started'
    CLI_FINISHED = 'cli.finished'
    PLUGIN_LOADED = 'plugin.loaded'
    PLUGIN_BEFORE_RUN = 'plugin.before_run'
    PLUGIN_AFTER_RUN = 'plugin.after_run'
    RUN_COMMAND = 'command.run'
    PLUGIN_FAILED = 'plugin.failed'
    PLUGIN_INSTALLED = 'plugin.installed'
    PLUGIN_INSTALL_FAILED = 'plugin.install_failed'
    PLUGINS_INDEX_LOADED = 'plugins.index_loaded'
    HOOK_REGISTRATION_FAILED = 'hook.registration_failed'
    CLUSTER_CREATED = 'cluster.created'
    CLUSTER_DESTROYED = 'cluster.destroyed'
    CLUSTER_CHART_DEPLOYED = 'cluster.chart_deployed'
    CLUSTER_CHART_FAILED = 'cluster.chart_failed'
    CLUSTER_CHART_SKIPPED = 'cluster.chart_skipped'
    DOKS_CREATED = 'doks.created'
    DOKS_CONTEXT_MISMATCH = 'doks.context_mismatch'
    OIDC_SESSION_CREATED = 'oidc.session_created'
    OIDC_SESSION_REMOVED = 'oidc.session_removed'
    OIDC_LOGIN_FAILED = 'oidc.login_failed'
    OIDC_TOKEN_ISSUED = 'oidc.token_issued'  # nosec B105 - event name, not a credential
    OIDC_CONTEXT_CREATED = 'oidc.context_created'
    ACCESS_PERMISSIONS_CHECKED = 'access.permissions_checked'


@dataclass(frozen=True)
class Event:
    name: str
    payload: Mapping[str, object] = field(default_factory=dict)


Handler = Callable[[Event], None]


class EventBus:
    """Calls handlers in subscription order; a failing handler is logged and does not stop the others."""

    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = {}

    def subscribe(self, name: str, handler: Handler) -> None:
        self._handlers.setdefault(name, []).append(handler)

    def unsubscribe(self, name: str, handler: Handler) -> None:
        self._handlers.get(name, []).remove(handler)

    def emit(self, name: str, **payload: object) -> None:
        event = Event(name, dict(payload))
        for handler in list(self._handlers.get(name, [])):
            try:
                handler(event)
            except Exception:
                logger.exception('event handler failed for %s', name)


_default_bus = EventBus()


def default_bus() -> EventBus:
    """Return the process-wide event bus shared by the CLI and its plugins."""
    return _default_bus
