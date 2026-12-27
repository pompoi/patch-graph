"""Change sets and changes: what a writer sends, checked for shape only.

Whether a change set fits the current graph is decided in `rules`.
"""

import copy
import math
import re
from dataclasses import dataclass, field

STATUSES = ("draft", "reviewed", "certified")
VOUCHED = ("reviewed", "certified")  # someone stands behind the object as it is
OPS = ("create", "set", "retire", "restore")
VIAS = ("ui", "mcp", "cli", "harvest")
FIXED = ("id", "kind", "from", "to")  # part of what an object is, not fields
KEPT = ("version", "retired")
RESERVED = ("type:", "person:", "agent:", "team:", "cs:")

ID = re.compile(r"[^\s:]+:\S+")
FIELD_NAME = re.compile(r"\S+")

SUBMISSION_KEYS = {"reason", "schema", "seen", "changes"}
CHANGE_KEYS = {
    "create": {"id", "op", "kind", "from", "to", "set"},
    "set": {"id", "op", "base", "set", "expect"},
    "retire": {"id", "op", "base", "set", "expect"},
    "restore": {"id", "op", "base"},
}


class Refused(Exception):
    """The door says no. Nothing was written.

    `current` holds the present state of objects the writer had wrong.
    """

    def __init__(self, problems, current=None):
        super().__init__("; ".join(problems))
        self.problems = list(problems)
        self.current = current or {}


@dataclass(frozen=True)
class Change:
    id: str
    op: str
    kind: str | None = None
    from_: str | None = None
    to: str | None = None
    base: int | None = None
    set: dict = field(default_factory=dict)
    expect: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ChangeSet:
    id: str
    by: str
    via: str
    at: str
    reason: str
    schema: str
    seen: int | None  # the last log entry its author had read
    changes: tuple[Change, ...]


def is_person(id):
    return isinstance(id, str) and id.startswith("person:") and bool(ID.fullmatch(id))


def is_team(id):
    return isinstance(id, str) and id.startswith("team:") and bool(ID.fullmatch(id))


def is_owner(id):
    return is_person(id) or is_team(id)


def is_writer(id):
    return isinstance(id, str) and id.startswith(("person:", "agent:")) and bool(ID.fullmatch(id))


