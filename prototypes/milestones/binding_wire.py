"""Bounded prototype transport for trusted detour rules; no engine dependency.

The host commits a validated batch in request order, never arrival order.
Correlation and transport failures remain outside simulation records.
"""

import copy
import json
from collections.abc import Callable
from concurrent.futures import CancelledError
from dataclasses import asdict
from uuid import UUID, uuid7

from detour import Decision, Observation
from sim_identity import entity_id

SCHEMA = "citiesspire.detour.v1"
MAX_ITEMS = 4096
MAX_BYTES = 4 * 1024 * 1024
TIMEOUT = 5.0
MAX_NUMBER = 2147483647
_ENVELOPE = {"schema", "run", "batch", "operation", "model", "items"}
_OBSERVATION = {
    "vehicle_id",
    "slot",
    "tick",
    "report_tick",
    "known_blocked",
    "surface_count",
    "freeway_count",
    "city_feed",
}


class WireError(ValueError):
    """Stable diagnostics without leaking child output or provider errors."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def _invalid(message: str):
    raise WireError("invalid", message)


def _fields(value, fields: set[str]):
    if type(value) is not dict or set(value) != fields:
        _invalid("Unexpected object fields")


def _number(value, minimum=0):
    if type(value) is not int or not minimum <= value <= MAX_NUMBER:
        _invalid("Expected bounded integer")


def _uuid(value, version: int):
    if type(value) is not str:
        _invalid("Expected canonical UUID")
    try:
        parsed = UUID(value)
    except ValueError, AttributeError, TypeError:
        _invalid("Expected canonical UUID")
        return
    if str(parsed) != value or parsed.version != version:
        _invalid("Expected canonical UUID")


def _observation(value):
    _fields(value, _OBSERVATION)
    _uuid(value["vehicle_id"], 4)
    for field in ("slot", "surface_count", "freeway_count"):
        _number(value[field])
    _number(value["tick"], 1)
    if value["report_tick"] is not None:
        _number(value["report_tick"])
    if type(value["known_blocked"]) is not bool or value["city_feed"] is not None:
        _invalid("Expected boolean blockage and null city feed")


def _route(value):
    if type(value) is not str or value not in ("surface", "freeway"):
        _invalid("Expected surface or freeway route")


def _reason(value):
    if (
        type(value) is not str
        or not 1 <= len(value) <= 160
        or not value.strip()
        or any(not 32 <= ord(char) <= 126 for char in value)
    ):
        _invalid("Expected nonblank printable ASCII reason of at most 160 characters")


def request_id(observation: Observation) -> str:
    """The same fork has the same identity across runs and transports."""
    if type(observation) is not Observation:
        _invalid("Expected detour observation")
    # Validate before asdict: unsupported feeds can themselves be cyclic objects.
    _observation({name: getattr(observation, name) for name in _OBSERVATION})
    return entity_id(
        0, "fork", (observation.vehicle_id, observation.tick), world="detour-v1"
    )


def _envelope(value):
    _fields(value, _ENVELOPE)
    if value["schema"] != SCHEMA:
        _invalid("Unsupported wire schema")
    _uuid(value["run"], 7)
    _number(value["batch"], 1)
    operation = value["operation"]
    model = value["model"]
    if type(operation) is not str or type(model) is not str:
        _invalid("Unsupported operation or model")
    if not (
        (operation == "decide" and model in ("stock.v1", "limit0.v1"))
        or (operation == "observe" and model == "observer.v1")
    ):
        _invalid("Unsupported operation or model")
    if type(value["items"]) is not list or len(value["items"]) > MAX_ITEMS:
        _invalid("Expected at most 4096 items")


def _request(value):
    _envelope(value)
    ids = set()
    for item in value["items"]:
        deciding = value["operation"] == "decide"
        _fields(item, {"id", "observation"} if deciding else {"id", "event"})
        _uuid(item["id"], 4)
        if item["id"] in ids:
            _invalid("Duplicate request identity")
        ids.add(item["id"])
        if deciding:
            _observation(item["observation"])
            observation = Observation(**item["observation"])
            expected = request_id(observation)
        else:
            event = item["event"]
            _fields(event, {"vehicle_id", "tick", "route", "reason"})
            _uuid(event["vehicle_id"], 4)
            _number(event["tick"], 1)
            _route(event["route"])
            _reason(event["reason"])
            expected = entity_id(
                0, "fork", (event["vehicle_id"], event["tick"]), world="detour-v1"
            )
        if item["id"] != expected:
            _invalid("Request identity does not match fork")


def _encode(value) -> bytes:
    try:
        encoded = json.dumps(value, allow_nan=False, ensure_ascii=True).encode("utf-8")
    except TypeError, ValueError, RecursionError:
        _invalid("Expected bounded JSON object")
        return b""
    if len(encoded) > MAX_BYTES:
        _invalid("Wire message exceeds byte limit")
    return encoded


def _pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            _invalid("Duplicate JSON object key")
        value[key] = item
    return value


def _decode(data: bytes) -> dict:
    if len(data) > MAX_BYTES:
        _invalid("Wire message exceeds byte limit")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs)
    except (UnicodeError, ValueError, RecursionError) as error:
        if isinstance(error, WireError):
            raise
        raise WireError("invalid", "Expected one UTF-8 JSON object") from None
    if type(value) is not dict:
        _invalid("Expected one UTF-8 JSON object")
    return value


def node_exchange(request: dict) -> dict:
    """Compatibility default; load the replaceable stdio plugin only when used."""
    from binding_stdio import StdioTransport

    return StdioTransport()(request)


class Session:
    """One sequential host generation; explicit retries always get a new batch."""

    def __init__(self, exchange: Callable[[dict], dict] = node_exchange, *, stop=None):
        self.exchange = exchange
        self.stop = stop
        self.restart()

    def restart(self):
        self.run = str(uuid7())
        self._batch = 0

    def _call(self, items: list[dict], operation: str, model: str) -> list[dict]:
        self._batch += 1
        request = {
            "schema": SCHEMA,
            "run": self.run,
            "batch": self._batch,
            "operation": operation,
            "model": model,
            "items": items,
        }
        _request(request)
        _encode(request)
        outgoing = copy.deepcopy(request)
        if self.stop is not None and self.stop.is_set():
            raise CancelledError
        try:
            reply = self.exchange(outgoing)
        except WireError:
            raise
        except TimeoutError:
            raise WireError("timeout", "Rule transport exceeded deadline") from None
        except Exception:  # noqa: BLE001 - injected transports have arbitrary error types
            raise WireError("runtime", "Rule transport failed") from None
        _envelope(reply)
        _encode(reply)
        if reply["run"] != request["run"] or reply["batch"] != request["batch"]:
            raise WireError("stale", "Reply does not match active run and batch")
        if any(reply[key] != request[key] for key in ("schema", "operation", "model")):
            _invalid("Reply does not echo request envelope")
        expected = {item["id"]: item for item in items}
        accepted = {}
        for item in reply["items"]:
            deciding = operation == "decide"
            _fields(item, {"id", "route", "reason"} if deciding else {"id", "seen"})
            _uuid(item["id"], 4)
            if item["id"] not in expected:
                raise WireError("unknown", "Reply contains an unknown identity")
            if deciding:
                _route(item["route"])
                _reason(item["reason"])
            else:
                _route(item["seen"])
                if item["seen"] != expected[item["id"]]["event"]["route"]:
                    _invalid("Observer did not echo observed route")
            if item["id"] in accepted and accepted[item["id"]] != item:
                raise WireError("conflict", "Reply contains conflicting duplicates")
            accepted[item["id"]] = item
        if set(accepted) != set(expected):
            raise WireError("missing", "Reply is missing required identities")
        return [accepted[item["id"]] for item in items]

    def decide(
        self, observations: list[Observation], model: str = "stock.v1"
    ) -> list[Decision]:
        # Invalid inputs are attempts too; _call increments before validation.
        if type(observations) is not list or len(observations) > MAX_ITEMS:
            self._batch += 1
            _invalid("Expected a list of at most 4096 observations")
        try:
            items = [
                {"id": request_id(item), "observation": asdict(item)}
                for item in observations
            ]
        except WireError:
            self._batch += 1
            raise
        return [
            Decision(item["route"], item["reason"])
            for item in self._call(items, "decide", model)
        ]

    def observe(self, observation: Observation, decision: Decision) -> str:
        try:
            identity = request_id(observation)
            if type(decision) is not Decision:
                _invalid("Expected detour decision")
            _route(decision.route)
            _reason(decision.reason)
        except WireError:
            self._batch += 1
            raise
        event = {
            "vehicle_id": observation.vehicle_id,
            "tick": observation.tick,
            "route": decision.route,
            "reason": decision.reason,
        }
        result = self._call(
            [{"id": identity, "event": event}], "observe", "observer.v1"
        )
        return result[0]["seen"]
