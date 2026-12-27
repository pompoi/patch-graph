# patch-graph

A method for knowledge graphs that many people and agents write to, built on three rules:

1. **Every thing has an ID that never changes.**
2. **Every write is the same kind of record**: a sparse patch that names only the fields it sets.
3. **Every writer goes through one door**, which checks the write, logs it and announces it once.

The method is borrowed from how the design editor [OpenPencil](https://github.com/open-pencil/open-pencil) keeps a document that an editor UI, AI agents and a CLI can all change safely. Here it is applied to knowledge graphs.

```mermaid
flowchart LR
  UI[Editor UI] --> Door
  AI[AI chat and MCP] --> Door
  CLI[CLI and scripts] --> Door
  Door[One write door] -->|applied changes| Graph[(The graph, current state)]
  Door -->|appends| Log[(Change log)]
  Log -->|change stream| Review[Review queue]
  Log -->|change stream| Trust[Trust checker]
  Log -->|change stream| Views[Views, search and apps]
  Graph <--> Bundle[Snapshot bundle]
  Lists[Lists from dbt and config] -->|loaded| Graph
```

## Two uses of the method

| Graph | What it holds | Status |
|---|---|---|
| [Three-layer graph](docs/03-three-layer-graph.md) | Systems, data and domain knowledge, with people and teams | Structure, record format and sources agreed |
| [Chat graph](docs/04-chat-graph.md) | Chats, named messages, decisions and artefacts | Proposed |

## Read in this order

1. [The method](docs/01-method.md): the components and how they map from OpenPencil
2. [Record format](docs/02-record-format.md): change sets, changes and the log
3. [Three-layer graph](docs/03-three-layer-graph.md)
4. [Chat graph](docs/04-chat-graph.md)
5. [Vector embeddings](docs/05-embeddings.md): an idea, not yet designed
6. [Decisions](docs/decisions.md) and [open questions](docs/open-questions.md)

## Status

The method and the record format are agreed. There is a [prototype of the write door](docs/superpowers/specs/2026-12-27-write-door-design.md), built to test the rules. It is not connected to anything real, and it trusts whatever name you give it.

## Try the write door

It needs Python 3.11 or later and nothing else. From a copy of this repository:

```bash
pip install -e .
```

Bo creates a metric and certifies it. Then Ana wants to change its filter:

```bash
patchgraph submit examples/1-create-metric.json --as person:bo
patchgraph submit examples/2-certify.json --as person:bo
patchgraph submit examples/3-tighten-filter.json --as person:ana
```

Ana does not own the metric, so her change waits. Bo looks at it and says yes:

```bash
patchgraph queue --as person:bo
patchgraph accept cs:3 --as person:bo
patchgraph history 7f3a:12
```

Later, Bo leaves. `examples/people.json` says so, and that Cy was on the same team. Ana wants to rename the metric, and Cy can decide in Bo's place:

```bash
export PATCHGRAPH_PEOPLE=examples/people.json
patchgraph submit examples/4-rename.json --as person:ana
patchgraph queue --as person:cy
patchgraph accept cs:4 --as person:cy
patchgraph orphans
```

`orphans` lists what still needs a new owner.

The metric uses the vault table `hub_customer`. Load the vault's tables, then see what happens when that table is renamed, first without and then with a line in dbt that keeps its ID:

```bash
patchgraph load examples/vault/1-before.json
patchgraph load examples/vault/2-renamed.json
patchgraph show 7f3a:12
patchgraph load examples/vault/3-with-graph-id.json
patchgraph show 7f3a:12
```

Systems and datastores are loaded from a config file. What people know about them goes through the door:

```bash
patchgraph load-systems examples/systems.json
patchgraph submit examples/5-describe-datastore.json --as person:ana
patchgraph show store:sales
```

`show` says which facts come from the config. Those can only be changed there.

With a real dbt project, load its `target/manifest.json`. Everything is kept in `patchgraph.db` in the current folder. `patchgraph --help` lists the other commands. To run the tests, install `pytest` and run `python -m pytest`.

## Whiteboards

The diagrams behind these documents live as private whiteboards. Where a board and these documents differ, the documents are right.

- [How OpenPencil tracks changes](https://claude.ai/artifact/C15qFyv8o8arUBKVyQVUuB)
- [Three-layer knowledge graph](https://claude.ai/artifact/KsVuZh9d5fkY59U5CTxxrT), including the record format
- [How a change flows through the knowledge graph](https://claude.ai/artifact/SY2Xv82bF5ghFfbJnhUm8x)
