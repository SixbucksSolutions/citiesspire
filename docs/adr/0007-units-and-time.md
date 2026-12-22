# ADR0007 · Use SI units and a 24-hour simulation clock

**Accepted · 2026-12-21 · Client preferences tracked in #0122**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

## Decision

The engine MUST use SI units for physical quantities and a 24-hour clock
for time of day. Clients choose how to display those values. A planner
reading meters and a player reading feet MUST see the same traffic,
including the same braking decisions and arrival times.

### Quantities

- Declare the unit and scale of each quantity in the model and its
  [public contracts](0003-game-logic-messages.md). The model and contracts
  SHOULD use meters for distance, seconds for duration and meters per
  second for speed.
- Preserve exact model representations. For example, [world coordinates](0005-world-elevation.md)
  use meters. The [traffic model](../full-day.md) advances in integer
  millimeters per movement and defines twelve movements per simulated
  second. Document the step duration wherever a quantity uses that scale.
- Convert imported measurements and user edits to the declared scale
  before the engine applies them. Define rounding for inputs that fall
  between representable values. Changing a display preference MUST NOT
  turn a rounded label into a new input.

### Time

Keep the model’s exact tick and substep as the simulation clock. Derive
time of day from the scenario’s time origin and step duration. Use hours
`00` through `23` and retain the day or date when the clock crosses
midnight. A 24-hour clock does not select a time zone.

Elapsed time keeps accumulating across midnight. For example, the
[last Bay Bridge exit](../full-day.md#where-the-trips-went) occurred
1,047,427 movements after the start of the day. At twelve movements per
second, the following labels describe the same event, rounded to
hundredths of a second.

| Quantity | Display |
| --- | --- |
| Time of day | Next day, 00:14:45.58 |
| Elapsed since the run began | 24 h 14 min 45.58 s |
| Elapsed since midnight | 14 min 45.58 s |

Keep host timestamps, benchmark timing and playback speed separate
from [simulation time](../simulation.md#creation-time-and-recording-time).

## Client preferences

Offer **Metric** and **US customary** presets with individual overrides.
Show the actual units beside each choice. Keep 12-hour or 24-hour
display independent of the units preset. A player can use feet for
gaps, miles for trips, mph for speed and a 24-hour clock together.

Apply the chosen units consistently to maps, charts, controls and
reports. Label ambiguous units explicitly, such as US gallons and
Imperial gallons. Format values from the original quantities each time.
Store preferences with the client. They MUST NOT enter simulation saves,
engine messages, authoritative traces or [replay comparisons](../turn-contract.md#bytes-and-time).

## Acceptance checks

1. Pause the same trip and switch units. A 2 m gap reads about 6.56 ft
   and a 7.2 km deck reads about 4.47 mi. Switching back restores the
   original readings without changing any simulation value.
2. Switch distance units at 17:06:56. The time stays 17:06:56. Switching
   only the clock display to 12-hour time gives 5:06:56 PM. Check the
   day and elapsed times at the overnight exit above.
3. Replay identical inputs with different client preferences, including
   a save and restore across midnight. Require byte-identical committed
   turns and the same final ledger. Compare formatted labels separately.

This decision preserves existing recording formats and model precision.
The player settings remain future work under #0122.
