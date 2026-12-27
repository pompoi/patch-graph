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
  CLI[CLI and harvesters] --> Door
  Door[One write door] -->|applied changes| Graph[(The graph, current state)]
  Door -->|appends| Log[(Change log)]
  Log -->|change stream| Review[Review queue]
  Log -->|change stream| Trust[Trust checker]
  Log -->|change stream| Views[Views, search and apps]
  Graph <--> Bundle[Snapshot bundle]
```

## Two uses of the method

| Graph | What it holds | Status |
|---|---|---|
| [Three-layer graph](docs/03-three-layer-graph.md) | Systems, data and domain knowledge, with people and teams | Structure and record format agreed |
| [Chat graph](docs/04-chat-graph.md) | Chats, named messages, decisions and artefacts | Proposed |

## Read in this order

1. [The method](docs/01-method.md): the components and how they map from OpenPencil
2. [Record format](docs/02-record-format.md): change sets, changes and the log
3. [Three-layer graph](docs/03-three-layer-graph.md)
4. [Chat graph](docs/04-chat-graph.md)
5. [Vector embeddings](docs/05-embeddings.md): an idea, not yet designed
6. [Decisions](docs/decisions.md) and [open questions](docs/open-questions.md)

## Status

Design only. There is no code in this repository yet.

## Whiteboards

The diagrams behind these documents live as private whiteboards. Where a board and these documents differ, the documents are right.

- [How OpenPencil tracks changes](https://claude.ai/artifact/C15qFyv8o8arUBKVyQVUuB)
- [Three-layer knowledge graph](https://claude.ai/artifact/KsVuZh9d5fkY59U5CTxxrT), including the record format
- [How a change flows through the knowledge graph](https://claude.ai/artifact/SY2Xv82bF5ghFfbJnhUm8x)