def same(a, b):
    """Equality as JSON has it: 1 is 1.0, but true is not 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def parse(submission, *, id, by, via, at):
    """Turn a submission into a ChangeSet, or refuse it with every problem found."""
    if not isinstance(submission, dict):
        raise Refused(["a submission must be an object with reason, schema and changes"])
    if not _is_unicode(submission):
        raise Refused(["the submission holds text that is not valid Unicode"])

    problems = []
    if not is_writer(by):
        problems.append(f"by must be a person: or agent: ID, not {by!r}")
    if via not in VIAS:
        problems.append(f"via must be one of {', '.join(VIAS)}, not {via!r}")
    for key in sorted(submission.keys() - SUBMISSION_KEYS, key=str):
        problems.append(f"unknown key {key!r}")
    for key in ("reason", "schema"):
        value = submission.get(key)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{key} is required and must be text")

    seen = submission.get("seen")
    if seen is not None and (not isinstance(seen, int) or isinstance(seen, bool) or seen < 0):
        problems.append("seen must be the number of the last log entry you had read")

    raw = submission.get("changes")
    if not isinstance(raw, list) or not raw:
        problems.append("changes must be a list with at least one change")
        raw = []
    ids = set()
    for place, change in enumerate(raw, start=1):
        if not isinstance(change, dict):
            problems.append(f"change {place} must be an object")
            continue
        name = change.get("id")
        label = name if isinstance(name, str) and name else f"change {place}"
        problems += [f"{label}: {problem}" for problem in _change_problems(change)]
        if seen is None and _vouches(change):
            status = change["set"]["status"]
            problems.append(f"{label}: setting it to {status} needs seen, the last log entry you had read")
        if isinstance(name, str):
            if name in ids:
                problems.append(f"{name}: more than one change to the same object")
            ids.add(name)

    if problems:
        raise Refused(problems)
    return ChangeSet(
        id=id,
        by=by,
        via=via,
        at=at,
        reason=submission["reason"],
        schema=submission["schema"],
        seen=seen,
        changes=tuple(_change(change) for change in raw),
    )


def _change(raw):
    return Change(
        id=raw["id"],
        op=raw["op"],
        kind=raw.get("kind"),
        from_=raw.get("from"),
        to=raw.get("to"),
        base=raw.get("base"),
        set=copy.deepcopy(raw.get("set", {})),
        expect=copy.deepcopy(raw.get("expect", {})),
    )


def _change_problems(change):
    op = change.get("op")
    if not isinstance(op, str) or op not in OPS:
        return [f"op must be one of {', '.join(OPS)}, not {op!r}"]

    problems = []
    for key in sorted(change.keys() - CHANGE_KEYS[op], key=str):
        problems.append(f"{key!r} is not used on {op}")
    if not _is_id(change.get("id")):
        problems.append("id must look like prefix:rest, without spaces")

    fields = {}
    for key in ("set", "expect"):
        value = change.get(key, {})
        if isinstance(value, dict):
            fields[key] = value
            problems += _field_problems(key, value)
        else:
            fields[key] = {}
            problems.append(f"{key} must be an object")

    if op == "create":
        problems += _create_problems(change, fields["set"])
    else:
        base = change.get("base")
        if not isinstance(base, int) or isinstance(base, bool) or base < 1:
            problems.append("base must be the version the change was written against")
        for name in sorted(fields["set"].keys() - fields["expect"].keys(), key=str):
            problems.append(f"expect must name {name}, since set does")
        for name in fields["set"].keys() & fields["expect"].keys():
            again = name == "status" and fields["set"][name] in VOUCHED  # clears "needs re-check"
            if same(fields["set"][name], fields["expect"][name]) and not again:
                problems.append(f"{name}: set and expect are the same, so nothing would change")

    if op == "set":
        if not fields["set"]:
            problems.append("set must name at least one field")
        if "successor" in fields["set"]:
            problems.append("successor can only be set by retire")
    if op == "retire" and fields["set"].keys() - {"successor"}:
        problems.append("retire can only set successor")
    return problems


def _vouches(change):
    fields = change.get("set")
    return isinstance(fields, dict) and fields.get("status") in VOUCHED


def _create_problems(change, fields):
    problems = []
    kind, name = change.get("kind"), change.get("id")
    if not isinstance(kind, str) or not kind.strip():
        problems.append("kind is required on create")
        kind = ""
    if isinstance(name, str) and name.startswith(RESERVED):
        problems.append(f"{name.split(':')[0]}: IDs are not created through the door")
    if kind.startswith("link:"):
        for end in ("from", "to"):
            if not _is_id(change.get(end)):
                problems.append(f"a link needs {end}, an ID")
        for key in ("owner", "status"):
            if key in fields:
                problems.append(f"a link has no {key} of its own; it follows the object it starts from")
    elif "from" in change or "to" in change:
        problems.append("from and to are only used when kind is link:something")
    if fields.get("status", "draft") != "draft":
        problems.append("a new object starts as draft")
    if "successor" in fields:
        problems.append("successor can only be set by retire")
    return problems


def _field_problems(where, fields):
    problems = []
    for name, value in fields.items():
        if not isinstance(name, str) or not FIELD_NAME.fullmatch(name):
            problems.append(f"{name!r} is not a field name; use text without spaces")
        if name in FIXED:
            problems.append(f"{where} {name}: an object's {name} is fixed when it is created")
        if name in KEPT:
            problems.append(f"{where} {name}: this is kept by the door, not set by a writer")
        problem = _value_problem(value)
        if problem:
            problems.append(f"{where} {name}: {problem}")
    if where == "set":
        if "status" in fields and fields["status"] not in STATUSES:
            problems.append(f"status must be one of {', '.join(STATUSES)}")
        if fields.get("owner") is not None and not is_owner(fields["owner"]):
            problems.append("owner must be a person: or team: ID")
        if fields.get("successor") is not None and not _is_id(fields["successor"]):
            problems.append("successor must be an ID")
    return problems


def _value_problem(value):
    if isinstance(value, list):
        return next(filter(None, map(_value_problem, value)), None)
    if isinstance(value, dict):
        return "a value cannot be an object; use dotted field names such as target.filter"
    if isinstance(value, float) and not math.isfinite(value):
        return "not a number JSON can hold"
    if value is None or isinstance(value, (str, int, float)):
        return None
    return f"{type(value).__name__} is not a JSON value"


def _is_unicode(value):
    if isinstance(value, dict):
        return all(_is_unicode(part) for pair in value.items() for part in pair)
    if isinstance(value, list):
        return all(map(_is_unicode, value))
    return not isinstance(value, str) or not re.search("[\ud800-\udfff]", value)


def _is_id(value):
    return isinstance(value, str) and bool(ID.fullmatch(value))
