"""Interface for itlc plugin installation sources - identical shape to
spotinfo_sdk.plugin.source.PluginSource, so itlc's plugin_manager.py can mirror spot-cli's
GitSource/RegistrySource implementations exactly.
"""

from abc import ABC, abstractmethod

from itl_controlplane_sdk.models.plugin_index import PluginEntry, PluginIndex


class PluginSource(ABC):
    """Describes how to install a plugin distribution."""

    @abstractmethod
    def requirement(self, index: PluginIndex, entry: PluginEntry) -> tuple[str, list[str]]:
        """Return the pip requirement and any extra pip arguments."""
