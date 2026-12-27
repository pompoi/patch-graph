# Record format

Every write is a **change set**: one or more sparse **changes** that apply together or not at all. What happens to a change set is written to the **log**, one entry per event. The log is the truth, and the current graph is computed from it.

```
change_set  { id, by, via, at, seen, reason, schema }
change      { id, op, kind, from, to, base, set, expect, change_set }
log         { seq, event, change_set, by, for, at, reason }
```

None of the three is edited once written.

## Change set: one per write

| Field | Meaning |
|---|---|
| `id` | Its own ID, such as `cs:91` |
| `by` | Person or agent; people come from the [directory](#who-speaks-for-an-owner) |
| `via` | `ui`, `mcp`, `cli` or `harvest` |
| `at` | When it was written |
| `seen` | The last log entry its author had read; required when it sets a status to `reviewed` or `certified` |
| `reason` | One line on why; always required |
| `schema` | Ontology version it was written against |

## Change: one per object touched

| Field | Meaning | Example |
|---|---|---|
| `id` | The object this changes; never reused | `7f3a:12` |
| `op` | `create`, `set`, `retire` or `restore`; nothing is deleted | `set` |
| `kind` | On create only: what the object is | `metric`, or `link:uses` |
| `from`, `to` | On a link's create only: its two ends | `7f3a:12` to `type:hub_customer` |
| `base` | Object version it was written against; not on create | `7` |
| `set` | Only the fields being changed | `target.filter = recordings_28d > 0` |
| `expect` | What the writer saw in those fields; not on create | `target.filter = recordings_30d > 0` |
| `change_set` | The write it belongs to | `cs:91` |

## Log: one entry per event

| Field | Meaning |
|---|---|
| `seq` | Its place in the log, given by the door |
| `event` | `proposed`, `applied` or `rejected` |
| `change_set` | The change set it is about |
| `by` | Who caused it: the author, or whoever accepted or declined |
| `for` | The owners who did not say yes or no themselves but had it said for them, by whoever decided or by the author; empty when there are none |
| `at` | When it happened |
| `reason` | Why; required on `rejected` |

A change set that applies at once gets one entry, `applied`. One that waits gets `proposed`, and later `applied` or `rejected`. Its state is its latest entry, and `pending` means that entry is `proposed`.

The current graph is the changes of every `applied` entry, in `seq` order. The change stream is the log as it grows, so the review queue sees waiting change sets and everything else sees applied ones.

## Example

Someone tightens the filter on a metric from 30 days to 28. The names are made up.

```json
{
  "change_set": {
    "id": "cs:91",
    "by": "person:frederik",
    "via": "ui",
    "at": "2026-12-27T13:40:00Z",
    "seen": 411,
    "reason": "Align with the four-week reporting cycle",
    "schema": "3"
  },
  "changes": [
    {
      "id": "7f3a:12",
      "op": "set",
      "base": 7,
      "set":    { "target.filter": "recordings_28d > 0" },
      "expect": { "target.filter": "recordings_30d > 0" },
      "change_set": "cs:91"
    }
  ]
}
```

If the metric is a draft, or the author owns it, the log gets one entry:

```json
{ "seq": 412, "event": "applied", "change_set": "cs:91", "by": "person:frederik", "at": "2026-12-27T13:40:01Z" }
```

If the metric is certified and someone else owns it, the log gets two, with other writes in between:

```json
{ "seq": 412, "event": "proposed", "change_set": "cs:91", "by": "person:frederik", "at": "2026-12-27T13:40:01Z" }
{ "seq": 430, "event": "applied",  "change_set": "cs:91", "by": "person:owner",    "at": "2026-12-27T15:05:00Z" }
```

If that owner has left and a teammate accepts instead, the second entry says so:

```json
{ "seq": 430, "event": "applied", "change_set": "cs:91", "by": "person:teammate", "for": ["person:owner"], "at": "2026-12-27T15:05:00Z" }
```

## What the door checks

Each check answers a different question.

- **`expect`: does this edit still fit?** It names every field in `set`, with `null` for a field that had no value. It may also name other fields the edit relies on. Every value must match the current graph.
- **`base`: did the writer see the whole object as it is now?** It must match the current version when the change speaks for the whole object: `retire`, `restore`, or setting `status` to `reviewed` or `certified`. On any other change it is only recorded, so a reviewer can see what has changed since.
- **Does a new or restored link lead somewhere?** Both ends must exist and not be retired, and a [data type](03-three-layer-graph.md#ids-for-data-types) must be in the vault.
- **`seen`: did the writer see what the object points at?** It is checked when a change sets `status` to `reviewed` or `certified`. Nothing the object points at may have had its content changed after that log entry.

An edit that changes nothing is refused: every field in `set` must differ from `expect`. The one exception is setting `reviewed` or `certified` again, which clears a re-check.

An object is at version 1 when created. Each applied change set that touches it adds one.

The checks run twice: when a change set is written, and again when a waiting one is accepted.

- **Fails when written:** the door refuses it and returns the current values. Nothing is logged.
- **Fails when accepted:** it cannot be accepted. It shows as outdated and stays pending until it is declined or withdrawn; a corrected version is a new change set. "Outdated" is computed, not logged.

## When a change set waits

A change set applies at once, unless its author does not [speak for the owner](#who-speaks-for-an-owner) and it does one of these:

- touches a certified object
- sets an object's `status` to `certified`
- changes the `owner` of an object that has one
- retires or restores an object that has an owner

Then it waits, and the current version stays in force until the owner accepts or declines. The author can also withdraw it, which is logged as `rejected` by the author.

```mermaid
stateDiagram-v2
  [*] --> applied: no other owner has to say yes
  [*] --> proposed: another owner has to say yes
  proposed --> applied: accepted for the owner and the checks still hold
  proposed --> rejected: declined for the owner, or author withdraws
```

- **One person decides.** One yes is enough. A change set that needs a yes for several owners is refused and has to be split, unless one person speaks for all of them.
- **A writer can ask to wait.** Anyone can have a change set held as `proposed` even when it could apply at once. Whoever speaks for the object's owner decides, or any person if it has no owner.

## Who speaks for an owner

An owner is a person or a team. The first of these that applies decides who can say yes for it:

| The owner is | Who speaks for it |
|---|---|
| A person who is here | Only they do |
| A team | Any one member who is here |
| A person who has left | Any one member, still here, of a team they were on |
| Anyone else: a team with no members left, someone who left without a team, or an ID the directory does not know | The steward |

- **People, teams and who has left come from the company directory.** It is loaded, never edited through the door: anyone who could mark an owner as gone could take over their objects.
- **For someone who has left, the directory must keep the teams they were on.** Many directories drop them when an account is closed, and then everything falls to the steward.
- **The steward is one person or team, named beside the directory.** They can act only when nobody else can. If nobody speaks for an owner, not even the steward, the change set is refused.
- **Being away is not leaving.** If something cannot wait for one person, a team should own it.
- **Leaving changes nothing in the graph.** The person stays the owner, and the object is flagged "needs a new owner". The flag is computed, like "needs re-check", and handing the object over clears it.
- **An agent never speaks for anyone**, and someone who has left can no longer write or decide.
- **A new owner must be in the directory and still here.**
- **Who speaks is looked up when the yes is given.** The log keeps the answer in `for`, so history can be read without knowing who was on which team that day.

## What is loaded instead

Three lists are loaded rather than written, so they are not in the log: people and teams, [data types](03-three-layer-graph.md#ids-for-data-types), and [systems and datastores](03-three-layer-graph.md#systems-and-datastores). Each has a source that already decides what is true, with a history of its own.

People can still describe a system or datastore with ordinary change sets, with these differences:

- `create` uses the ID and the kind from the config, and is refused for anything not in it.
- `set` cannot touch a field the config gives, though `expect` may name one.
- The owner in the config counts as the owner, ahead of an `owner` set through the door.
- `retire` and `restore` follow the config: a description can be retired only when the thing is gone, and restored only when it is back.

## Links count as part of the object they start from

What a metric points at is part of what it means. So creating, changing or retiring a link touches the object at its `from` end: it adds a version to that object, waits if that object is certified, and drops it to draft if it is reviewed. The object at the `to` end is not touched, so anyone can link a report to a certified metric.

## Retiring and restoring

A retired object keeps its ID and history but takes no changes, except `restore`:

- **It comes back as a draft**, under the same ID, with the fields it had. This follows from applying it, so the change carries only `id`, `op` and `base`.
- **Its own links come back with it**, unless they were retired separately. Those need a `restore` of their own, which can be in the same change set.
- **Its `successor` is cleared**, since nothing replaces it any more. Links that were moved to the successor stay there.
- **What points at it stays flagged** "needs re-check" until someone reviews or certifies that object again.
- **Restoring counts as an edit**, so whoever restored it cannot also review it.

`create` still refuses an ID that has ever been used.

## Status

`status` is an ordinary field, changed by ordinary change sets.

| Status | Who sets it | What an edit does to it |
|---|---|---|
| `draft` | Every object starts here | Stays draft |
| `reviewed` | A person who did not make the last edit to its content, nor any edit since it was last reviewed or certified | Applies at once and drops it to draft |
| `certified` | Whoever speaks for the owner | Needs the owner's yes, so it stays certified |

- **Owner is a field on the object.** It names a person or a team. Handing an object over always needs the current owner's yes. Anyone can claim an object that has no owner. An object with no owner cannot be certified.
- **The drop to draft is a rule, not a record.** It follows from applying the edit, so the log needs no extra entry.
- **"Needs re-check" is a flag, not a status.** It is computed for reviewed and certified objects: something the object points at has changed since its status was last set, a data type it points at has left the vault, what the config says about it has changed, or its evidence no longer holds. A certified object that needs a re-check is still certified and still protected. Setting the same status again clears the flag.

## Design choices

- **Sparse patch, not full version.** Each change carries only the fields it sets. Two people editing different fields both land, and the record is itself the diff, which makes an agent's edit reviewable. The "latest full version" of every object falls out as the current-state tables.
- **Two levels.** `by`, `at` and `reason` sit on the change set, so a write that touches a metric and its link is reviewed and applied as one unit.
- **Events, not a state field.** A state on the change set would have to be edited when the owner decides, and the log is never edited.
- **Four operations.** Nothing is deleted, and what is retired can be restored. Merging two objects is a `retire` that sets `successor` to the one that remains.
- **Links are objects.** A link has its own ID, with `from` and `to` fixed at creation.
- **Order comes from the log.** `seq` is given by the door, so history never depends on anyone's clock.

## Alternatives considered

How a change is written:

| | Full version | Sparse patch (chosen) | Statement |
|---|---|---|---|
| Two people edit different fields at once | Second one overwrites or is refused | Both land | Both land |
| Reading the current state | Latest row | Needs a maintained current-state table | Must assemble the object from many rows |
| Reviewing an agent's edit | Diff two versions | The record is the diff | The record is the diff |
| Where trust attaches | The object version | The object version | Each fact separately |

Where a waiting change set lives:

| | State on the change set | Separate inbox, only applied ones logged | Events in the log (chosen) |
|---|---|---|---|
| Is the log append-only? | No, state is edited later | Yes | Yes |
| Are declined edits kept? | Yes | Only if the inbox keeps them | Yes, with who and why |
| What the review queue listens to | The change sets | The inbox | The same stream as everything else |
