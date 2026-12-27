"""Try the write door from a terminal."""

import argparse
import json
import os
import sqlite3
import sys

from .door import Door
from .people import EVERYONE, Directory
from .records import Refused
from .systems import read_config
from .vault import read_manifest

DONE, REFUSED, WRONG_USE = 0, 1, 2


class WrongUse(Exception):
    pass


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")  # a terminal that cannot show an arrow still works
    args = _parser().parse_args(argv)
    try:
        if not args.db:
            raise WrongUse("--db needs a file name")
        args.run(args)
    except Refused as refused:
        for problem in refused.problems:
            _error(f"refused: {problem}")
        for id, now in refused.current.items():
            _error(f"now: {id} is at version {now['version']}, {json.dumps(now['fields'], ensure_ascii=False)}")
        return REFUSED
    except WrongUse as wrong:
        _error(str(wrong))
        return WRONG_USE
    except sqlite3.Error as error:
        _error(f"cannot use {args.db}: {error}")
        return WRONG_USE
    return DONE


def _parser():
    parser = argparse.ArgumentParser(prog="patchgraph", description=__doc__)
    parser.add_argument(
        "--db",
        default=os.environ.get("PATCHGRAPH_DB") or "patchgraph.db",
        help="the graph file (default: $PATCHGRAPH_DB, or patchgraph.db)",
    )
    parser.add_argument(
        "--people",
        default=os.environ.get("PATCHGRAPH_PEOPLE"),
        help="a JSON file with people and teams (default: $PATCHGRAPH_PEOPLE; without one, nobody has left)",
    )
    commands = parser.add_subparsers(required=True, metavar="command")

    def command(name, run, help, by=None, reason=False, **positional):
        sub = commands.add_parser(name, help=help, description=help)
        for argument, text in positional.items():
            sub.add_argument(argument, help=text)
        if by:
            sub.add_argument("--as", dest="by", required=by == "required", help="who you are, such as person:ana")
        if reason:
            sub.add_argument("--reason", required=True, help="why")
        sub.set_defaults(run=run)
        return sub

    waiting = {"id": "the change set, such as cs:3"}
    submit = command("submit", _submit, "send a change set", "required", file="a JSON file, or - for standard input")
    submit.add_argument("--wait", action="store_true", help="hold it for a yes even if it could apply at once")
    command("queue", _queue, "list what is waiting, with --as only what you can decide", "optional")
    command("accept", _accept, "say yes to a waiting change set", "required", **waiting)
    command("decline", _decline, "say no to a waiting change set", "required", True, **waiting)
    command("withdraw", _withdraw, "take back your own waiting change set", "required", True, **waiting)
    command("show", _show, "show an object as it is now", id="the object, such as 7f3a:12")
    command("history", _history, "list what happened to an object or a change set", id="7f3a:12 or cs:3")
    command("load", _load, "load the types in the data layer from dbt", file="dbt's target/manifest.json")
    command("load-systems", _load_systems, "load the systems and datastores from a config", file="a JSON file")
    command("orphans", _orphans, "list objects whose owner has left, and who can hand them over")
    command("rebuild", _rebuild, "recompute the current graph from the log and repair any difference")
    return parser


def _submit(args):
    submission = _read(args.file)
    done = Door(args.db, people=_people(args)).submit(submission, args.by, wait=args.wait)
    if done.event == "applied":
        return _applied(done)
    who = " or ".join(sorted(done.deciders)) if done.deciders else "any person"
    why = "; ".join(done.reasons) or f"waiting for {who}, as asked"
    stand_in = done.reasons and done.deciders != done.owners
    _print(f"{done.change_set} proposed: {why}" + (f"; {who} can decide" if stand_in else ""))


def _accept(args):
    _applied(_door(args).accept(args.id, args.by))


def _decline(args):
    _print(f"{_door(args).decline(args.id, args.by, args.reason).change_set} rejected")


