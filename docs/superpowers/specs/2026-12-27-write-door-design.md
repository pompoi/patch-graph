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

`submit`, `queue`, `accept`, `decline`, `withdraw`, `show`, `history`, `load`, `load-systems`, `orphans`, `rebuild`. The user is named with `--as`, and the directory of people and teams with `--people`.

## Left out

- A UI, MCP, the dbt vault and Spanner.
- Sign-in: `--as` trusts the name it is given.
- The real list of systems: it is read from a JSON file, such as `examples/systems.json`, that another format has to be turned into.
- A real directory: people and teams are read from a JSON file, such as `examples/people.json`.
- An ontology: `schema` is recorded, not checked.
- "Needs re-check" for changes to what a type holds. It covers links between objects in the graph, and types that leave the vault.

If a rule turns out not to work, it is reported, not changed.

## Details the record format leaves open

The door needs an answer to each of these. They are choices made for the prototype.

| Question | In the prototype |
|---|---|
| Who gives a change set its `id` and `at`? | The door. Object IDs come from the writer |
| Who is a person and who an agent? | The prefix: `person:` or `agent:`. With a directory, a person must be in it; agents are not checked against it |
| What if no directory is given? | Every person speaks for themselves, nobody has left, and a team cannot own anything |
| What if a change set asks to wait but nobody could decide it? | It is refused |
| What can a field hold? | Text, a number, true or false, or a list. Not an object: use a dotted name such as `target.filter`, so that two writers cannot reach the same value by different names |
| How is a field cleared? | Set it to `null`. A missing field and `null` are the same |
| Do links have an owner and a status? | No. They follow the object they start from |
| What can a link point at? | A live object in the graph, or a `type:` ID, but not a system or datastore. Types are checked once a dbt manifest has been loaded; before that, any is accepted |
| What can a retired object still take? | Only `restore` |
| Can a new object start as certified? | No. It starts as draft, and a second change set certifies it |
| Whose yes counts when a writer asked to wait and no yes is required? | Whoever speaks for any owner of an object it touches, or any person if none has an owner |
| Does a status change count as "something changed" for objects that point there? | No, only edits to content do |
| Can a review also edit the object? | No. The edit and the review are two change sets |

## What it found

All seven things held for the rules as first written, but the rules themselves had these weak spots, each reproduced with the prototype. All five suggestions were adopted the same day, as decisions 14 to 18, and the prototype follows them.

| # | What could happen | Why | Suggested rule |
|---|---|---|---|
| 1 | Ana makes herself the owner of Bo's draft or reviewed metric, then certifies it | Only certified objects wait, and ownership is a field like any other | Changing the owner of an object that has one always needs that owner's yes |
| 2 | Anyone, agents included, retires a reviewed metric that Bo owns, and nothing can bring it back | Same, and a retired object takes no more changes | Retiring an object that has an owner always needs that owner's yes |
| 3 | Bo certifies a report without knowing that the metric it uses has just changed, and no re-check flag appears | `base` covers the object and its links, not what the links point at | A certification or review says how far into the log its author had read, and fails if anything the object points at has changed since |
| 4 | An agent sets a name to the value it already has, and the real author may then review their own work | Only the last editor is kept from reviewing | Nobody who has edited the object since it was last reviewed or certified can review it, and an edit that changes nothing is refused |
| 5 | A reviewer can never clear "needs re-check" | Read literally, reviewing makes the reviewer the writer of the current version | Say "did not last edit its content". The prototype already reads it this way |

Teams, people who have left and the steward were added later the same day, as decisions 19 to 24, data types as decisions 25 to 27, `restore` as decision 28, and systems and datastores as decisions 29 to 31.

Smaller gaps in the prototype itself, left as they are:

- Linking a certified object to something created after it was certified flags it for re-check at once.
- The re-check flag for a retired target stays until the link is changed, even if the owner certifies again.
- Output cut off by another program, such as `| head -1`, and input that is not valid text end in a Python error. No data is affected.
- `rebuild` does not notice a stored `1` that was damaged into `true`.
- The history tables refuse edits and deletes, but not a deliberate `INSERT OR REPLACE` typed into the database.
- The history of an object can include a link that a declined change set proposed for it, and that was later created elsewhere under the same ID.
- The directory is read afresh for each command, but nothing notices if the file is old or incomplete. Someone missing from it counts as gone, so the steward can act for them.
- If a table is renamed without a `graph_id` and a different table takes its old name in the same commit, the ID silently moves to the new table. `load` only reports the renamed one as new.
- What is loaded is not in the log, so `rebuild` does not check it. Loading again restores it, but not the memory of what went when, nor the last owner the config named.
- If the config names an owner, then stops, an owner set through the door before that counts again.
- A renamed datastore without a `graph_id` whose old name goes to a different one moves the ID, just as for tables.
- A type is matched to a datastore only when the dataset is written exactly as dbt has it.
