# CitiesSpire

CitiesSpire is an open-source city planning game for Windows. Build a city, follow
the people who live there, and see who benefits from a change to the street network
or a new municipal service.

**Project stage — vision and design.** The first playable experiment is still open.

## What happens when the bridge backs up?

Drivers with live navigation discover a shortcut through a residential street.
The bridge queue shrinks. Now the neighborhood bus runs late. Would publishing
better traffic data help, or just send more drivers past the school?

That's the kind of question we want players to investigate. Change the city,
watch people respond, then look at trip times, neighborhood traffic and the
municipal budget to decide whether the change was worth it.

## What we're building toward

- **A familiar city builder.** Take inspiration from the ease of building and
  modding in the original *Cities: Skylines*. Give players direct tools to lay
  out streets, inspect a problem and try another design.
- **A city that reacts.** Drivers can change lanes, reconsider routes and act on
  different information. A decision that helps one commuter can delay hundreds
  of other people.
- **A large, detailed simulation.** Aim for one million residents and useful
  work across 16 or more physical CPU cores. Measure how much city a single
  modern PC can sustain before committing to distributed compute.
- **An engine people can change.** Give modders, universities and planners the
  same extension points the built-in models use. A different theory of driver
  behavior should be something you can plug in and test.

## How we'll learn

Get the smallest playable version of an idea in front of the player quickly.
Watch what they try, what they enjoy and what they can't explain. Keep the
findings, example cities and useful measurements. Throw away a prototype or
change direction whenever playtesting gives us a better idea.

## Design notes

| Question | Where to start |
| --- | --- |
| What does the city gain by sharing live traffic data? | [Traffic, navigation and municipal investment](docs/traffic.md) |
| When would another machine actually help? | [Simulation and compute](docs/simulation.md) |
| How could I replace a model and debug my version? | [Modding and diagnostics](docs/modding.md) |

## License and mod support

CitiesSpire is [MIT licensed](LICENSE). You're welcome to use, study, modify
and build on it. The license includes the warranty disclaimer.

**Use mods and custom builds at your own risk.** We take responsibility for
investigating defects in the stock game and its documented extension points.
Mod authors and users are responsible for changes they make, conflicts between
mods and damage to saves caused by those changes.
