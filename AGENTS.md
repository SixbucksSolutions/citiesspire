# CitiesSpire agent instructions

## Iteration workflow

Track work on the CitiesSpire board using the shared localswim V2 CLI as Bot.
Use the standard Terry dev lanes and check the live card before starting or
resuming work.

- **Backlog** holds unscheduled features. Put searchable grouping hashtags in
  each description so related ideas are easy to find.
- **Ready For Work** holds the iterations on deck. Preserve prerequisite links
  here. Check authorization and prerequisites before starting an iteration.
- **In Progress** is the first step of execution. Move the card here **before**
  design, coding, documentation, testing, verification or delegation. Keep it
  here through independent review.
- **Blocked** means an external condition leaves both Terry and Bot unable to
  advance the work, such as waiting for hardware delivery.
- **Needs Terry** means only Terry can unblock unfinished work. State the
  specific decision, access or action needed on the card.
- **Ready For Review (RFR)** means the work is ready to demo. Include the demo
  steps and verification results. Cards awaiting only Terry's review or
  approval belong here.
- **Completed** is Terry's alone. Only Terry can approve a card into Completed.
  Leave completed cards closed.

Keep a [rolling three-iteration plan](docs/iterations.md). After Terry approves
the head, preserve feedback and carryover, advance the remaining two demos and
draw a new third demo from the tagged backlog.

## Live playtests

Terry operates the map. For simulation questions, read the latest complete
records from the [local JSON Lines trace](prototypes/milestones/README.md#live-playtest-traces)
in the playing user's Windows profile. Match the window by session ID and
follow its new run on Restart. Use the displayed sample for a pause and the
committed snapshots for comparisons. Keep playtest traces out of Git.
