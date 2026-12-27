"""The one write door: checks a change set, then applies, holds or refuses it."""

from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import rules
from .graph import Graph, Object, apply, broken_types, recheck
from .people import EVERYONE
from .records import ChangeSet, Refused, is_person, parse
from .store import Store


@dataclass(frozen=True)
class Outcome:
    change_set: str
    event: str
    versions: dict[str, int] = field(default_factory=dict)  # after applying
    deciders: set[str] | None = None  # when proposed; None means any person, an empty set nobody
    owners: set[str] = field(default_factory=set)  # whose yes it needs
    reasons: list[str] = field(default_factory=list)  # why it waits; empty when the writer asked


@dataclass(frozen=True)
class Waiting:
    change_set: ChangeSet
    deciders: set[str] | None
    outdated: list[str]  # why it no longer fits; empty when it does
    objects: dict[str, Object]  # what it changes, as it is now; new objects are missing
    standing: list[str]  # why you can decide, when you are not the owner


@dataclass(frozen=True)
class View:
    object: Object
    links: list[Object]
    recheck: list[str]
    seen: int  # the last log entry this view takes in; name it as `seen` when reviewing or certifying
    gone: str | None  # why its owner can no longer speak for it
    names: dict[str, str]  # what the tables behind the types it points at are called now


@dataclass(frozen=True)
class Loaded:
    count: int
    new: list[str]  # empty on the first load, when everything is new
    gone: list[str]
    back: list[str]
    renamed: list[tuple[str, str, str]]  # the ID, the old table name and the new one
    broken: dict[str, list[str]]  # missing types that are still pointed at, and by what
    problems: dict[str, str]  # why each of those is missing
    names: dict[str, str]


