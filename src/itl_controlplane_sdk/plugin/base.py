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
import os
import re
import subprocess  # nosec B404 - subprocess module used with fixed commands, no user input
from abc import ABC, abstractmethod
from typing import Callable

import click

CLI_NAME_ENV = "ITLC_CLI_NAME"
DEFAULT_CLI_NAME = "itlc"


def cli_name() -> str:
    """This CLI's own program name, as a user should type it - "itlc" by default, overridable
    via ITLC_CLI_NAME. A module-level function (not just the Plugin.cli_name property below) so
    a plugin's free-standing click commands - built without subclassing Plugin at all, as
    several plugins in this repo currently do - can still avoid hardcoding the literal string
    "itlc" in their own help text/error messages.
    """
    return os.environ.get(CLI_NAME_ENV, DEFAULT_CLI_NAME)


def usage(*parts: str) -> str:
    """Build a "<cli_name> <parts...>" usage hint for help text or error messages, e.g.
    usage("plugins", "install", "arm") -> "itlc plugins install arm" (or whatever CLI_NAME_ENV
    overrides it to) - so that string isn't hand-assembled with the literal "itlc" at each call
    site.
    """
    return " ".join((cli_name(), *parts))


def event_name(plugin: str, suffix: str) -> str:
    """Build one "<plugin>.<suffix>" event name, e.g. event_name("argocd", "invoked") ->
    "argocd.invoked" - the one place that spells out this convention, instead of every plugin
    hand-writing its own "myplugin.invoked"-style constants.
    """
    return f"{plugin}.{suffix}"


class EventNames:
    """Generates a plugin's "<plugin>.<suffix>" event-name constants and the matching
    event_names frozenset (EventSource's own class attribute) from one list of suffixes,
    instead of a plugin hand-writing each as a separate module-level constant.

    Usage::

        EVENTS = EventNames("argocd", "invoked", "completed", "binary_installed")
        EVENTS.INVOKED            # "argocd.invoked"
        EVENTS.BINARY_INSTALLED   # "argocd.binary_installed"
        EVENTS.names              # frozenset({"argocd.invoked", "argocd.completed", ...})

    The produced strings are unchanged from the hand-written convention they replace, so
    switching a plugin to this helper never changes what's actually emitted on the wire - only
    how the constant is authored.
    """

    def __init__(self, plugin: str, *suffixes: str) -> None:
        self.plugin = plugin
        for suffix in suffixes:
            setattr(self, suffix.upper(), event_name(plugin, suffix))
        self.names = frozenset(event_name(plugin, suffix) for suffix in suffixes)


def passthrough_command(binary: str, name: str, run: Callable[[list], int | None]) -> click.Command:
    """Build a click.Command that forwards every argument after `name` unchanged to a native
    CLI's own subcommand, via `run([name, *rest])` - e.g. `itlc argocd app <rest...>` running
    the real `argocd app <rest...>`. `--help` on the resulting command shows the native binary's
    own help (not this CLI's), since every argument including `--help` is forwarded verbatim.

    Shared by any plugin that wraps a native CLI command-for-command (argocd, tailscale, ...)
    instead of each plugin building its own near-identical closure factory.
    """

    @click.command(name, context_settings={"ignore_unknown_options": True, "help_option_names": []},
                    add_help_option=False)
    @click.argument("rest", nargs=-1, type=click.UNPROCESSED)
    def _command(rest: tuple[str, ...]) -> None:
        raise SystemExit(run([name, *rest]))

    _command.__doc__ = f"Run `{binary} {name}` (see `{usage(binary, name, '--help')}`)."
    return _command


class Plugin(ABC):
    """Base class for an itlc plugin's implementation."""

    @property
    def logger(self) -> logging.Logger:
        """Return a logger named for the plugin's module."""
        return logging.getLogger(type(self).__module__)

    @property
    def cli_name(self) -> str:
        """This CLI's own program name - see the module-level cli_name() function."""
        return cli_name()

    def usage(self, *parts: str) -> str:
        """See the module-level usage() function."""
        return usage(*parts)

    def token(self, scope: str, name: str | None = None) -> str:
        """Return a valid (auto-refreshed) access token for an `itlc login --scope <scope>`
        session, so a plugin that needs to call another service with the user's own identity
        doesn't have to call itl_controlplane_sdk.auth.session.get_token itself and translate
        its "no session" RuntimeError into something actionable. `name` is the itlc session
        name, defaulting to this CLI's own name (see cli_name()) - the same default `itlc
        login` itself uses when no --name is given.

        Raises RuntimeError with a message telling the user exactly which command logs them in
        (via usage()) when no session exists yet for this scope, instead of letting the
        underlying "No CLI session named ...; log in first" leak through unexplained.
        """
        from itl_controlplane_sdk.auth import session as _session

        session_name = name or self.cli_name
        try:
            token, _expiry = _session.get_token(session_name, token_type="access", scope=scope)  # nosec B106 - token type selector, not a credential
        except RuntimeError as error:
            raise RuntimeError(
                f"Not logged in for scope {scope!r}; run `{self.usage('login', '--scope', scope)}` first."
            ) from error
        return token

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
