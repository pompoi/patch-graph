"""Thousands of random writes, checked without using the door's own rules."""

import random
from collections import Counter, defaultdict

import pytest

from helpers import create, edit, link, restore, retire, submission
from patchgraph.door import Door
from patchgraph.people import Directory
from patchgraph.records import Refused
from patchgraph.systems import read_config

PEOPLE = ["person:ana", "person:bo", "person:cy"]
TEAMS = {"person:ana": "team:x", "person:bo": "team:x", "person:cy": "team:y", "person:dee": None}
WRITERS = [*TEAMS, "agent:claude"]
STORES = ["store:a", "store:b", "store:c"]
OWNERS = [*PEOPLE, *PEOPLE, "team:x", "team:y"]
STEPS = 800


class Writer:
    """Sends mostly sensible change sets, and sometimes stale or wrong ones."""

    def __init__(self, seed):
        self.random, self.count = random.Random(seed), 0

    def new_id(self, prefix):
        self.count += 1
        return f"{prefix}:{self.count}"

    def change(self, objects):
        pick, live = self.random, [o for o in objects.values() if not o.retired]
        things, links = [o for o in live if not o.is_link], [o for o in live if o.is_link]
        way = pick.random()
        if len(things) < 4 or way < 0.08:
            return create(self.new_id("m"), name=pick.randint(0, 3), owner=pick.choice([None, *OWNERS]))
        if way > 0.97:
            return create(pick.choice(STORES), kind="datastore", unit="kg")
        gone = [o for o in objects.values() if o.retired]
        if gone and pick.random() < 0.08:
            old = pick.choice(gone)
            return restore(old.id, old.version if pick.random() < 0.9 else max(1, old.version - 1))
        this = pick.choice(things)
        base = this.version if pick.random() < 0.9 else max(1, this.version - 1)
        if way < 0.2:
            return link(self.new_id("l"), this.id, pick.choice([*[t.id for t in things], "type:hub"]))
        if way < 0.25 and links:
            old = pick.choice(links)
            return retire(old.id, old.version)
        if way < 0.29:
            return retire(this.id, base, pick.choice([None, pick.choice(things).id]))
        name, value = pick.choice(
            [("name", pick.randint(0, 3)), ("unit", pick.choice([None, "kg", True, 1]))]
            + [("owner", pick.choice(OWNERS))]
            + [("status", s) for s in ["draft"] + ["reviewed"] * 3 + ["certified"] * 3]
        )
        seen = this.fields.get(name) if pick.random() < 0.95 else "stale"
        if seen == value and type(seen) is type(value) and name != "status":
            value = "other"
        return edit(this.id, base, {name: value}, {name: seen})


def directory(left):
    people = {id: {"teams": [team] if team else [], "left": id in left} for id, team in TEAMS.items()}
    return Directory.parse({"steward": "person:dee", "people": people})


def config(owners):
    """Some of STORES, each with an owner or None."""
    stores = {id[6:]: {"system": "s"} | ({"owner": owner} if owner else {}) for id, owner in owners.items()}
    return read_config({"systems": {"s": {}}, "datastores": stores})


def may_speak(who, owner, left):
    """The rule in the record format, written out again without the package's own version."""
    if who in left or not who.startswith("person:"):
        return False
    if who == owner:
        return True
    team = owner if owner.startswith("team:") else TEAMS[owner] if owner in left else None
    if team is None:
        return False
    here = {p for p, t in TEAMS.items() if t == team and p not in left}
    return who in here if here else who == "person:dee"


def content(objects, id):
    """What someone relying on a certified object relies on."""
    this = objects[id]
    links = {(o.id, o.to, o.version) for o in objects.values() if o.from_ == id and not o.retired}
    return this.fields, this.retired, links


def replay(door):
    """Field values from the log alone, written without the package's own fold."""
    fields, retired = {}, set()
    for entry in door.store.entries():
        if entry.event != "applied":
            continue
        for change in door.store.change_set(entry.change_set).changes:
            fields.setdefault(change.id, {}).update(change.set)
            if change.op == "retire":
                retired.add(change.id)
            if change.op == "restore":
                retired.remove(change.id)
                fields[change.id]["successor"] = None
    clean = {i: {k: v for k, v in f.items() if v is not None and k != "status"} for i, f in fields.items()}
    return clean, retired


def changed_after(door, seen, before):
    """Objects whose content changed in log entries after `seen`, worked out from the log alone."""
    found, starts = set(), {}
    for entry in door.store.entries():
        if entry.event != "applied" or entry.seq >= before:
            continue
        for change in door.store.change_set(entry.change_set).changes:
            if change.op == "create":
                starts[change.id] = change.from_
            if entry.seq > seen and (change.op != "set" or set(change.set) != {"status"}):
                found |= {change.id, starts[change.id]} - {None}
    return found