@dataclass(frozen=True)
class Orphan:
    object: Object
    gone: str
    speakers: set[str]  # who can hand it over


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Door:
    def __init__(self, path, clock=now, people=EVERYONE):
        self.path, self.clock, self.people = path, clock, people
        self.store = Store(path)

    # writing

    def submit(self, submission, by, via="cli", wait=False):
        """Check a change set and apply it, or hold it for whoever has to say yes."""
        with self.store.write():
            at = self.clock()
            cs = parse(submission, id=self.store.next_change_set_id(), by=by, via=via, at=at)
            self._must_be_here(by)
            last = self.store.last_seq()
            if cs.seen is not None and cs.seen > last:
                raise Refused([f"the log ends at log entry {last}, so nobody has seen entry {cs.seen}"])
            graph = self.store.load()
            rules.check(graph, cs, self.people)
            self.store.add(cs)
            reasons, deciders = rules.reasons(graph, cs, self.people), rules.deciders(graph, cs, self.people)
            if wait or reasons:
                if deciders == set():
                    owners = " or ".join(sorted(rules.asked(graph, cs, self.people)))
                    raise Refused([f"it cannot wait, since nobody can speak for {owners}"])
                self.store.log("proposed", cs.id, by, at)
                owners = rules.required(graph, cs, self.people)
                return Outcome(cs.id, "proposed", deciders=deciders, owners=owners, reasons=reasons)
            return self._apply(graph, cs, by, at, rules.spoken_for(graph, cs, self.people, author=True))

    def accept(self, id, by):
        with self.store.write():
            cs, graph = self._waiting(id), self.store.load()
            self._must_be_here(by)
            rules.check(graph, cs, self.people)
            self._may_decide(graph, cs, by)
            behalf = rules.spoken_for(graph, cs, self.people, author=True, decider=by)
            return self._apply(graph, cs, by, self.clock(), behalf)

    def decline(self, id, by, reason):
        with self.store.write():
            cs, graph = self._waiting(id), self.store.load()
            self._must_be_here(by)
            self._may_decide(graph, cs, by)
            return self._reject(cs, by, reason, rules.spoken_for(graph, cs, self.people, decider=by))

    def withdraw(self, id, by, reason):
        with self.store.write():
            cs = self._waiting(id)
            self._must_be_here(by)
            if by != cs.by:
                raise Refused([f"only its author, {cs.by}, can withdraw {id}"])
            return self._reject(cs, by, reason)

    def load(self, names):
        """Replace the list of types with {type ID: table name}, as read from dbt."""
        with self.store.write():
            graph = self.store.load()
            old, vault = graph.vault, graph.vault.load(names)
            self.store.save_vault(vault, self.clock())
        before = {id: type.name for id, type in old.types.items() if not type.gone}
        kept = sorted(before.keys() & names.keys())
        graph.vault = vault
        broken = broken_types(graph)
        return Loaded(
            count=len(names),
            new=sorted(names.keys() - old.types.keys()) if old.loads else [],
            gone=sorted(before.keys() - names.keys()),
            back=sorted(names.keys() & old.types.keys() - before.keys()),
            renamed=[(id, before[id], names[id]) for id in kept if before[id] != names[id]],
            broken=broken,
            problems={id: vault.missing(id) for id in broken},
            names=dict(names),
        )

    def rebuild(self):
        """Recompute the current graph from the log. Returns the IDs that were wrong."""
        with self.store.write():
            stored, fresh = self.store.load(), Graph()
            for entry in self.store.entries():
                if entry.event == "applied":
                    apply(fresh, self.store.change_set(entry.change_set), entry.seq)
            ids = stored.objects.keys() | fresh.objects.keys()
            wrong = sorted(id for id in ids if stored.get(id) != fresh.get(id))
            self.store.forget(wrong)
            self.store.save(fresh, [id for id in wrong if fresh.get(id)])
            return wrong

    # reading

    def queue(self, by=None):
        """Waiting change sets, or only those `by` may decide."""
        with self.store.read():
            graph, waiting = self.store.load(), []
            for cs in self.store.pending():
                deciders = rules.deciders(graph, cs, self.people)
                if by is None or self._allowed(deciders, by):
                    objects = {c.id: graph.get(c.id) for c in cs.changes if graph.get(c.id)}
                    roles = [self.people.standing(by, owner) for owner in sorted(rules.asked(graph, cs, self.people))]
                    standing = [f"you can decide {role}" for role in roles if by and role]
                    waiting.append(Waiting(cs, deciders, self._problems(graph, cs), objects, standing))
            return waiting

    def show(self, id):
        with self.store.read():
            graph, last = self.store.load(), self.store.last_seq()
        this = graph.get(id)
        if this is None:
            return None
        links = sorted(graph.links_from(id), key=lambda link: link.id)
        names = {link.to: graph.vault.types[link.to].name for link in links if link.to in graph.vault.types}
        return View(this, links, recheck(graph, id), last, self._ownerless(this), names)

    def orphans(self):
        """Objects whose owner can no longer speak for them, and who can hand each one over."""
        with self.store.read():
            objects = self.store.load().objects
        found = [(o, self._ownerless(o)) for _, o in sorted(objects.items())]
        return [Orphan(o, gone, self.people.speakers(o.owner)) for o, gone in found if gone]

    def history(self, id):
        """Log entries for a change set, or for an object and the links that start from it."""
        return self.store.entries(id) if id.startswith("cs:") else self.store.entries_about(id)

    def _ownerless(self, object):
        return self.people.gone(object.owner) if object.owner and not object.retired else None

    def _problems(self, graph, cs):
        try:
            rules.check(graph, cs, self.people)
        except Refused as error:
            return error.problems
        return []

    def _allowed(self, deciders, by):
        return is_person(by) and not self.people.gone(by) and (deciders is None or by in deciders)

    # inside a write

    def _apply(self, graph, cs, by, at, behalf):
        seq = self.store.log("applied", cs.id, by, at, for_=behalf)
        ids = apply(graph, cs, seq)
        self.store.save(graph, ids)
        return Outcome(cs.id, "applied", versions={id: graph.get(id).version for id in sorted(ids)})

    def _reject(self, cs, by, reason, behalf=()):
        if not isinstance(reason, str) or not reason.strip():
            raise Refused(["a reason is required"])
        self.store.log("rejected", cs.id, by, self.clock(), reason, for_=behalf)
        return Outcome(cs.id, "rejected")

    def _waiting(self, id):
        cs = self.store.change_set(id)
        if cs is None:
            raise Refused([f"there is no change set {id}"])
        event = self.store.entries(id)[-1].event
        if event != "proposed":
            raise Refused([f"{id} is already {event}"])
        return cs

    def _may_decide(self, graph, cs, by):
        deciders = rules.deciders(graph, cs, self.people)
        if deciders == set():
            raise Refused([f"nobody can decide {cs.id}, but its author can withdraw it"])
        if not self._allowed(deciders, by):
            who = " or ".join(sorted(deciders)) if deciders else "a person"
            raise Refused([f"only {who} can decide {cs.id}"])

    def _must_be_here(self, by):
        """The directory lists people, so agents are not checked against it."""
        gone = self.people.gone(by) if is_person(by) else None
        if gone:
            raise Refused([f"{gone}, so cannot write or decide"])
