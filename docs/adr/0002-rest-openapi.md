# ADR0002 · Publish the REST interface as OpenAPI

**Accepted · 2026-12-19 · 1.0 integration target**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

## Decision

The REST plugin MUST ship with a versioned, machine-readable `openapi.json`.
Use [OpenAPI 3.2.1](https://spec.openapis.org/oas/v3.2.1.html) as the
initial specification baseline. The CitiesSpire API MUST be versioned
separately from the OpenAPI format. Keep the description in source control and
publish it with the corresponding engine release.

Describe operations, stable operation IDs, authentication requirements,
parameters, bodies, status codes, errors and examples. Reference the
[shared message schemas](0003-game-logic-messages.md) for game logic
inputs and outputs. Supply a bundled artifact for offline tools.

## Why

An integrator should be able to discover operations and build a client
without reading our implementation or adopting our language. HTTP handlers
translate requests into the same game logic messages used by the other
plugins. Only the engine validates a decision against simulation state,
orders it and commits it. HTTP success and simulation commitment MUST be
distinguishable if work is asynchronous.

## Release checks

- Resolve every reference offline and validate the document, examples,
  actual requests and responses, including documented failures.
- Exercise a client built from the published description. Prove it produces
  the same committed turns as the other transports for equivalent inputs.
- Review compatibility on each change. Version breaking changes explicitly
  and publish migration guidance. Check tool support before changing dialects.

This sets the contract requirement. No endpoint, authentication scheme,
HTTP framework or server is implemented by this decision.
