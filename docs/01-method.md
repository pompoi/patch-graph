# The method

## Where it comes from

OpenPencil keeps a design document so that an editor UI, AI agents and a CLI can all change it safely. Three properties make that work, according to its documentation:

- **Stable identity.** Every layer has an ID of the form `sessionID:localID`. Each writing process draws its own session number and counts up inside it, so writers never mint the same ID, and a saved ID is never renumbered. ([Document identity](https://openpencil.dev/development/document-identity))
- **One record type.** A saved file is a list of `NodeChange` records, and the same record type is used for the clipboard. ([File format](https://openpencil.dev/reference/file-format))
- **One stream of changes.** Every mutation is announced as an event, and the renderer, undo and collaboration sync are all listeners on that stream. ([Architecture](https://openpencil.dev/development/architecture))

## How the components carry over

| OpenPencil | In a knowledge graph | Fit |
|---|---|---|
| Editor UI | Where people write and review | Same |
| AI chat and MCP | Agents read everything and propose changes | Same, but some edits wait for review |
| CLI | Scripts and harvesters | Same |
| Scene graph | The graph, as current state in a database | Replaced |
| Renderer | Views, search and connected apps, fed by the change stream | Same |
| Undo stack | The change log | History is kept; a correction is a new change set |
| Peer-to-peer sync | Nothing | Everyone writes to one shared store, and `expect` catches clashing edits |
| `.fig` file | Snapshot bundle: the graph or a slice of it, with its ontology version | For export and hand-off, not where the graph lives |

## What a knowledge graph needs that a design tool does not

- **The write door is a component of its own.** It checks each change set, decides whether it applies or waits, and appends it to the log.
- **Source and time on every write.** A design tool needs neither.
- **Disagreement is kept.** In a design the last writer wins. In a knowledge base two conflicting statements both stay, each with its source.
- **Identity has to be decided.** A design tool never asks whether two nodes are the same real-world thing. A knowledge graph does, so merging two objects is itself a recorded change.
- **Two meanings of "event".** Domain events are data in the graph. Change events are notifications about writes. They are separate streams.

## Rules

1. The log is append-only. Nothing in it is edited.
2. A change set applies completely or not at all, and only if every `expect` still holds.
3. The current graph is computed from the log.
4. Fields are added to the ontology, never renamed or renumbered. Every write names the ontology version it was written against.
