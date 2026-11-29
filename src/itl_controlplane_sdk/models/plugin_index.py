"""Schema for the itlc plugin index metadata.json."""

from typing import TypedDict


class PluginRegistry(TypedDict, total=False):
    package: str


class PluginEntry(TypedDict, total=False):
    """One installable plugin listed in the index."""

    name: str
    distribution: str
    version: str
    path: str
    description: str
    registry: PluginRegistry


class PluginIndex(TypedDict, total=False):
    """The plugin index: repository URL and the plugins it lists."""

    schemaVersion: int
    repository: str
    plugins: list[PluginEntry]
