"""Host recording identifiers. Simulation entities use sim_identity instead."""

from uuid import UUID


def trace_identity(value):
    """Read historical v4 recordings and new v7 sessions and restarts."""
    if not isinstance(value, str):
        return False
    try:
        parsed = UUID(value)
    except ValueError:
        return False
    return parsed.version in (4, 7) and str(parsed) == value
