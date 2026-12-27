# Decisions

Newest last. Times are Europe/Copenhagen.

| # | Date | Decision | Why |
|---|---|---|---|
| 1 | 2026-12-27 13:24 | The work graph has three layers: systems and datastores, data, domain knowledge | Each layer has one kind of writer and one rate of change |
| 2 | 2026-12-27 13:32 | Add people and teams as a graph that threads through all three layers | Ownership and certification need something to point at |
| 3 | 2026-12-27 13:32 | The top layer points only at data types plus filters, never at single rows | It couples to a few hundred stable objects and stays small |
| 4 | 2026-12-27 13:32 | Links point down only; the data layer is split into types and rows; the top layer holds definitions, commitments and artefacts; trust is a status plus evidence; the systems layer is harvested | See [three-layer graph](03-three-layer-graph.md) |
| 5 | 2026-12-27 13:42 | The record format is a sparse patch | The record is the diff, so an agent's edit can be reviewed and applied as a patch |
| 6 | 2026-12-27 14:28 | An edit to a certified object by someone who is not its owner waits as a proposal; the certified version stays in force | A certified definition should not change under the people relying on it |
| 7 | 2026-12-27 15:00 | This repository covers the method for both graphs, and is private | The work graph and the chat graph are two uses of one design |
| 8 | 2026-12-27 15:40 | Only edits to certified objects wait. An edit to a reviewed object applies at once and drops it to draft | Owners' queues stay short, and "reviewed" stays different from "certified" |
| 9 | 2026-12-27 15:40 | The log holds events (proposed, applied, rejected), and a change set is never edited | The log stays append-only, declined edits are kept, and the review queue reads the same stream as everything else |
| 10 | 2026-12-27 15:40 | `expect` decides whether an edit still fits; `base` must match only when a change speaks for the whole object | Two people editing different fields still both land, but nobody certifies or retires a version they have not seen |
| 11 | 2026-12-27 15:40 | "Needs re-check" is a computed flag beside the status | A vault change should not remove the owner's protection from everything built on it |
| 12 | 2026-12-27 15:40 | A link counts as part of the object it starts from, and the owner is a field on the object | Otherwise a certified metric could be repointed or given a new owner without its owner's yes |
| 13 | 2026-12-27 15:40 | A waiting change set needs one owner's yes; one that needs more is refused and split | Simplest rule that works; approval by several owners can be added later |
| 14 | 2026-12-27 16:52 | Changing the owner of an object that has one always needs that owner's yes, whatever its status. Adds to 8 | Otherwise anyone could take over a draft and certify it |
| 15 | 2026-12-27 16:52 | Retiring an object that has an owner always needs that owner's yes. Adds to 8 | A retired object takes no more changes, so a mistake cannot be undone |
| 16 | 2026-12-27 16:52 | A change set says how far into the log its author had read (`seen`), and a review or certification fails if something the object points at has changed since | `base` covers the object and its links, not what they point at |
| 17 | 2026-12-27 16:52 | Nobody who has edited an object since it was last reviewed or certified can review it, and an edit that changes nothing is refused | Otherwise a trivial edit by someone else lets the author review their own work |
| 18 | 2026-12-27 16:52 | Whoever last edited the content cannot review it, but setting a status is not an edit | Otherwise a reviewer could never clear "needs re-check" |
| 19 | 2026-12-27 17:41 | Any one member speaks for a team, and never an agent | One yes keeps the queue moving, and the log says who gave it |
| 20 | 2026-12-27 17:41 | When an owner has left, a member of a team they were on speaks for them; a named steward speaks only when nobody else can | The people nearest the work decide, and nothing is stuck for good |
| 21 | 2026-12-27 17:41 | People, teams and who has left are loaded from the company directory, never written through the door | Anyone who could mark an owner as gone could take over their objects |
| 22 | 2026-12-27 17:41 | An owner who has left stays the owner until someone hands the object over; until then it is flagged | Nothing changes hands without a recorded change |
| 23 | 2026-12-27 17:41 | A log entry says on whose behalf a yes or no was given (`for`) | The directory changes, so the log has to keep who was entitled at the time |
| 24 | 2026-12-27 17:41 | One person who speaks for several owners can decide a change set that needs them all. Adjusts 13 | Splitting it would only ask the same person twice |
| 25 | 2026-12-27 18:44 | A data type's ID is the first name its table had. After a rename, `graph_id` in the table's dbt meta keeps it | Readable without a lookup, and a rename does not break every link to it |
| 26 | 2026-12-27 18:44 | The list of types is loaded from dbt, and the door refuses links to types that are not in it | The vault is the data layer's own write door, and a mistyped ID should not get in |
| 27 | 2026-12-27 18:44 | A type that disappears is flagged on whatever points at it, together with the types that appeared at the same time | A forgotten `graph_id` looks like a type going and another coming |
| 28 | 2026-12-27 19:12 | A retired object can be restored under its old ID, as a draft, with its owner's yes. Adjusts 15 | A mistake should not cost the ID, the history and every link; coming back certified would vouch for something nobody has looked at |
| 29 | 2026-12-27 19:33 | What systems and datastores exist is loaded from the config; what people say about them goes through the write door, under the same ID. Adjusts 4 | What exists is true whether or not anyone approves it, while a description needs a name, a reason and a history |
| 30 | 2026-12-27 19:33 | A fact the config gives, the owner included, can only be changed in the config | Two places to change one fact would drift apart |
| 31 | 2026-12-27 19:33 | Which datastore holds a type is worked out from the dataset in dbt, and nothing links to a datastore through the door | It is already known, and a link written by hand would go stale |
