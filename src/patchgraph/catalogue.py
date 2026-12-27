"""What is loaded from outside: types from dbt, systems and datastores from the config.

Loaded things have fixed IDs and are never written through the door. A thing that
goes is remembered, so that whatever relies on it can be flagged.
"""

from dataclasses import dataclass, field, replace

from .records import is_id


@dataclass(frozen=True)
class Item:
    id: str
    kind: str
    name: str  # what it is called now; the ID keeps the first name
    fields: dict = field(default_factory=dict)
    # kept by Catalogue.load
    added: int = 0  # the load it came with, or came back with
    gone: int | None = None  # the load it was missing from
    changed: int = 0  # the last log entry when its fields last changed
    owner: str | None = None  # the last owner it was loaded with


@dataclass(frozen=True)
class Catalogue:
    place: str  # where it is loaded from, for messages
    items: dict[str, Item] = field(default_factory=dict)  # those that are gone are kept
    loads: int = 0

    def load(self, found, seq=0):
        """The catalogue after loading `found`, the complete list of what there is now."""
        now, items = self.loads + 1, dict(self.items)
        for item in found:
            old = items.get(item.id)
            here = old and not old.gone
            items[item.id] = replace(
                item,
                added=old.added if here else now,
                changed=old.changed if here and old.fields == item.fields else seq,
                owner=item.fields.get("owner") or (old.owner if old else None),
            )
        for id in self.items.keys() - {item.id for item in found}:
            if not items[id].gone:
                items[id] = replace(items[id], gone=now)
        return replace(self, items=items, loads=now)

    def get(self, id):
        """An item that is there now, or None."""
        item = self.items.get(id)
        return item if item and not item.gone else None

    def here(self):
        return [item for item in self.items.values() if not item.gone]

    def missing(self, id):
        """Why nothing can rely on an ID, or None. Before the first load, nothing is known to be wrong."""
        if not self.loads or self.get(id):
            return None
        item = self.items.get(id)
        if item is None:
            return f"{id} is not in {self.place}"
        came = sorted(i.id for i in self.here() if i.added == item.gone and i.kind == item.kind)
        hint = f"; {' and '.join(came)} appeared when it went, so it may have been renamed" if came else ""
        return f"{id} is no longer in {self.place}{hint}"


def identify(prefix, name, given, found):
    """The fixed ID of a loaded thing: the one it was given, or else its name. `found` maps IDs to names so far."""
    id = f"{prefix}:{name}" if given is None else given
    if not is_id(id) or not id.startswith(f"{prefix}:"):
        raise ValueError(f"{name}: graph_id must look like {prefix}:name, without spaces, not {id!r}")
    if id in found:
        both = " and ".join(sorted((found[id], name)))
        raise ValueError(f"{both} both have the ID {id}; give the newer one a graph_id of its own")
    return id
