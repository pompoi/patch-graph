import json

import pytest

from helpers import ANA, change_set, create, edit, link, retire, submission
from patchgraph.records import Refused, parse, same


def problems(sub, by=ANA, via="cli"):
    with pytest.raises(Refused) as refused:
        parse(sub, id="cs:1", by=by, via=via, at="t")
    return "\n".join(refused.value.problems)


def changed(change, **extra):
    return submission({**change, **extra})


def test_a_good_change_set_keeps_what_was_written():
    cs = change_set(edit("a:1", 7, {"target.filter": "x"}, {"target.filter": "y"}))
    [change] = cs.changes
    assert (cs.by, cs.reason, cs.schema) == (ANA, "because", "1")
    assert (change.op, change.base, change.set, change.expect) == (
        "set", 7, {"target.filter": "x"}, {"target.filter": "y"},
    )


@pytest.mark.parametrize(
    "sub, says",
    [
        ([], "must be an object"),
        ({**submission(create("a:1")), "state": "applied"}, "state"),
        (submission(create("a:1", name=["\ud800"])), "Unicode"),
        ({"schema": "1", "changes": [create("a:1")]}, "reason"),
        (submission(create("a:1"), reason="  "), "reason"),
        ({"reason": "r", "changes": [create("a:1")]}, "schema"),
        (submission(), "changes"),
        (submission(create("a:1"), seen="1"), "seen"),
        (submission(create("a:1"), seen=True), "seen"),
        (submission(create("a:1"), seen=-1), "seen"),
        (submission(edit("a:1", 1, {"status": "certified"}, {"status": "draft"}), seen=None), "seen"),
        (submission(edit("a:1", 1, {"status": "reviewed"}, {"status": "draft"}), seen=None), "seen"),
        (submission(edit("a:1", 1, {"x": 1}, {"x": 1})), "nothing would change"),
        (submission(edit("a:1", 1, {"x": None}, {"x": None})), "nothing would change"),
        (submission(edit("a:1", 1, {"x": 1, "y": 2}, {"x": 1, "y": 1})), "x: "),
        (submission(edit("a:1", 1, {"status": "draft"}, {"status": "draft"})), "nothing would change"),
        (submission("nope"), "must be an object"),
        (changed(edit("a:1", 1, {"x": 1}, {"x": 2}), expects={}), "expects"),
        (changed(create("a:1"), op="delete"), "op"),
        (changed(create("no-colon")), "id"),
        (changed(create("a:1"), kind=""), "kind"),
        (changed(create("a:1"), base=1), "base"),
        (changed(create("a:1"), expect={"x": 1}), "expect"),
        (submission(edit("a:1", 1, {}, {})), "set"),
        (submission(edit("a:1", 1, {"x": 1}, {})), "expect"),
        (submission(edit("a:1", None, {"x": 1}, {"x": 2})), "base"),
        (submission(edit("a:1", True, {"x": 1}, {"x": 2})), "base"),
        (changed(edit("a:1", 1, {"x": 1}, {"x": 2}), kind="metric"), "kind"),
        (submission(edit("a:1", 1, {"x": {"y": 1}}, {"x": None})), "dotted"),
        (submission(edit("a:1", 1, {"x": [{"y": 1}]}, {"x": None})), "dotted"),
        (submission(edit("a:1", 1, {"x": float("nan")}, {"x": None})), "number"),
        (submission(edit("a:1", 1, {"x": 1}, {"x": float("inf")})), "number"),
        (submission(edit("a:1", 1, {" ": 1}, {" ": None})), "field name"),
        (submission(edit("a:1", 1, {"x": 1}, {"x": 2}), retire("a:1", 1)), "more than one change"),
        (submission(create("a:1", status="certified")), "draft"),
        (submission(edit("a:1", 1, {"status": "great"}, {"status": "draft"})), "status"),
        (submission(edit("a:1", 1, {"owner": "agent:x"}, {"owner": None})), "owner"),
        (submission(edit("a:1", 1, {"successor": "a:2"}, {"successor": None})), "successor"),
        (changed(retire("a:1", 1), set={"x": 1}, expect={"x": 2}), "successor"),
        (changed(create("a:1"), **{"from": "a:2", "to": "a:3"}), "link"),
        (submission(create("a:1", kind="link:uses")), "from"),
        (changed(link("a:1", "a:2", "a:3"), set={"owner": ANA}), "owner"),
        (submission(edit("l:1", 1, {"to": "a:3"}, {"to": None})), "fixed when it is created"),
        (submission(edit("l:1", 1, {"from": "a:3"}, {"from": "a:2"})), "fixed when it is created"),
        (submission(edit("a:1", 1, {"kind": "x"}, {"kind": None})), "fixed when it is created"),
        (submission(edit("a:1", 1, {"x": 1}, {"x": None, "to": "a:2"})), "fixed when it is created"),
        (submission(create("a:1", version=4)), "kept by the door"),
        (submission(create("a:1", successor="a:2")), "successor"),
        (submission(edit("a:1", 0, {"x": 1}, {"x": 2})), "base"),
        (submission(create("type:hub")), "type:"),
        (submission(create("person:x")), "person:"),
    ],
)
def test_bad_shapes_are_refused_by_name(sub, says):
    assert says in problems(sub)


def test_seen_may_be_left_out_of_an_ordinary_edit():
    sub = submission(edit("a:1", 1, {"x": 1}, {"x": True}))
    del sub["seen"]
    assert parse(sub, id="cs:1", by=ANA, via="cli", at="t").seen is None


def test_the_same_status_may_be_set_again():
    for status in ("reviewed", "certified"):
        change_set(edit("a:1", 1, {"status": status}, {"status": status}))


def test_every_problem_is_reported_at_once():
    text = problems({"schema": "1", "changes": [{**create("a:1"), "typo": 1, "base": 3}]})
    assert "reason" in text and "typo" in text and "base" in text


def test_the_writer_must_be_a_person_or_an_agent():
    assert "person:" in problems(submission(create("a:1")), by="ana")
    assert "via" in problems(submission(create("a:1")), via="fax")


def test_equality_is_json_equality():
    assert same(1, 1.0) and same(None, None) and same([1, "a"], [1, "a"])
    assert not same(True, 1) and not same(0, False) and not same([True], [1])
    assert not same("1", 1) and not same(None, "") and not same([1], [1, 2])


def test_a_change_set_cannot_be_edited():
    sub = submission(create("a:1", tags=["x"]))
    cs = parse(sub, id="cs:1", by=ANA, via="cli", at="t")
    sub["changes"][0]["set"]["tags"].append("y")
    assert cs.changes[0].set == {"tags": ["x"]}
    with pytest.raises(AttributeError):
        cs.reason = "other"
    json.dumps(cs.changes[0].set)
