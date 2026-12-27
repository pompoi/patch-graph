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
