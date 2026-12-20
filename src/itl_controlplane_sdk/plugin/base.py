"""Base class for itlc (ITL Control Plane CLI) command plugins.

Mirrors spotinfo_sdk.plugin.base.Plugin (spot-cli's plugin base class), adapted for itlc's
Click-based dispatch instead of spot-cli's argparse-based one: a plugin's itlc.plugins entry
point must still resolve to an ordinary click.Group/Command (itlc's loader only ever handles
those, with no dependency on this SDK) - this class is purely a convenience base a plugin
package's own module can subclass to build that click.Group with shared conveniences (a
per-plugin logger, wrapping a native CLI's own --help). Click itself already provides argument
completion and help formatting for the resulting Group, so this intentionally does not
reimplement spot-cli's completion_parser()/complete()/parser_help() machinery - that existed
because spot-cli dispatches via argparse, which has no such facility built in.
"""

import logging
import re
import subprocess  # nosec B404 - subprocess module used with fixed commands, no user input
from abc import ABC, abstractmethod

import click


class Plugin(ABC):
    """Base class for an itlc plugin's implementation."""

    @property
    def logger(self) -> logging.Logger:
        """Return a logger named for the plugin's module."""
        return logging.getLogger(type(self).__module__)

    @staticmethod
    def native_help(binary: str, commands: list[str]) -> str:
        """Ask an already-installed native CLI for command help."""
        if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", command) for command in commands):
            raise ValueError("Native help accepts command names only")
        try:
            result = subprocess.run(  # nosec B603 - subprocess call with fixed arguments, no user input
                [binary, *commands, "--help"], capture_output=True, text=True, check=False, timeout=10
            )
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"Native help timed out for {binary}") from error
        if result.returncode or not result.stdout.strip():
            raise RuntimeError(f"Native help failed for {binary} (exit code {result.returncode})")
        return result.stdout

    @abstractmethod
    def build(self) -> click.Group:
        """Return this plugin's click.Group - what its itlc.plugins entry point should expose.

        A plugin module's own entry-point target is this method's *return value*, not a
        Plugin instance, e.g.:

            _plugin = MyPlugin()
            my_group = _plugin.build()

            # pyproject.toml: [project.entry-points."itlc.plugins"]
            #   mything = "my_plugin.plugin:my_group"
        """
