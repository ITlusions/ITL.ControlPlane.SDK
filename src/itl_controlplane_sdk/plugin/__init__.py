"""itlc plugin ecosystem support - Plugin base class and PluginSource interface.

Deliberately lightweight (click + stdlib only - no pydantic/fastapi/pulumi) so that depending
on this submodule specifically, e.g. `from itl_controlplane_sdk.plugin import Plugin`, never
pulls in the rest of this SDK's heavier optional extras.
"""

from itl_controlplane_sdk.plugin.base import EventNames, Plugin, cli_name, event_name, passthrough_command, usage
from itl_controlplane_sdk.plugin.source import PluginSource

__all__ = ["EventNames", "Plugin", "PluginSource", "cli_name", "event_name", "passthrough_command", "usage"]
