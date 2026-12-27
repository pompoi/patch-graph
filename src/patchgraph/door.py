"""The one write door: checks a change set, then applies, holds or refuses it."""

from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import rules
from .graph import Graph, Object, apply, recheck
from .records import ChangeSet, Refused, is_person, parse
from .store import Store


@dataclass(frozen=True)
class Outcome:
    change_set: str
    event: str
    versions: dict[str, int] = field(default_factory=dict)  # after applying
    deciders: set[str] | None = None  # when proposed; None means any person
    reasons: list[str] = field(default_factory=list)  # why it waits; empty when the writer asked


@dataclass(frozen=True)
class Waiting:
    change_set: ChangeSet
    deciders: set[str] | None
    outdated: list[str]  # why it no longer fits; empty when it does
    objects: dict[str, Object]  # what it changes, as it is now; new objects are missing


@dataclass(frozen=True)
class View:
    object: Object
    links: list[Object]
    recheck: list[str]
    seen: int  # the last log entry this view takes in; name it as `seen` when reviewing or certifying


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Door:
    def __init__(self, path, clock=now):
        self.path, self.clock = path, clock
        self.store = Store(path)

    # writing

    def submit(self, submission, by, via="cli", wait=False):
        """Check a change set and apply it, or hold it for whoever has to say yes."""
        with self.store.write():
            at = self.clock()
            cs = parse(submission, id=self.store.next_change_set_id(), by=by, via=via, at=at)
            last = self.store.last_seq()
            if cs.seen is not None and cs.seen > last:
                raise Refused([f"the log ends at log entry {last}, so nobody has seen entry {cs.seen}"])
            graph = self.store.load()
            rules.check(graph, cs)
            self.store.add(cs)
            reasons = rules.reasons(graph, cs)
            if wait or reasons:
                self.store.log("proposed", cs.id, by, at)
                return Outcome(cs.id, "proposed", deciders=rules.deciders(graph, cs), reasons=reasons)
            return self._apply(graph, cs, by, at)

    def accept(self, id, by):
        with self.store.write():
            cs, graph = self._waiting(id), self.store.load()
            rules.check(graph, cs)
            self._may_decide(graph, cs, by)
            return self._apply(graph, cs, by, self.clock())

    def decline(self, id, by, reason):
        with self.store.write():
            cs = self._waiting(id)
            self._may_decide(self.store.load(), cs, by)
            return self._reject(cs, by, reason)

    def withdraw(self, id, by, reason):
        with self.store.write():
            cs = self._waiting(id)
            if by != cs.by:
                raise Refused([f"only its author, {cs.by}, can withdraw {id}"])
            return self._reject(cs, by, reason)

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
                deciders = rules.deciders(graph, cs)
                if by is None or _allowed(deciders, by):
                    objects = {c.id: graph.get(c.id) for c in cs.changes if graph.get(c.id)}
                    waiting.append(Waiting(cs, deciders, _problems(graph, cs), objects))
            return waiting

    def show(self, id):
        with self.store.read():
            graph, last = self.store.load(), self.store.last_seq()
        this = graph.get(id)
        return this and View(this, sorted(graph.links_from(id), key=lambda link: link.id), recheck(graph, id), last)

    def history(self, id):
        """Log entries for a change set, or for an object and the links that start from it."""
        return self.store.entries(id) if id.startswith("cs:") else self.store.entries_about(id)

    # inside a write

    def _apply(self, graph, cs, by, at):
        seq = self.store.log("applied", cs.id, by, at)
        ids = apply(graph, cs, seq)
        self.store.save(graph, ids)
        return Outcome(cs.id, "applied", versions={id: graph.get(id).version for id in sorted(ids)})

    def _reject(self, cs, by, reason):
        if not isinstance(reason, str) or not reason.strip():
            raise Refused(["a reason is required"])
        self.store.log("rejected", cs.id, by, self.clock(), reason)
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
        deciders = rules.deciders(graph, cs)
        if not _allowed(deciders, by):
            who = " or ".join(sorted(deciders)) if deciders else "a person"
            raise Refused([f"only {who} can decide {cs.id}"])


def _allowed(deciders, by):
    return is_person(by) and (deciders is None or by in deciders)


def _problems(graph, cs):
    try:
        rules.check(graph, cs)
    except Refused as error:
        return error.problems
    return []
