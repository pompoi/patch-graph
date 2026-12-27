# Write door prototype: design

Approved 27 Dec 2026.

## Why

To find out whether the rules in the [record format](../../02-record-format.md) hold up when edits clash, wait or go out of date, before the door is connected to anything real.

## Approach

A Python package that stores everything in one SQLite file, with a command line to try it.

| Considered | Why not, or why |
|---|---|
| In memory only | Does not test all-or-nothing writes, and leaves nothing to inspect |
| **Python and SQLite (chosen)** | Real transactions and a log you can open; the storage part is rewritten for Spanner later |
| Spanner emulator | Much more setup, and the rules do not depend on it |

Python because dbt is written in it, so harvesters could call the door directly.

## What it must prove

1. Edits to different fields both land, and edits to the same field clash.
2. A change set applies completely or not at all.
3. Certified objects cannot be changed, repointed or given a new owner without the owner's yes.
4. Editing a reviewed object drops it to draft.
5. A waiting edit that no longer fits cannot be accepted.
6. Nobody can certify or retire a version they have not seen.
7. Rebuilding the graph from the log always gives exactly the current graph, also after thousands of random writes.

## Commands

`submit`, `queue`, `accept`, `decline`, `withdraw`, `show`, `history`, `rebuild`. The user is named with `--as`.

## Left out

- A UI, MCP, the dbt vault, Spanner and team owners.
- Sign-in: `--as` trusts the name it is given.
- An ontology: `schema` is recorded, not checked.
- "Needs re-check" for changes in the vault. It covers links between objects in the graph.

If a rule turns out not to work, it is reported, not changed.

## Details the record format leaves open

The door needs an answer to each of these. They are choices made for the prototype.

| Question | In the prototype |
|---|---|
| Who gives a change set its `id` and `at`? | The door. Object IDs come from the writer |
| Who is a person and who an agent? | The prefix: `person:` or `agent:`. There is no people graph yet |
| What can a field hold? | Text, a number, true or false, or a list. Not an object: use a dotted name such as `target.filter`, so that two writers cannot reach the same value by different names |
| How is a field cleared? | Set it to `null`. A missing field and `null` are the same |
| Do links have an owner and a status? | No. They follow the object they start from |
| What can a link point at? | A live object in the graph, or a `type:` ID, which is not checked because the vault is left out |
| What can a retired object still take? | Nothing |
| Can a new object start as certified? | No. It starts as draft, and a second change set certifies it |
| Whose yes counts when a writer asked to wait and no yes is required? | Any owner of an object it touches, or any person if none has an owner |
| Does a status change count as "something changed" for objects that point there? | No, only edits to content do |
| Who "wrote the current version" for the review rule? | Whoever last edited the content. Marking an object reviewed is not writing it |
