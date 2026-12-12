"""Keep JSON booleans distinct from equal-valued Python numbers."""


def same_boolean_kinds(actual, expected):
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is bool and type(expected) is bool
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            same_boolean_kinds(actual[key], expected[key]) for key in expected
        )
    if isinstance(actual, (list, tuple)) and isinstance(expected, (list, tuple)):
        return len(actual) == len(expected) and all(
            same_boolean_kinds(left, right) for left, right in zip(actual, expected)
        )
    return True
