"""Tracking-ID decorator for test methods: attaches an ID, title, level and area that test registries read."""

import re

ID_PATTERN = re.compile(r'TC-[A-Z]+-\d{3}')
LEVELS = ('basic', 'standard', 'high')


def normalise_number(number):
    """Return a test number as three digits, so 1 becomes 001 and 11 becomes 011."""
    text = str(number)
    if not text.isdigit() or not 1 <= int(text) <= 999:
        raise ValueError(f'test number must be between 1 and 999, got {number!r}')
    return f'{int(text):03d}'


def test_case(*args, level=None, prefix=None, area=None, number=None):
    """Attach a tracking ID, a title, a level and an area to a test method.

    Two call forms are accepted:
        test_case('TC-AREA-NNN', 'title', level='basic'): the chart form, with the identifier given explicitly.
        test_case('title', prefix='TC', area='AREA', number='001', level='basic'): the plugin form, composed from parts.

    Raises:
        ValueError: When the identifier does not match TC-<AREA>-<NNN>, the title is empty, the level is unknown,
            or the number is outside 1 to 999.
    """
    if prefix is None and area is None and number is None:
        if len(args) != 2:
            raise ValueError('the chart form is test_case(identifier, title)')
        identifier, title = str(args[0]), args[1]
        if not ID_PATTERN.fullmatch(identifier):
            raise ValueError(f'test id must match TC-<AREA>-<NNN>: {identifier}')
        prefix, area, number = identifier.split('-')
    else:
        if len(args) not in (1, 2):
            raise ValueError('the plugin form is test_case(title, prefix=..., area=..., number=...)')
        title = args[0]
        if len(args) == 2 and level is None:
            level = args[1]
        prefix = str(prefix).upper()
        area = str(area).upper()
        number = normalise_number(number)
        identifier = f'{prefix}-{area}-{number}'
        if not ID_PATTERN.fullmatch(identifier):
            raise ValueError(f'test id must match TC-<AREA>-<NNN>: {identifier}')
    if not title.strip():
        raise ValueError(f'test {prefix}-{area}-{number} needs a title')
    level = 'basic' if level is None else level
    if level not in LEVELS:
        raise ValueError(f'test {prefix}-{area}-{number} has unknown level {level}')

    def mark(function):
        function.test_id = identifier
        function.test_title = title
        function.test_level = level
        function.test_prefix = prefix
        function.test_area = area
        function.test_number = number
        return function

    return mark
