# Chat graph

**Status: proposed.** Nothing here is decided except the goal.

## Goal

A personal knowledge graph of chat conversations and the development made through them, in which chats and messages can be given names.

## Naming

- **Chats** have a title in the chat app, which can be set there.
- **Messages** have no name or visible ID in the app. A message's name lives in the graph, together with enough to find it again: the chat link, the time and its first few words.

## Proposed shape

| Node | What it is |
|---|---|
| Chat | One conversation, with its name, date and link |
| Message | A named message. Only added when it produces or changes a development |
| Development | A decision, an artefact or an open question |
| Topic | A theme that chats and developments belong to |

| Link | Meaning |
|---|---|
| contains | A chat contains a message |
| produces | A message produces a development |
| supersedes | A development replaces an earlier one |
| belongs to | Anything can belong to a topic |

## Sketch

```
Chat   "OpenPencil to a three-layer knowledge graph"   27 Dec 2026
 ├─ Message  "Three layers described"          13:24   → Decision
 ├─ Message  "Types plus filters only"         13:32   → Decision
 ├─ Message  "Sparse patch chosen"             13:42   → Decision
 ├─ Message  "Certified edits wait"            14:28   → Decision
 ├─ Artefact  board "How OpenPencil tracks changes"
 ├─ Artefact  board "Three-layer knowledge graph"
 ├─ Artefact  board "How a change flows through the knowledge graph"
 └─ Open question  "Do data types keep their vault name as ID?"
```

## Proposed way of working

- Things are named in passing: "call that message X", "record that as a decision".
- At the end of a chat the entries are proposed, and the owner accepts or edits them.
- It is written with the same sparse-patch records as the three-layer graph, which makes it a small pilot of the record format.

## What this makes possible

Asking what was decided about a subject and where, picking up a thread in a new chat without re-explaining, and seeing which decisions replaced which.

## Undecided

- Where the graph lives.
- Whether it covers one line of work or every chat.
