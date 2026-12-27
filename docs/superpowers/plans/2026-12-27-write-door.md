# Write Door Prototype Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A door that checks, applies, holds and logs change sets, with tests that show whether the record format's rules hold.

**Architecture:** Pure core, thin shell. `records` parses, `graph` folds a change set into the graph, `rules` checks and decides who must say yes. None of them touches the database. `store` is SQLite, `door` puts it together in one transaction per write, and `cli` prints.

**Tech Stack:** Python 3.11+, standard library only (`sqlite3`, `argparse`). `pytest` for tests.

**Spec:** `docs/superpowers/specs/2026-12-27-write-door-design.md`, with `docs/02-record-format.md` for the rules.

## Global Constraints

- No runtime dependencies.
- Names match the record format: `change_set`, `change`, `log`; `proposed`, `applied`, `rejected`; `draft`, `reviewed`, `certified`.
- Nothing in `change_set`, `change` or `log` is ever updated or deleted; the database itself refuses it.
- A refused write leaves no trace in the database.
- Rules are implemented as written. A rule that does not work is reported, not changed.

## Review Focus

- A misspelt key such as `expects`: refused by name, not ignored. (Task 1)
- `true` where `1` was seen, or `NaN`: not treated as equal, and `NaN` refused. (Task 1)
- Two people accepting the same change set at the same moment: exactly one succeeds. (Task 3)
- Accepting or declining something already decided, or unknown: a plain message, no log entry. (Task 3)
- A missing file, broken JSON, or a graph file that does not exist: one line and a non-zero exit, no stack trace. (Task 4)

---

### Task 1: Records and the fold

**Files:** Create `pyproject.toml`, `src/patchgraph/{__init__,records,graph}.py`; test `tests/test_records.py`, `tests/test_graph.py`.

**Produces:**
- `records.Refused(problems: list[str], current: dict[str, dict] | None = None)`, an exception
- `records.Change(id, op, kind, from_, to, base, set, expect)` and `records.ChangeSet(id, by, via, at, reason, schema, changes)`, frozen dataclasses
- `records.parse(submission: dict, *, id, by, via, at) -> ChangeSet`, raising `Refused` with every shape problem at once
- `records.same(a, b) -> bool`, JSON equality where `true` is not `1`
- `graph.Object(id, kind, from_, to, version, retired, fields, author, content_seq, status_seq)` with `.status`, `.owner`, `.is_link`
- `graph.Graph(objects: dict[str, Object])` with `.get(id)`, `.links_from(id)`, `.copy()`
- `graph.touched(graph, cs) -> set[str]`: changed objects plus the `from` end of changed links
- `graph.apply(graph, cs, seq) -> set[str]`: changes `graph` in place, returns the IDs whose row changed
- `graph.recheck(graph, id) -> list[str]`: reasons for "needs re-check"

- [ ] Write failing tests: shape errors (unknown key, missing `reason`, `expect` not covering `set`, object value, `NaN`, two changes to one ID, `status` on create, `owner` or `status` on a link, `successor` outside retire); version starts at 1 and adds one per change set; a link adds a version to its `from` object only; reviewed drops to draft on an edit and on a link change; certified stays; `null` clears; re-check flag appears on a target's edit and not on its status change, and clears when status is set again.
- [ ] Run `python -m pytest -q`; expect failures on import.
- [ ] Implement, run until green, commit.

### Task 2: Rules

**Files:** Create `src/patchgraph/rules.py`; test `tests/test_rules.py`.

**Produces:**
- `rules.check(graph, cs) -> None`, raising `Refused` with every problem and the current values
- `rules.required(graph, cs) -> set[str]`: owners whose yes is needed
- `rules.deciders(graph, cs) -> set[str] | None`: who may decide; `None` means any person

- [ ] Write failing tests for proofs 1, 3, 4 and 6, one per way in: edit, link added, link retired, owner changed, status lowered, retired; certify by a non-owner; certify with no owner; ending up certified with no owner; review by the last editor or by an agent; re-review by the same reviewer; two owners needed; retired objects and dangling links.
- [ ] Implement, run until green, commit.

### Task 3: Store and door

**Files:** Create `src/patchgraph/store.py`, `src/patchgraph/door.py`; test `tests/test_door.py`, `tests/test_random.py`.

**Produces:**
- `store.Store(path)` with `.write()` (a `BEGIN IMMEDIATE` transaction), `.load() -> Graph`, `.save(graph, ids)`, `.add(cs)`, `.log(event, cs_id, by, at, reason) -> int`, `.change_set(id)`, `.entries(cs_id=None)`, `.state(cs_id)`
- `door.Door(path, clock=...)` with `.submit(submission, by, via="cli", wait=False)`, `.accept(id, by)`, `.decline(id, by, reason)`, `.withdraw(id, by, reason)`, `.queue(by=None)`, `.show(id)`, `.history(id)`, `.rebuild() -> list[str]`

- [ ] Write failing tests for proofs 2 and 5; the refused write that leaves no trace; database refusal of update and delete; simultaneous accept from two connections; deciding twice; decline and withdraw rights.
- [ ] Implement, run until green.
- [ ] Write the random test for proof 7: seeded, thousands of attempts, with checks that do not use `rules`: a certified object only changes when its owner is behind the log entry; field values equal an independent replay of the log; `rebuild()` finds no difference. Assert that applied, proposed, rejected and refused all occur often.
- [ ] Break each rule on purpose and confirm that a test fails. Commit.

### Task 4: Command line, example and docs

**Files:** Create `src/patchgraph/cli.py`, `examples/*.json`; modify `README.md`; test `tests/test_cli.py`.

- [ ] Write failing tests: the example files run in order and print the outcome promised in the design conversation; exit code 0 for done, 1 for refused, 2 for wrong use; no stack trace on bad input.
- [ ] Implement, run until green, update the README's status and add how to try it, commit.
