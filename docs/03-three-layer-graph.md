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
  subgraph S[Systems and datastores: written by their owners]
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
| Systems and datastores | Where things happen and where they are stored | System owners |
| People and teams | Who wrote, who certifies, who owns | Loaded from the company directory; threads through all three |

## How the method fits each layer

| Layer | Fit | What it takes from the method |
|---|---|---|
| Domain knowledge | Full | One record type, one write door, patches, history |
| Data | Only at the edges | Stable IDs out, change stream out. The vault is its own single write door |
| Systems and datastores | Partial | Stable IDs, history, one write door |

## Rules

- **Links point down only.** A lower layer never knows about an upper one. A vault change can then list every metric and report it affects.
- **The top layer points at a type plus a filter, never at a single row.** It couples to a few hundred stable objects and stays small.
- **The data layer has two levels.** Types are the hinge of the whole design and need their own addressable IDs. Rows are not referenced from above.
- **The systems layer is harvested, not typed.** Generate what you can from dbt manifests and infrastructure config, and let owners confirm and annotate.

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
