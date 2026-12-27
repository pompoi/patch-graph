"""The types in the data layer, as dbt describes them.

A type's ID is the name its table had first. After a rename, `graph_id` in the
table's dbt meta keeps the old ID.
"""

from .catalogue import Item, identify

PREFIXES = ("hub_", "link_", "event_")  # other models are types only if they have a graph_id


def read_manifest(raw):
    """The types in dbt's manifest.json, or raise ValueError."""
    nodes = raw.get("nodes") if isinstance(raw, dict) else None
    if not isinstance(nodes, dict):
        raise ValueError("this is not a dbt manifest: it has no nodes")
    items, names = [], {}
    for key, node in nodes.items():
        if not isinstance(node, dict):
            raise ValueError(f"{key} is not a dbt node")
        if node.get("resource_type") != "model" or node.get("version") != node.get("latest_version"):
            continue
        name = node.get("name")
        if not isinstance(name, str):
            raise ValueError(f"{key} has no name")
        given = _graph_id(node)
        if given is None and not name.startswith(PREFIXES):
            continue
        id = identify("type", name, given, names)
        names[id] = name
        dataset = (node.get("database"), node.get("schema"))
        fields = {"dataset": ".".join(dataset)} if all(isinstance(part, str) for part in dataset) else {}
        items.append(Item(id, "type", name, fields))
    if not items:
        raise ValueError(f"it holds no types: no model starts with {', '.join(PREFIXES)} or has a graph_id")
    return items


def _graph_id(node):
    config = node.get("config")
    meta = config.get("meta") if isinstance(config, dict) else None
    return meta.get("graph_id") if isinstance(meta, dict) else None
