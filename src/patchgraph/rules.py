"""What the door checks, and whose yes a change set needs.

Pure functions over the current graph. They follow docs/02-record-format.md.
"""

from .graph import apply, edits_content, touched
from .records import VOUCHED, Refused, is_person, same


def check(graph, cs):
    """Refuse a change set that does not fit the current graph.

    Runs when a change set is written, and again when a waiting one is accepted.
    """
    problems, wrong = [], set()
    created = {change.id for change in cs.changes if change.op == "create"}
    for change in cs.changes:
        found = _exists(graph, change, created) or _fits(graph, change)
        problems += [f"{change.id}: {problem}" for problem in found]
        if found:
            wrong.add(change.id)
    if not problems:
        after = graph.copy()
        apply(after, cs, seq=0)
        problems = _ends(graph, after, cs) + _status(graph, after, cs)
    if not problems:
        owners = required(graph, cs)
        if len(owners) > 1:
            problems = [f"this needs a yes from {' and '.join(sorted(owners))}; split it, one change set per owner"]
    if problems:
        raise Refused(problems, {id: describe(graph.get(id)) for id in sorted(wrong) if graph.get(id)})


def required(graph, cs):
    """The owners, other than the author, whose yes the change set needs."""
    return {owner for owner, _ in _yeses(graph, cs)}


def reasons(graph, cs):
    """Why a change set has to wait. Empty when nothing requires it."""
    return [reason for _, reason in _yeses(graph, cs)]


def _yeses(graph, cs):
    changes = {change.id: change for change in cs.changes}
    found = []
    for id in sorted(touched(graph, cs)):
        before, change = graph.get(id), changes.get(id)
        if before is None or before.owner in (None, cs.by):
            continue
        only = f"only its owner, {before.owner}, can"
        if before.status == "certified":
            found.append((before.owner, f"{id} is certified and owned by {before.owner}"))
        elif change and change.op == "retire":
            found.append((before.owner, f"{only} retire {id}"))
        elif change and "owner" in change.set:
            found.append((before.owner, f"{only} hand {id} over"))
        elif change and change.set.get("status") == "certified":
            found.append((before.owner, f"{only} certify {id}"))
    return found


def deciders(graph, cs):
    """Who may accept or decline a waiting change set. None means any person."""
    owners = required(graph, cs)
    if owners:
        return owners
    new = {change.id: change.set.get("owner") for change in cs.changes if change.op == "create"}
    return {new[id] if id in new else graph.get(id).owner for id in touched(graph, cs)} - {None} or None


def describe(object):
    return {"version": object.version, "retired": object.retired, "fields": dict(object.fields)}


def _exists(graph, change, created):
    this = graph.get(change.id)
    if change.op == "create":
        if this:
            return ["already exists; IDs are never reused"]
        if change.from_ and not graph.get(change.from_) and change.from_ not in created:
            return [f"from {change.from_} does not exist"]
        return []
    if this is None:
        return ["does not exist"]
    if this.retired:
        return ["is retired and takes no more changes"]
    if this.is_link and graph.get(this.from_).retired:
        return [f"starts from {this.from_}, which is retired"]
    return []


def _fits(graph, change):
    if change.op == "create":
        return []
    this, problems = graph.get(change.id), []
    for name, seen in change.expect.items():
        now = this.fields.get(name)
        if not same(seen, now):
            problems.append(f"{name} is now {now!r}, not {seen!r}")
    if change.base > this.version:
        problems.append(f"is at version {this.version}, so nobody has seen version {change.base}")
    elif change.base != this.version and _speaks_for_whole(change):
        problems.append(f"is now at version {this.version}, and this was written against version {change.base}")
    if this.is_link and change.set.keys() & {"owner", "status"}:
        problems.append("a link has no owner or status of its own; it follows the object it starts from")
    return problems


def _speaks_for_whole(change):
    return change.op == "retire" or change.set.get("status") in VOUCHED


def _ends(graph, after, cs):
    """Links and successors must lead to live objects once everything has applied."""
    problems = []
    for change in cs.changes:
        if change.op == "create" and change.from_:
            problems += _live(after, change.id, "from", change.from_)
            if not change.to.startswith("type:"):
                problems += _live(after, change.id, "to", change.to)
        if change.set.get("successor"):
            problems += _live(after, change.id, "successor", change.set["successor"])
    return problems


def _live(after, id, end, target_id):
    target = after.get(target_id)
    if target is None:
        return [f"{id}: {end} {target_id} does not exist"]
    if target.retired:
        return [f"{id}: {end} {target_id} is retired"]
    if target.is_link:
        return [f"{id}: {end} {target_id} is a link"]
    return []


def _status(graph, after, cs):
    problems = []
    content = edits_content(graph, cs)
    for change in cs.changes:
        before, status = graph.get(change.id), change.set.get("status")
        if status == "certified" and before.owner is None:
            problems.append(f"{change.id}: has no owner, so it cannot be certified")
        if status == "reviewed":
            if not is_person(cs.by):
                problems.append(f"{change.id}: only a person can mark it reviewed")
            if change.id in content:
                problems.append(f"{change.id}: a review cannot also edit the object")
            elif cs.by in before.editors | {before.author}:
                problems.append(f"{change.id}: {cs.by} has edited it, so someone else has to review it")
        if status in VOUCHED:
            for target_id in sorted({link.to for link in after.links_from(change.id)}):
                target = graph.get(target_id)
                if target and target.content_seq > cs.seen:
                    problems.append(f"{change.id}: it points at {target_id}, changed since log entry {cs.seen}")
    for id in sorted(touched(graph, cs)):
        new, before = after.get(id), graph.get(id)
        if new.status == "certified" and new.owner is None and before.owner is not None:
            problems.append(f"{id}: a certified object cannot be left with no owner")
    return problems