@pytest.mark.parametrize("seed", range(12))
def test_random_writes_keep_every_promise(tmp_path, seed):
    door, writer, tally = Door(tmp_path / "graph.db", people=directory(set())), Writer(seed), Counter()
    pick, editors, left = writer.random, defaultdict(set), set()
    named, last_named = {}, {}  # the owners in the config now, and the last one it gave each store

    def owner_of(object):
        return named.get(object.id) or object.owner or last_named.get(object.id)


    for _ in range(STEPS):
        if pick.random() < 0.03:
            left ^= {pick.choice(PEOPLE)}
            door.people = directory(left)
        if pick.random() < 0.03:
            named = {id: pick.choice([None, None, *OWNERS]) for id in pick.sample(STORES, 2)}
            last_named |= {id: owner for id, owner in named.items() if owner}
            door.load_systems(config(named))
        before, entries = door.store.load().objects, len(door.store.entries())
        waiting = door.queue()
        actor = pick.choice(WRITERS)
        try:
            if waiting and pick.random() < 0.3:
                held = pick.choice(waiting)
                act = pick.choice(["accept", "accept", "accept", "decline", "withdraw"])
                if act == "accept":
                    done = door.accept(held.change_set.id, actor)
                elif act == "decline":
                    done = door.decline(held.change_set.id, actor, "no")
                else:
                    done = door.withdraw(held.change_set.id, held.change_set.by, "never mind")
            else:
                changes = {c["id"]: c for c in (writer.change(before) for _ in range(pick.choice([1, 1, 1, 2, 3])))}
                seen = max(0, entries - pick.choice([0, 0, 0, 0, 5, 40]))
                done = door.submit(submission(*changes.values(), seen=seen), actor, wait=pick.random() < 0.05)
            tally[done.event] += 1
        except Refused:
            tally["refused"] += 1
            assert door.store.load().objects == before and len(door.store.entries()) == entries
            continue

        after, last = door.store.load().objects, door.store.entries()[-1]
        assert last.by not in left, f"{last.by} acted after leaving"
        assert len(door.store.entries()) == entries + 1
        cs = door.store.change_set(last.change_set)
        for owner in last.for_:
            tally["stand-in"] += 1
            said = {last.by, cs.by} if last.event == "applied" else {last.by}
            assert any(may_speak(who, owner, left) for who in said), f"nobody spoke for {owner}"
        if last.event != "applied":
            assert after == before
            continue
        voices = {last.by, cs.by}  # who said yes: the decider and the author

        def agreed(owner, voices=voices, last=last):
            spoken = {who for who in voices if may_speak(who, owner, left)}
            return bool(spoken) and (owner in spoken or owner in last.for_)

        for id, old in before.items():
            changed = content(before, id) != content(after, id)
            if old.status == "certified":
                assert not changed or agreed(owner_of(old)), f"{id} changed without its owner"
                assert owner_of(after[id]) is not None
            elif after[id].status == "certified":
                assert agreed(owner_of(old)), f"{id} certified without its owner"
            if old.status == "reviewed" and changed and after[id].status == "reviewed":
                raise AssertionError(f"{id} was edited and stayed reviewed")
            if owner_of(old) and not old.retired and (after[id].owner != old.owner or after[id].retired):
                assert agreed(owner_of(old)), f"{id} handed over or retired without its owner"
            assert after[id].version - old.version in (0, 1)
            if old.retired and after[id] != old:
                tally["restored"] += 1
                assert any(c.id == id and c.op == "restore" and c.base == old.version for c in cs.changes)
                assert not after[id].retired and after[id].status == (None if old.is_link else "draft")
                assert owner_of(old) is None or agreed(owner_of(old)), f"{id} restored without its owner"
            if after[id].is_link and changed and not after[id].retired:
                assert not after[after[id].from_].retired, f"{id} changed while its start is retired"

        for change in cs.changes:
            if change.id in STORES:
                tally["store"] += 1
                assert change.op != "create" or change.id in named
                assert change.op != "retire" or change.id not in named
                assert not (named.get(change.id) and "owner" in change.set), "the config names the owner"
            assert change.to not in STORES and change.set.get("successor") not in STORES
            if change.set.get("status") in ("reviewed", "certified"):
                pointed_at = {o.to for o in after.values() if o.from_ == change.id and not o.retired}
                unseen = changed_after(door, cs.seen, before=last.seq)
                assert not pointed_at & unseen, f"{change.id} vouched for something changed unseen"
            if change.set.get("status") == "reviewed":
                assert cs.by not in editors[change.id], f"{change.id} reviewed by one of its editors"
        for change in cs.changes:
            starts = after[change.id].from_
            for id in {change.id, starts} - {None}:
                if change.op != "set" or set(change.set) != {"status"}:
                    editors[id].add(cs.by)
        for change in cs.changes:
            if change.set.get("status") in ("reviewed", "certified"):
                editors[change.id].clear()

    fields, retired = replay(door)
    now = door.store.load().objects
    assert {i: {k: v for k, v in o.fields.items() if k != "status"} for i, o in now.items()} == fields
    assert {i for i, o in now.items() if o.retired} == retired
    assert door.rebuild() == []
    assert tally["applied"] > 80 and tally["refused"] > 40 and tally["proposed"] > 10 and tally["rejected"] > 2, tally
    assert tally["stand-in"] > 5 and tally["restored"] > 2 and tally["store"] > 5, tally
