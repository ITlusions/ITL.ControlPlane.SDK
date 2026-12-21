"""Mixin that fails a test class when two different test functions carry the same tracking ID."""


class UniqueTrackingIds:
    """Fail before the tests run when one tracking ID belongs to two different test functions.

    A test function inherited from a shared base class is one object, so it counts once and never conflicts with itself.
    """

    @classmethod
    def setUpClass(cls):
        """Check the tracking IDs of the class, then run the rest of the class setup."""
        super().setUpClass()
        owners = {}
        for attribute in dir(cls):
            if not attribute.startswith('test_'):
                continue
            function = getattr(cls, attribute)
            identifier = getattr(function, 'test_id', None)
            if identifier is not None:
                owners.setdefault(identifier, set()).add(function)
        duplicates = sorted(identifier for identifier, functions in owners.items() if len(functions) > 1)
        if duplicates:
            raise AssertionError(f'{cls.__name__} uses tracking ids for more than one test: {", ".join(duplicates)}')
