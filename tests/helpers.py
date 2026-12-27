"""Short ways to write the records the tests need."""

from patchgraph.catalogue import Item
from patchgraph.records import parse

ANA, BO, CY = "person:ana", "person:bo", "person:cy"
BOT = "agent:claude"


def create(id, kind="metric", **set):
    return {"id": id, "op": "create", "kind": kind, "set": dotted(set)}


def link(id, from_, to, kind="link:uses"):
    return {"id": id, "op": "create", "kind": kind, "from": from_, "to": to, "set": {}}


def edit(id, base, set, expect):
    return {"id": id, "op": "set", "base": base, "set": set, "expect": expect}


def retire(id, base, successor=None):
    change = {"id": id, "op": "retire", "base": base, "set": {}, "expect": {}}
    if successor:
        change |= {"set": {"successor": successor}, "expect": {"successor": None}}
    return change


def restore(id, base):
    return {"id": id, "op": "restore", "base": base}


def submission(*changes, reason="because", schema="1", seen=0):
    """`seen` 0 is honest only while the object points at nothing in the graph that could have changed."""
    return {"reason": reason, "schema": schema, "seen": seen, "changes": list(changes)}


def change_set(*changes, by=ANA, id="cs:1", seen=0):
    return parse(submission(*changes, seen=seen), id=id, by=by, via="cli", at="2026-12-27T12:00:00Z")


def types(names, dataset=None):
    """{type ID: table name} as items loaded from dbt."""
    fields = {"dataset": dataset} if dataset else {}
    return [Item(id, "type", name, fields) for id, name in names.items()]


def dotted(fields):
    return {name.replace("__", "."): value for name, value in fields.items()}
