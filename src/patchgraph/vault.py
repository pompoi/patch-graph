"""The types in the data layer, as dbt describes them.

A type's ID is the name its table had first. After a rename, `graph_id` in the
table's dbt meta keeps the old ID. Types are loaded, never written through the door.
"""

from dataclasses import dataclass, field, replace

from .records import ID

PREFIXES = ("hub_", "link_", "event_")  # other models are types only if they have a graph_id


@dataclass(frozen=True)
class Type:
    id: str
    name: str  # what its table is called now
    added: int  # the load it came with, or came back with
    gone: int | None = None  # the load it was missing from


@dataclass(frozen=True)
class Vault:
    types: dict[str, Type] = field(default_factory=dict)  # those that are gone are kept
    loads: int = 0

    def load(self, names):
        """The vault after loading {type ID: table name}, the complete list of types there are now."""
        now, types = self.loads + 1, {}
        for id, old in self.types.items():
            types[id] = old if old.gone or id in names else replace(old, gone=now)
        for id, name in names.items():
            old = self.types.get(id)
            types[id] = Type(id, name, old.added if old and not old.gone else now)
        return Vault(types, now)

    def missing(self, id):
        """Why nothing can point at a type, or None. Before the first load, nothing is known to be wrong."""
        this = self.types.get(id)
        if not self.loads or this and not this.gone:
            return None
        if this is None:
            return f"{id} is not in the vault"
        came = sorted(t.id for t in self.types.values() if t.added == this.gone and not t.gone)
        hint = f"; {' and '.join(came)} appeared when it went, so it may have been renamed" if came else ""
        return f"{id} is no longer in the vault{hint}"


def read_manifest(raw):
    """{type ID: table name} from dbt's manifest.json, or raise ValueError."""
    nodes = raw.get("nodes") if isinstance(raw, dict) else None
    if not isinstance(nodes, dict):
        raise ValueError("this is not a dbt manifest: it has no nodes")
    found = {}
    for key, node in nodes.items():
        if not isinstance(node, dict):
            raise ValueError(f"{key} is not a dbt node")
        if node.get("resource_type") != "model" or node.get("version") != node.get("latest_version"):
            continue
        name = node.get("name")
        if not isinstance(name, str):
            raise ValueError(f"{key} has no name")
        id = _graph_id(node)
        if id is None and not name.startswith(PREFIXES):
            continue
        id = f"type:{name}" if id is None else id
        if not isinstance(id, str) or not id.startswith("type:") or not ID.fullmatch(id):
            raise ValueError(f"{name}: graph_id must look like type:hub_customer, not {id!r}")
        if id in found:
            both = " and ".join(sorted((found[id], name)))
            raise ValueError(f"{both} both have the ID {id}; give the newer one a graph_id of its own")
        found[id] = name
    if not found:
        raise ValueError(f"it holds no types: no model starts with {', '.join(PREFIXES)} or has a graph_id")
    return found


def _graph_id(node):
    config = node.get("config")
    meta = config.get("meta") if isinstance(config, dict) else None
    return meta.get("graph_id") if isinstance(meta, dict) else None
