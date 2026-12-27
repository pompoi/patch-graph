# Three-layer graph

Three graphs, split by subject and by who writes, with people and teams running through all three. Links only point down.

```mermaid
flowchart TB
  subgraph K[Domain knowledge: written by everyone, agents included]
    A[Artefacts: analyses, saved reports] -->|uses| D[Definitions: metrics, processes]
    C[Commitments: targets] -->|sets goal for| D
  end
  subgraph Da[Data: written only by the dbt vault]
    T[Types: hubs, links, event types] -->|describes| R[Rows: entities, links, events]
  end
  subgraph S[Systems and datastores: loaded from config, described by people]
    DS[Datastores] -->|belongs to| SY[Systems]
  end
  D -->|type + filter| T
  T -->|stored in| DS
```

## The layers

| Layer | What it explains | Written by |
|---|---|---|
| Domain knowledge | Processes, metrics, targets, analyses, saved reports | Everyone, agents included |
| Data | Entities, links and domain events: what has happened and how it connects | Processes, initially a dbt data vault on BigQuery that shapes the data for the Spanner graph |
| Systems and datastores | Where things happen and where they are stored | The config says what exists; people, mainly the owners, add what they know |
| People and teams | Who wrote, who certifies, who owns | Loaded from the company directory; threads through all three |

## How the method fits each layer

| Layer | Fit | What it takes from the method |
|---|---|---|
| Domain knowledge | Full | One record type, one write door, patches, history |
| Data | Only at the edges | Stable IDs out, change stream out. The vault is its own single write door |
| Systems and datastores | Partial | Stable IDs for what is loaded; history and one write door for what people add |

## Rules

- **Links point down only.** A lower layer never knows about an upper one. A vault change can then list every metric and report it affects.
- **The top layer points at a type plus a filter, never at a single row.** It couples to a few hundred stable objects and stays small.
- **The data layer has two levels.** Types are the hinge of the whole design and need their own addressable IDs. Rows are not referenced from above.
- **The systems layer is loaded, not typed.** The config says what exists, and people add what it cannot know. See [systems and datastores](#systems-and-datastores).

## IDs for data types

A type's ID is the first name its table had in the vault, such as `type:hub_customer`. It never changes after that.

- **Most tables need no setup.** Every hub, link and event table is a type, recognised by a name that starts with `hub_`, `link_` or `event_`. Other tables, such as satellites and staging, are not types.
- **A renamed table keeps its old ID** through one line in its dbt file, added in the same commit as the rename. The same line makes a table with any other name a type:

  ```yaml
  models:
    - name: hub_account
      config:
        meta:
          graph_id: type:hub_customer
  ```

- **An ID is never reused.** A different table that later takes the name `hub_customer` needs a `graph_id` of its own. So does a table whose meaning really changes: that is a new type, and it should not inherit the old links.
- **The list of types is loaded from dbt's `manifest.json`**, never written through the door. Two tables with the same ID are refused, and nothing is loaded.
- **The door refuses links to types that do not exist.**
- **A type that disappears is flagged, not removed.** Reviewed and certified objects that point at it need a re-check, and the flag names any types that appeared at the same time, because a rename without its `graph_id` looks exactly like that. Adding the line and loading again clears the flag.

People see the current table name; the ID stays behind it.

## Systems and datastores

This layer mixes two kinds of facts. That a datastore exists is true whether or not anyone approves it. That it holds only closed deals is something a person says, and needs a name, a reason and a history.

| Facts | Where they come from | Example |
|---|---|---|
| What exists, how it connects, and whatever else the config gives | Loaded from the config | `store:sales` is part of `system:bigquery`, in `eu` |
| What people know about it | Change sets through the write door | "Closed deals only" |

Both sit under one ID, and people see them as one object that says where each fact comes from.

```json
{
  "systems": { "bigquery": { "purpose": "Warehouse for reporting" } },
  "datastores": {
    "sales": { "system": "bigquery", "dataset": "acme.sales", "location": "eu", "owner": "team:analytics" }
  }
}
```

- **IDs work as they do for data types**: `system:` or `store:` and the first name it had. After a rename, `graph_id` keeps the old ID.
- **A fact from the config can only be changed in the config.** The door refuses, and says so. If the config starts to give something a person had already written, the config's value is the one that counts.
- **Only what is in the config can be described.** The first description is a `create` with the thing's ID. After that all the usual rules apply: versions, status, and the owner's yes.
- **The owner comes from the config if it names one.** Otherwise anyone can claim it through the door. If the config stops naming an owner, the last one it named keeps the say until they hand it over.
- **"Stored in" is worked out, not written.** dbt says which dataset a table is in, and a datastore with that `dataset` holds it. Types in no listed datastore are named after each load.
- **What disappears is flagged, not removed.** Its description stays, and the loader says what was left behind. Only then can the description be retired.
- **When the config changes**, a reviewed or certified description needs a re-check.
- **Links through the door cannot start or end at a system or datastore.** Definitions point at data types, and those lead to the datastore.

## The top layer holds three kinds of things

| Kind | Examples | Character |
|---|---|---|
| Definitions | Metrics, processes | There should be one agreed version |
| Commitments | Targets | They have an owner and a period |
| Artefacts | Analyses, saved reports | There are many; they are never wrong, just dated |

## Trust

Trust is a status plus evidence, not a vote. The exact rules are in the [record format](02-record-format.md#status).

- **Status**: draft, reviewed, certified. Certifying is a recorded change by whoever owns the definition.
- **Evidence**, computed automatically: does it still point at live lower-layer objects, when was it last verified, what uses it, and for a metric, does its query still run.
- **Decay**: when something underneath changes, the object is flagged "needs re-check". The flag is computed, and the status stays as it was. Changes in the data layer reach the trust checker through the vault's own change stream.
- **Conflicts**: two definitions of the same idea both stay, one certified, linked as alternatives.
- **Owners who have left**: their team speaks for them, or else the steward, and the object is flagged as needing a new owner. See [who speaks for an owner](02-record-format.md#who-speaks-for-an-owner).
- **Agents**: their writes enter as draft with the agent as source, and anything an agent retrieves carries its status.

## What this makes possible

One question can walk from a saved report to the metric it uses, the data type behind it, the datastore that holds it and the team that owns it.
