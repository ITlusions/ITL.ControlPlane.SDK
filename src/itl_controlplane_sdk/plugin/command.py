"""Base class for command plugins."""

import argparse
import logging
import re
import subprocess  # nosec B404 - argv lists only, never a shell
from abc import abstractmethod

from itl_controlplane_sdk.messaging.events.interfaces import EventSource
from itl_controlplane_sdk.plugin.base import cli_name as _cli_name
from itl_controlplane_sdk.plugin.base import usage as _usage


class Plugin(EventSource):
    """A callable command handler implemented by a plugin."""

    @property
    def logger(self) -> logging.Logger:
        """Return a logger named for the plugin's module."""
        return logging.getLogger(type(self).__module__)

    @property
    def cli_name(self) -> str:
        """This CLI's own program name - see plugin.base.cli_name()."""
        return _cli_name()

    def usage(self, *parts: str) -> str:
        """See plugin.base.usage()."""
        return _usage(*parts)

    def token(self, scope: str, name: str | None = None) -> str:
        """Return a valid (auto-refreshed) access token for an `itlc login --scope <scope>`
        session - identical behavior to plugin.base.Plugin.token(), duplicated here (not
        imported as a free function) only because this class's own __call__/run abstract
        contract differs from the Click-based Plugin's; the logic itself - get_token(), and the
        "no session" -> actionable-usage() error translation - must stay identical between the
        two bases, so if one changes, change both.
        """
        from itl_controlplane_sdk.auth import session as _session

        session_name = name or self.cli_name
        try:
            token, _expiry = _session.get_token(session_name, token_type='access', scope=scope)  # nosec B106 - token type selector, not a credential
        except RuntimeError as error:
            raise RuntimeError(
                f"Not logged in for scope {scope!r}; run `{self.usage('login', '--scope', scope)}` first."
            ) from error
        return token

    def completion_parser(self) -> argparse.ArgumentParser | None:
        """Return an argument parser for completion, or None when unsupported."""
        return None

    def get_help(self, commands: list[str]) -> str:
        """Explain a command using its parser without executing it."""
        parser = self.completion_parser()
        if parser is None:
            raise ValueError(f'Help is not available for {type(self).__name__}')
        return self.parser_help(parser, commands)

    @staticmethod
    def parser_help(parser: argparse.ArgumentParser, commands: list[str]) -> str:
        """Return help for a parser and its nested command names."""
        for index, command in enumerate(commands):
            subparsers = next((action for action in parser._actions
                               if isinstance(action, argparse._SubParsersAction)), None)
            if subparsers and command in subparsers.choices:
                description = next((action.help for action in subparsers._choices_actions
                                    if action.dest == command and action.help), None)
                parser = subparsers.choices[command]
                if description and not parser.description:
                    parser.description = description
                continue
            positional = next((action for action in parser._actions
                               if not action.option_strings and not isinstance(action, argparse._SubParsersAction)
                               and action.choices and command in action.choices), None)
            if positional is not None and index == len(commands) - 1:
                return f'{parser.prog} {command}\n\n{parser.format_help()}'
            raise ValueError(f'Unknown command {command!r} for {parser.prog}')
        return parser.format_help()

    @staticmethod
    def native_help(binary: str, commands: list[str]) -> str:
        """Ask an already installed native CLI for command help."""
        if any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', command) for command in commands):
            raise ValueError('Native help accepts command names only')
        try:
            result = subprocess.run([binary, *commands, '--help'], capture_output=True, text=True,  # nosec B603 - argv list, command names validated above
                                    check=False, timeout=10)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f'Native help timed out for {binary}') from error
        if result.returncode or not result.stdout.strip():
            raise RuntimeError(f'Native help failed for {binary} (exit code {result.returncode})')
        return result.stdout

    def complete(self, arguments: list[str], prefix: str) -> list[str]:
        """Suggest arguments without executing the command."""
        help_mode = arguments[:1] == ['get-help']
        if help_mode:
            arguments = arguments[1:]
        parser = self.completion_parser()
        if parser is None:
            return []
        candidates = self.complete_parser(parser, arguments, prefix)
        if not help_mode and not arguments and 'get-help'.startswith(prefix.lower()):
            candidates.append('get-help')
        return sorted(set(candidates))

    @staticmethod
    def complete_parser(parser: argparse.ArgumentParser, arguments: list[str], prefix: str) -> list[str]:
        """Suggest arguments from an argparse parser without parsing or running a command."""
        pending = None
        positional = False
        for word in arguments:
            if pending is not None:
                pending = None
            elif word.startswith('-'):
                name, separator, _ = word.partition('=')
                action = parser._option_string_actions.get(name)
                if action and not separator and action.nargs != 0:
                    pending = action
            else:
                subparsers = next((action for action in parser._actions
                                   if isinstance(action, argparse._SubParsersAction)), None)
                if subparsers and word in subparsers.choices:
                    parser = subparsers.choices[word]
                    positional = False
                else:
                    positional = True
        if pending is not None:
            candidates = pending.choices or []
        elif prefix.startswith('-'):
            name, separator, _ = prefix.partition('=')
            if separator:
                action = parser._option_string_actions.get(name)
                candidates = [f'{name}={choice}' for choice in (action.choices or [])] if action else []
            else:
                candidates = [option for action in parser._actions if action.help != argparse.SUPPRESS
                              for option in action.option_strings]
        else:
            candidates = []
            for action in parser._actions:
                if isinstance(action, argparse._SubParsersAction):
                    candidates.extend(action.choices)
                elif not action.option_strings and not positional and action.choices:
                    candidates.extend(action.choices)
                elif not prefix and action.option_strings and action.help != argparse.SUPPRESS:
                    candidates.extend(action.option_strings)
        return sorted(str(candidate) for candidate in candidates if str(candidate).lower().startswith(prefix.lower()))

    @abstractmethod
    def run(self, arguments: list[str]) -> int | None:
        """Handle command arguments and return an exit code, or None for success."""

    def __call__(self, arguments: list[str]) -> int | None:
        if arguments[:1] == ['get-help']:
            print(self.get_help(arguments[1:]), end='')
            return 0
        return self.run(arguments)
