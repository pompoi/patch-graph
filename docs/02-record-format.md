# Record format

Every write is a **change set**: one or more sparse **changes** that apply together or not at all. The log of change sets is the truth, and the current graph is computed from it.

```
change_set  { id, by, via, at, reason, schema, state, decided_by, seq }
change      { id, op, kind, from, to, base, set, expect, change_set }
```

## Change set: one per write

| Field | Meaning |
|---|---|
| `id` | Its own ID, such as `cs:91` |
| `by` | Person or agent, from the people graph |
| `via` | `ui`, `mcp`, `cli` or `harvest` |
| `at` | When it was written |
| `reason` | One line on why; always required |
| `schema` | Ontology version it was written against |
| `state` | `pending`, `applied` or `rejected` |
| `decided_by` | Who accepted or declined it, and when |
| `seq` | Its place in the log, given on apply |

## Change: one per object touched

| Field | Meaning | Example |
|---|---|---|
| `id` | The object this changes; never reused | `7f3a:12` |
| `op` | `create`, `set` or `retire`; nothing is deleted | `set` |
| `kind` | On create only: what the object is | `metric`, or `link:uses` |
| `from`, `to` | On a link's create only: its two ends | `7f3a:12` to `type:hub_customer` |
| `base` | Object version it was written against | `7` |
| `set` | Only the fields being changed | `target.filter = recordings_28d > 0` |
| `expect` | What the writer saw; must still hold | `target.filter = recordings_30d > 0` |
| `change_set` | The write it belongs to | `cs:91` |

## Example

Someone tightens the filter on a metric from 30 days to 28. The names are made up.

```json
{
  "change_set": {
    "id": "cs:91",
    "by": "person:frederik",
    "via": "ui",
    "at": "2026-12-27T13:40:00Z",
    "reason": "Align with the four-week reporting cycle",
    "schema": "3",
    "state": "applied"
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

## Design choices

- **Sparse patch, not full version.** Each change carries only the fields it sets. Two people editing different fields both land, and the record is itself the diff, which makes an agent's edit reviewable. The "latest full version" of every object falls out as the current-state tables.
- **Two levels.** `by`, `at` and `reason` sit on the change set, so a write that touches a metric and its link is reviewed and applied as one unit.
- **Three operations.** Nothing is deleted. Merging two objects is a `retire` that names its successor.
- **Links are objects.** A link has its own ID, with `from` and `to` fixed at creation.
- **Trust is not a special record.** Certifying is an ordinary change by the owner that sets `status` at a named version.
- **Order comes from the log.** `seq` is given when a change set applies, so history never depends on anyone's clock.

## When a change set waits

A change set applies at once, unless it touches a reviewed or certified object and its author is not the owner. Then it waits as `pending`, and the certified version stays in force until the owner accepts or declines.

```mermaid
stateDiagram-v2
  [*] --> applied: author is the owner, or the object is a draft
  [*] --> pending: object is reviewed or certified, author is not the owner
  pending --> applied: owner accepts
  pending --> rejected: owner declines
```

## Alternatives considered

| | Full version | Sparse patch (chosen) | Statement |
|---|---|---|---|
| Two people edit different fields at once | Second one overwrites or is refused | Both land | Both land |
| Reading the current state | Latest row | Needs a maintained current-state table | Must assemble the object from many rows |
| Reviewing an agent's edit | Diff two versions | The record is the diff | The record is the diff |
| Where trust attaches | The object version | The object version | Each fact separately |
