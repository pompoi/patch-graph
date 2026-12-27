"""What the door checks, and whose yes a change set needs.

Pure functions over the current graph. They follow docs/02-record-format.md.
"""

from .graph import apply, edits_content, touched
from .people import EVERYONE
from .records import VOUCHED, Refused, is_person, same
from .systems import is_thing


def check(graph, cs, people=EVERYONE):
    """Refuse a change set that does not fit the current graph.

    Runs when a change set is written, and again when a waiting one is accepted.
    """
    problems, wrong = [], set()
    arriving = {change.id for change in cs.changes if change.op in ("create", "restore")}
    for change in cs.changes:
        found = _loaded(graph, change) or _exists(graph, change, arriving) or _fits(graph, change)
        problems += [f"{change.id}: {problem}" for problem in found]
        if found:
            wrong.add(change.id)
    if not problems:
        after = graph.copy()
        apply(after, cs, seq=0)
        problems = _ends(graph, after, cs) + _status(graph, after, cs) + _new_owners(cs, people)
    if not problems:
        problems = _askable(required(graph, cs, people), people)
    if problems:
        raise Refused(problems, {id: describe(graph.get(id)) for id in sorted(wrong) if graph.get(id)})


def required(graph, cs, people=EVERYONE):
    """The owners whose yes the change set still needs. The author has given it for whoever they speak for."""
    return {owner for owner, _ in _claims(graph, cs) if cs.by not in people.speakers(owner)}


def reasons(graph, cs, people=EVERYONE):
    """Why a change set has to wait. Empty when nothing requires it."""
    owners = required(graph, cs, people)
    found = [(people.gone(owner), reason) for owner, reason in _claims(graph, cs) if owner in owners]
    return [f"{reason} ({gone})" if gone else reason for gone, reason in found]


def _claims(graph, cs):
    """Each owner whose yes the change set takes, whoever wrote it, and why."""
    changes = {change.id: change for change in cs.changes}
    found = []
    for id in sorted(touched(graph, cs)):
        before, change = graph.get(id), changes.get(id)
        owner = graph.owner(id)
        if before is None or owner is None:
            continue
        only = f"only its owner, {owner}, can"
        if change and change.op == "restore":
            found.append((owner, f"{only} restore {id}"))
        elif before.status == "certified":
            found.append((owner, f"{id} is certified and owned by {owner}"))
        elif change and change.op == "retire":
            found.append((owner, f"{only} retire {id}"))
        elif change and "owner" in change.set:
            found.append((owner, f"{only} hand {id} over"))
        elif change and change.set.get("status") == "certified":
            found.append((owner, f"{only} certify {id}"))
    return found


def asked(graph, cs, people=EVERYONE):
    """The owners a waiting change set is put to: those it needs, or else those of whatever it touches."""
    new = {change.id: change.set.get("owner") for change in cs.changes if change.op == "create"}
    touches = {new.get(id) or graph.owner(id) for id in touched(graph, cs)} - {None}
    return required(graph, cs, people) or touches


def deciders(graph, cs, people=EVERYONE):
    """Who may accept or decline a waiting change set. None means any person, and an empty set nobody."""
    owners = asked(graph, cs, people)
    if not owners:
        return None
    speakers = [people.speakers(owner) for owner in owners]
    if required(graph, cs, people):
        # when nobody speaks for all of them it cannot be accepted, but any of them may still decline it
        return set.intersection(*speakers) or set.union(*speakers)
    return set.union(*speakers)


def spoken_for(graph, cs, people, author=False, decider=None):
    """The owners who did not say yes or no themselves, but had it said for them."""
    owners, voices = set(), {decider}
    if decider:
        owners |= {owner for owner in asked(graph, cs, people) if decider in people.speakers(owner)}
    if author:
        owners |= {owner for owner, _ in _claims(graph, cs)}
        voices.add(cs.by)
    return {owner for owner in owners if owner not in voices or people.gone(owner)}


def _askable(owners, people):
    silent = sorted(owner for owner in owners if not people.speakers(owner))
    if silent:
        return [f"nobody can speak for {owner}{_because(people.gone(owner))}" for owner in silent]
    if len(owners) > 1 and not set.intersection(*(people.speakers(owner) for owner in owners)):
        return [f"this needs a yes from {' and '.join(sorted(owners))}; split it, one change set per owner"]
    return []


def _because(gone):
    return f": {gone}" if gone else ""


def _new_owners(cs, people):
    named = [(change.id, change.set["owner"]) for change in cs.changes if change.set.get("owner")]
    return [f"{id}: cannot be given to an owner who is not here: {people.gone(o)}" for id, o in named if people.gone(o)]


def describe(object):
    return {"version": object.version, "retired": object.retired, "fields": dict(object.fields)}


def _loaded(graph, change):
    """What the config decides, a change cannot: which systems there are, how they connect, and their loaded fields."""
    for end in (change.from_, change.to):
        if end and is_thing(end):
            return [f"links cannot start or end at {end}; the config connects systems, and definitions use data types"]
    if not is_thing(change.id):
        return []
    item = graph.systems.get(change.id)
    if item is None:
        if change.op in ("create", "restore"):
            return [graph.systems.missing(change.id) or "is not in the config, since none has been loaded"]
        return []
    if change.op == "retire":
        return ["is still in the config; clear a field to take back what was written"]
    if change.op == "create" and change.kind != item.kind:
        return [f"its kind is {item.kind}, as the config says"]
    fixed = change.set.keys() & {*item.fields, "name"}
    return [f"{name} comes from the config; change it there" for name in sorted(fixed)]


def _exists(graph, change, arriving):
    this = graph.get(change.id)
    if change.op == "create":
        if this:
            return ["already exists; IDs are never reused"]
        if change.from_ and not graph.get(change.from_) and change.from_ not in arriving:
            return [f"from {change.from_} does not exist"]
        return []
    if this is None:
        return ["does not exist"]
    if change.op == "restore" and not this.retired:
        return ["is not retired"]
    if this.retired and change.op != "restore":
        return ["is retired and takes no changes; restore it first"]
    if this.is_link and graph.get(this.from_).retired and this.from_ not in arriving:
        return [f"starts from {this.from_}, which is retired"]
    return []


def _fits(graph, change):
    if change.op == "create":
        return []
    this, fields, problems = graph.get(change.id), graph.fields(change.id), []
    for name, seen in change.expect.items():
        now = fields.get(name)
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
    return change.op in ("retire", "restore") or change.set.get("status") in VOUCHED


def _ends(graph, after, cs):
    """Links and successors must lead to live objects once everything has applied."""
    problems = []
    for change in cs.changes:
        this = after.get(change.id)
        if change.op in ("create", "restore") and this.is_link:
            problems += _live(after, this.id, "from", this.from_)
            if this.to.startswith("type:"):
                missing = after.vault.missing(this.to)
                problems += [f"{this.id}: {missing}"] if missing else []
            else:
                problems += _live(after, this.id, "to", this.to)
        if change.set.get("successor"):
            problems += _live(after, change.id, "successor", change.set["successor"])
    return problems


def _live(after, id, end, target_id):
    if is_thing(target_id):
        return [f"{id}: {end} cannot be {target_id}, which comes from the config"]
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
        if status == "certified" and graph.owner(change.id) is None:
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
        new = after.get(id)
        if new.status == "certified" and after.owner(id) is None and graph.owner(id) is not None:
            problems.append(f"{id}: a certified object cannot be left with no owner")
    return problems