def _withdraw(args):
    _print(f"{_door(args).withdraw(args.id, args.by, args.reason).change_set} rejected")


def _queue(args):
    waiting = _door(args).queue(args.by)
    if not waiting:
        _print("Nothing is waiting.")
    for item in waiting:
        cs = item.change_set
        _print(f"{cs.id}  {cs.by}  {_value(cs.reason)}")
        indent = " " * (len(cs.id) + 2)
        for change in cs.changes:
            now = item.objects.get(change.id)
            for line in _change(change, now):
                _print(indent + line)
            if now and change.base and change.base != now.version:
                _print(f"{indent}{change.id}  written against version {change.base}, now {now.version}")
        for problem in item.outdated:
            _print(f"{indent}outdated: {problem}")
        for line in item.standing:
            _print(indent + line)


def _change(change, now):
    """What a change would do. A link is shown with its ends, since it is part of the object it starts from."""
    if change.op == "create":
        fields = [f"{change.id}  {name}: null → {_value(new)}" for name, new in change.set.items()]
        return [f"{change.id}  create {_what(change)}", *fields]
    if change.op == "restore":
        return [f"{change.id}  restore {_what(now)}"]
    if change.op == "retire":
        successor = change.set.get("successor")
        return [f"{change.id}  retire {_what(now)}" + (f", succeeded by {successor}" if successor else "")]
    name = f"{change.id} ({_what(now)})" if now.is_link else change.id
    return [f"{name}  {key}: {_value(change.expect[key])} → {_value(new)}" for key, new in change.set.items()]


def _what(thing):
    return f"{thing.kind} from {thing.from_} to {thing.to}" if thing.from_ else thing.kind


def _show(args):
    view = _door(args).show(args.id)
    if view is None:
        raise Refused([f"{args.id} does not exist"])
    this, item = view.object, view.item
    kind = this.kind if this else item.kind
    if item and _renamed(item.id, item.name):
        kind += f", now named {item.name}"
    state = this and ("retired" if this.retired else this.status)
    parts = [args.id, kind, this and f"version {this.version}", state, view.owner and f"owned by {view.owner}"]
    _print("  ".join(filter(None, parts)))
    if this and this.is_link:
        _print(f"  from {this.from_} to {this.to}")
    if view.within:
        _print(f"  {'stored in' if item.kind == 'type' else 'part of'}: {view.within}")
    if view.holds:
        _print(f"  holds: {', '.join(view.holds)}")
    if view.gone:
        _print(f"  needs a new owner: {view.gone}")
    for reason in view.recheck:
        _print(f"  needs re-check: {reason}")
    if view.missing and view.missing not in view.recheck:
        _print(f"  {view.missing}")
    for name, value in sorted(item.fields.items() if item else ()):
        if name not in ("owner", "system"):
            _print(f"  {name}: {_value(value)}  (from {'the vault' if item.kind == 'type' else 'the config'})")
    for name, value in sorted(this.fields.items() if this else ()):
        if name not in ("status", "owner"):
            hidden = "  (not used, since the config gives it too)" if item and name in item.fields else ""
            _print(f"  {name}: {_value(value)}{hidden}")
    if this and item:
        _print(f"  last edited by {this.author}")
    for link in view.links:
        name = view.names.get(link.to)
        now = f", now named {name}" if name and _renamed(link.to, name) else ""
        _print(f"  {link.kind} → {link.to}{now}  ({link.id})")
    _print(f"  seen: {view.seen}")


def _history(args):
    door = _door(args)
    entries = door.history(args.id)
    if not entries:
        raise Refused([f"nothing is known about {args.id}"])
    for entry in entries:
        reason = entry.reason or door.store.change_set(entry.change_set).reason
        _print(f"{entry.seq}  {entry.at}  {entry.change_set}  {entry.event}  {_who(entry)}  {_value(reason)}")


def _who(entry):
    return entry.by + (f" for {' and '.join(entry.for_)}" if entry.for_ else "")


def _renamed(id, name):
    return id.partition(":")[2] != name


