"""Systems and datastores, as the config lists them.

    {"systems": {name: fields}, "datastores": {name: {"system": name, ...}}}

An ID is the first name a thing had; after a rename, `graph_id` keeps it. A
datastore's `dataset` is where dbt puts its tables, which says what it holds.
"""

from .catalogue import Item, identify
from .records import FIELD_NAME, FIXED, KEPT, is_owner, value_problem

PREFIXES = ("system:", "store:")
NOT_FIELDS = (*FIXED, *KEPT, "name", "status", "successor")


def is_thing(id):
    return id.startswith(PREFIXES)


def read_config(raw):
    """The systems and datastores in a config, or raise ValueError."""
    if not isinstance(raw, dict):
        raise ValueError("a config must be an object with systems and datastores")
    for key in raw.keys() - {"systems", "datastores"}:
        raise ValueError(f"unknown key {key!r}")
    systems = _section(raw, "systems", "system", "system")
    stores = _section(raw, "datastores", "datastore", "store")
    if not systems and not stores:
        raise ValueError("it lists nothing")
    ids, datasets = {item.name: item.id for item in systems}, {}
    for store in stores:
        system, dataset = store.fields.get("system"), store.fields.get("dataset")
        if not isinstance(system, str) or system not in ids:
            raise ValueError(f"{store.name}: system must name one of the systems, not {system!r}")
        store.fields["system"] = ids[system]
        if dataset is not None and datasets.setdefault(str(dataset), store.name) != store.name:
            raise ValueError(f"{datasets[str(dataset)]} and {store.name} both have the dataset {dataset}")
    return systems + stores


def _section(raw, key, kind, prefix):
    section = raw.get(key, {})
    if not isinstance(section, dict):
        raise ValueError(f"{key} must be an object with one entry per {kind}")
    items, names = [], {}
    for name, entry in section.items():
        if not isinstance(entry, dict):
            raise ValueError(f"{name} must be an object")
        fields = {field: value for field, value in entry.items() if field != "graph_id" and value is not None}
        for field, value in fields.items():
            if field in NOT_FIELDS or not FIELD_NAME.fullmatch(field):
                raise ValueError(f"{name}: {field!r} cannot be used as a field in the config")
            if value_problem(value):
                raise ValueError(f"{name}: {field}: {value_problem(value)}")
        if "owner" in fields and not is_owner(fields["owner"]):
            raise ValueError(f"{name}: owner must be a person: or team: ID")
        id = identify(prefix, name, entry.get("graph_id"), names)
        names[id] = name
        items.append(Item(id, kind, name, fields))
    return items
