"""Shared rich-based table/status rendering for itlc plugins, plus the `--output table|json`
click option convention. Extracted from itlc_iac's original, plugin-local `_render_table`/
`_status_text` (the first consumer of this pattern, written because this SDK had no equivalent
at the time) so other plugins can reuse it instead of writing their own copy.
"""

import click
from rich.console import Console
from rich.table import Table
from rich.text import Text

OUTPUT_CHOICES = ('table', 'json')

#: fzf's own --color theme string, for a plugin that shells out to fzf for an interactive picker.
FZF_THEME = 'fg:-1,bg:-1,hl:cyan,fg+:bold,bg+:-1,hl+:cyan,info:dim,prompt:magenta,pointer:magenta,marker:magenta'


def render_table(title, columns, rows, styles=None, console=None):
    """Print a rich Table. `styles` is a list of rich style strings/None, one per column."""
    table = Table(title=title)
    styles = styles or [None] * len(columns)
    for column, style in zip(columns, styles):
        table.add_column(column, style=style)
    for row in rows:
        # Pass Text cells through as-is (built by status_text, with its style already applied
        # programmatically) rather than str()-ing them - cell values can legitimately contain
        # literal '[...]' substrings (e.g. a '[secret]' label), which would otherwise be
        # misparsed as Rich markup if they ever went through a markup string instead.
        table.add_row(*(value if isinstance(value, Text) else str(value) for value in row))
    (console or Console()).print(table)


def status_text(value, true_label='yes', false_label='no', true_style=None, false_style=None):
    """Return a rich.text.Text with the style applied directly (not via markup brackets), so a
    literal label like '[secret]' prints as-is instead of being misparsed as a Rich markup tag.
    """
    label = true_label if value else false_label
    style = true_style if value else false_style
    return Text(label, style=style) if style else Text(label)


def output_option(default='table'):
    """A `--output table|json` click.option, factored out so a command doesn't re-declare the
    same choice/default inline. Usage::

        @command.command('stacks')
        @output_option()
        def stacks(output: str) -> None: ...
    """
    return click.option('--output', type=click.Choice(OUTPUT_CHOICES), default=default)
