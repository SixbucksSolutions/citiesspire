"""Host recording identifiers. Simulation entities use sim_identity instead."""

from uuid import uuid7

from sim_identity import parse_id, typed_id

LEGACY_SCHEMA = "citiesspire.map-run.v1"
SCHEMA = "citiesspire.map-run.v2"


def new_session_id():
    return typed_id("session", uuid7())


def new_run_id():
    return typed_id("run", uuid7())


def trace_identity(value, kind, *, legacy=None):
    """Readers without a schema can recognize either generation by its spelling."""
    if not isinstance(value, str) or kind not in ("session", "run"):
        return False
    bare = "_" not in value
    if legacy is not None and legacy != bare:
        return False
    try:
        parse_id(value, kind, legacy=bare)
        return True
    except ValueError:
        return False


def recording_identity(row):
    """Schema and host identifiers must use one consistent generation."""
    schema = row.get("schema")
    if schema not in (SCHEMA, LEGACY_SCHEMA):
        return False
    return all(
        trace_identity(row.get(kind + "_id"), kind, legacy=schema == LEGACY_SCHEMA)
        for kind in ("session", "run")
    )
