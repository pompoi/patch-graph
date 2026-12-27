"""The current graph, and how applying a change set moves it on.

Applying is a pure fold: it trusts that `rules` has already said yes. The same
function computes the graph when a change set applies and when it is rebuilt
from the log.
"""

from dataclasses import dataclass, field, replace

from .catalogue import Catalogue
from .records import VOUCHED
from .systems import is_thing


@dataclass(frozen=True)
class Object:
    id: str
    kind: str
    from_: str | None = None
    to: str | None = None
    version: int = 1
    retired: bool = False
    fields: dict = field(default_factory=dict)
    author: str = ""  # who last edited the content
    editors: frozenset = frozenset()  # everyone who edited it since it was last reviewed or certified
    content_seq: int = 0  # log entry that last changed the content
    status_seq: int = 0  # log entry that last set the status

    @property
    def is_link(self):
        return self.from_ is not None

    @property
    def status(self):
        return self.fields.get("status")

    @property
    def owner(self):
        return self.fields.get("owner")


class Graph:
    def __init__(self, objects=None, vault=None, systems=None):
        self.objects = dict(objects or {})
        self.vault = vault or Catalogue("the vault")  # the types its links may point at
        self.systems = systems or Catalogue("the config")  # an object with the same ID holds what people wrote

    def get(self, id):
        return self.objects.get(id)

    def links_from(self, id):
        return [o for o in self.objects.values() if o.from_ == id and not o.retired]

    def copy(self):
        return Graph(self.objects, self.vault, self.systems)  # objects are never changed in place


    def fields(self, id):
        """An object's fields together with what the config says, which goes first."""
        this, item = self.get(id), self.systems.get(id)
        return (this.fields if this else {}) | (item.fields if item else {})

    def owner(self, id):
        """The owner in the config, or the one set through the door, or the last one the config had."""
        last = self.systems.items.get(id)
        return self.fields(id).get("owner") or (last.owner if last else None)

    def store_of(self, type):
        """The datastore a type is kept in, worked out from its dataset, or None."""
        dataset = type.fields.get("dataset")
        return next((i.id for i in self.systems.here() if dataset and i.fields.get("dataset") == dataset), None)

    def holds(self, id):
        """The types kept in a datastore, or the datastores that belong to a system."""
        types = [t.id for t in self.vault.here() if self.store_of(t) == id]
        return sorted(types + [i.id for i in self.systems.here() if i.fields.get("system") == id])


def start_of_link(graph, change):
    """The object a changed link starts from, or None if it is not a link."""
    if change.op == "create":
        return change.from_
    link = graph.get(change.id)
    return link.from_ if link else None


def touched(graph, cs):
    """Every object a change set touches: a link counts as part of its start."""
    ids = {change.id for change in cs.changes}
    return ids | {start for change in cs.changes if (start := start_of_link(graph, change))}


def edits_content(graph, cs):
    """The touched objects whose content changes, not only their status."""
    ids = {change.id for change in cs.changes if change.op != "set" or change.set.keys() != {"status"}}
    return ids | {start for change in cs.changes if (start := start_of_link(graph, change))}


def apply(graph, cs, seq):
    """Apply a change set to `graph` in place. Returns the IDs that changed."""
    ids, content = touched(graph, cs), edits_content(graph, cs)
    existing = {id for id in ids if graph.get(id)}
    sets_status = {change.id for change in cs.changes if "status" in change.set or change.op == "restore"}
    vouched = {change.id for change in cs.changes if change.set.get("status") in VOUCHED}

    for change in cs.changes:
        if change.op == "create":
            fields = {} if change.from_ else {"status": "draft"}
            graph.objects[change.id] = Object(
                change.id, change.kind, change.from_, change.to, fields=merge(fields, change.set), status_seq=seq
            )
            continue
        old = graph.get(change.id)
        if change.op == "restore":  # back as a draft that nothing has replaced
            fresh = {"successor": None} if old.is_link else {"successor": None, "status": "draft"}
            graph.objects[change.id] = replace(old, fields=merge(old.fields, fresh), retired=False)
        else:
            graph.objects[change.id] = replace(
                old, fields=merge(old.fields, change.set), retired=change.op == "retire"
            )

    for id in ids:
        new = graph.get(id)
        if id in existing:
            new = replace(new, version=new.version + 1)
        if id in sets_status:
            new = replace(new, status_seq=seq)
        elif id in content and new.status == "reviewed":
            new = replace(new, fields=merge(new.fields, {"status": "draft"}), status_seq=seq)
        if id in content:
            new = replace(new, author=cs.by, editors=new.editors | {cs.by}, content_seq=seq)
        if id in vouched:
            new = replace(new, editors=frozenset())
        graph.objects[id] = new
    return ids


def merge(fields, changes):
    """A patch over fields. Setting null clears a field."""
    return {name: value for name, value in {**fields, **changes}.items() if value is not None}


def broken_types(graph):
    """Types that links point at but the vault does not have, each with the live objects that use it."""
    uses = {}
    for link in graph.objects.values():
        if link.is_link and not link.retired and link.to.startswith("type:") and graph.vault.missing(link.to):
            if not graph.get(link.from_).retired:
                uses.setdefault(link.to, set()).add(link.from_)
    return {type: sorted(ids) for type, ids in sorted(uses.items())}


def broken_things(graph):
    """Systems and datastores that are gone but still matter, each with what is left behind."""
    left = {}
    for item in graph.systems.items.values():
        if item.gone:
            dataset, notes = item.fields.get("dataset"), graph.get(item.id)
            types = [t for t in graph.vault.here() if dataset and t.fields.get("dataset") == dataset]
            left[item.id] = sorted(t.id for t in types if not graph.store_of(t))
            left[item.id] += ["its own notes"] if notes and not notes.retired else []
    return {id: what for id, what in sorted(left.items()) if what}


def recheck(graph, id):
    """Why a reviewed or certified object needs a re-check. Empty when it does not."""
    this = graph.get(id)
    if this is None or this.retired or this.status not in VOUCHED:
        return []
    reasons = []
    if is_thing(id):
        missing, item = graph.systems.missing(id), graph.systems.get(id)
        reasons += [missing] if missing else []
        reasons += ["what the config says about it has changed"] if item and item.changed >= this.status_seq else []
    for target_id in sorted({link.to for link in graph.links_from(id)}):
        target = graph.get(target_id)
        if target is None:  # a type in the data layer
            missing = graph.vault.missing(target_id)
            reasons += [missing] if missing else []
        elif target.retired:
            reasons.append(f"{target_id} is retired")
        elif target.content_seq > this.status_seq:
            reasons.append(f"{target_id} has changed")
    return reasons
