# ADR0003 · Describe game logic messages in JSON

**Accepted · 2026-12-19 · 1.0 integration target**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

## Decision

We MUST publish a versioned `asyncapi.json` using
[AsyncAPI 3.1.0](https://www.asyncapi.com/docs/reference/specification/v3.1.0)
for the logical exchanges over Windows and Unix pipes and the messaging
plugin. Document what the engine sends and receives, including requests,
replies, read-only events, errors and correlation. Give each transport its
own profile for framing, addressing, delivery, retries and acknowledgments.
For local pipes describe stdin, stdout, message boundaries and process
termination explicitly. A broker is optional.

We MUST maintain **one source** for payloads in versioned
[JSON Schema Draft 2020-12](https://json-schema.org/draft/2020-12)
documents with stable identifiers. Share them with
[OpenAPI](0002-rest-openapi.md). Publish the schemas, valid and invalid
examples, and expected results with each release. Consumers can use the
payload schemas directly without an AsyncAPI runtime.

## Compatibility

OpenAPI's default schema dialect builds on Draft 2020-12. AsyncAPI 3.1.0
lists Draft 7 in its required schema formats. Avoid relying on optional
dialect support. Use the common set of constraints for portable payloads,
generate a Draft 7 representation for AsyncAPI and declare its format as
`application/schema+json;version=draft-07`. Publication MUST fail if a
constraint cannot be represented faithfully. Run the same positive and negative
fixtures through both representations. Never edit generated copies by hand.

## What a schema cannot prove

Document units, turn boundaries, stable IDs, order, failure handling and
version negotiation alongside each exchange. Duplicate JSON keys MUST be
rejected before decoding can discard them. Check wire-level integer tokens
separately.
The engine checks that every required decision has exactly one consistent
result for the active run and batch. Stale or conflicting replies cannot
change a route. Observer failures stay separate from required decisions.

## Fourth plugin test

Give an independent developer the published contracts, fixtures and test
runner. They should be able to add a protocol without editing either the
engine or the rule. Require identical committed turns, including across
restart, and test delayed, reversed, missing and repeated replies. Keep
transport IDs and delivery timing outside the committed bytes.

The [detour prototype](../detour-wire.md) provides a narrow example
and executable fixtures. The release descriptions, generator and network
plugins are future work. AsyncAPI describes the exchanges and leaves the
wire protocol and broker open.
