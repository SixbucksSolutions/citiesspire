"""Shared JSON field checks for recorded turns and portable inputs."""


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def first_field(expected, actual, path=""):
    """Return the first exact structural difference, without numeric rounding."""
    if type(expected) is not type(actual):
        return path, expected, actual
    if isinstance(expected, dict):
        for key in sorted(expected.keys() | actual.keys()):
            name = f"{path}.{key}" if path else key
            if key not in expected or key not in actual:
                return name, expected.get(key), actual.get(key)
            found = first_field(expected[key], actual[key], name)
            if found:
                return found
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            return f"{path}.length", len(expected), len(actual)
        for index, (a, b) in enumerate(zip(expected, actual, strict=True)):
            found = first_field(a, b, f"{path}[{index}]")
            if found:
                return found
    elif expected != actual:
        return path, expected, actual
    return None
