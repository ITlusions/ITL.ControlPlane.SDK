"""Standalone models for the SDK's itlc-plugin-ecosystem support - no relation to
itl_controlplane_sdk.core.models (ControlPlane resource models); this package is deliberately
light (stdlib only) so importing it never pulls in pydantic/fastapi/pulumi."""

from itl_controlplane_sdk.models.plugin_index import PluginEntry, PluginIndex, PluginRegistry

__all__ = ["PluginEntry", "PluginIndex", "PluginRegistry"]