def _load(args):
    done = Door(args.db).load(_reading(args.file, read_manifest))
    _print(f"{done.count} types in the vault")
    _report(done, "table", "a table", "dbt")


def _load_systems(args):
    done = Door(args.db).load_systems(_reading(args.file, read_config))
    _print(f"{done.count} systems and datastores in the config")
    _report(done, "name", "one", "the config")


def _report(done, called, thing, place):
    for id, old, new in done.renamed:
        _print(f"renamed: {id}, from {old} to {new}")
    for id in done.changed:
        _print(f"changed: {id}")
    for id in done.new:
        _print(f"new: {id}")
    for id in done.back:
        name = done.names[id]
        by_name = not _renamed(id, name)  # nobody has said that it is the same one
        doubt = f"; if this is a different {called}, give it a graph_id of its own" if by_name else ""
        _print(f"back: {id}, the {called} {name}{doubt}")
    for id in done.gone:
        _print(f"gone: {id}")
    for id, used_by in done.broken.items():
        _print(f"{done.problems[id]} (used by {', '.join(used_by)})")
    lost = [id for id in done.broken if id in done.gone]
    if lost and done.new:
        _print(f"If {thing} was renamed, give it graph_id: {' or '.join(lost)} in {place} and load again.")
    if done.loose:
        _print(f"in no listed datastore: {', '.join(done.loose)}")


def _orphans(args):
    if not args.people:
        raise WrongUse("orphans needs --people, a file that says who has left")
    orphans = _door(args).orphans()
    if not orphans:
        _print("Every owner is here.")
    for orphan in orphans:
        who = " or ".join(sorted(orphan.speakers)) or "nobody"
        todo = "name another owner in the config" if orphan.in_config else f"{who} can hand it over"
        _print(f"{orphan.id}  {orphan.kind}  {orphan.gone}, {todo}")


def _rebuild(args):
    wrong = _door(args).rebuild()
    _print(f"Repaired from the log: {', '.join(wrong)}" if wrong else "The current graph matches the log.")


def _applied(done):
    versions = ", ".join(f"{id} is now version {version}" for id, version in done.versions.items())
    _print(f"{done.change_set} applied, {versions}")


def _door(args):
    if not os.path.exists(args.db):
        raise WrongUse(f"no graph at {args.db}; submit a change set to start one")
    return Door(args.db, people=_people(args))


def _people(args):
    return _reading(args.people, Directory.parse) if args.people else EVERYONE


def _reading(path, parse):
    """A file that is not a change set. When it makes no sense that is wrong use, not a refusal."""
    try:
        return parse(_read(path))
    except (Refused, ValueError) as error:
        raise WrongUse(f"cannot use {path}: {error}") from None


def _read(path):
    try:
        if path == "-":
            text = sys.stdin.read()
        else:
            with open(path, encoding="utf-8-sig") as file:
                text = file.read()
    except OSError as error:
        raise WrongUse(f"cannot read {path}: {error.strerror}") from None
    except UnicodeDecodeError:
        raise Refused([f"{path} is not UTF-8 text"]) from None
    try:
        return json.loads(text, object_pairs_hook=_no_repeats, parse_constant=_no_constant)
    except RecursionError:
        raise Refused([f"{path} is nested too deeply"]) from None
    except ValueError as error:
        raise Refused([f"{path} is not valid JSON: {error}"]) from None


def _no_repeats(pairs):
    names = [name for name, _ in pairs]
    for name in names:
        if names.count(name) > 1:
            raise ValueError(f"{name!r} appears twice in the same object")
    return dict(pairs)


def _no_constant(name):
    raise ValueError(f"{name} is not a JSON number")


def _value(value):
    return json.dumps(value, ensure_ascii=False)


def _clean(text):
    """Show control and direction characters as codes, so that text cannot pose as something else."""
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in text)


def _print(text):
    print(_clean(text))


def _error(text):
    print(_clean(text), file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
