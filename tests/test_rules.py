import pytest

from helpers import ANA, BO, BOT, CY, change_set, create, edit, link, retire
from patchgraph import rules
from patchgraph.graph import Graph, apply
from patchgraph.records import Refused


def world(status="draft", owner=BO):
    """m:1 by Ana, owned by Bo, with a link to type:hub, at the given status."""
    graph = Graph()
    steps = [change_set(create("m:1", name="a", unit="n", owner=owner), link("l:1", "m:1", "type:hub"))]
    steps += [change_set(create("m:2", name="other", owner=CY)), change_set(create("r:1"), by=CY)]
    if status != "draft":
        steps.append(change_set(edit("m:1", 1, {"status": status}, {"status": "draft"}), by=BO))
    for seq, cs in enumerate(steps, start=1):
        rules.check(graph, cs)
        apply(graph, cs, seq)
    return graph


def refused(graph, *changes, by=ANA):
    with pytest.raises(Refused) as error:
        rules.check(graph, change_set(*changes, by=by))
    return error.value


def says(graph, *changes, by=ANA):
    return "\n".join(refused(graph, *changes, by=by).problems)


# expect and base


def test_expect_must_match_and_the_current_values_come_back():
    error = refused(world(), edit("m:1", 1, {"name": "b"}, {"name": "old"}))
    assert "name" in error.problems[0] and "'a'" in error.problems[0]
    assert error.current["m:1"]["version"] == 1 and error.current["m:1"]["fields"]["name"] == "a"


def test_expect_may_name_other_fields_and_null_means_no_value():
    graph = world()
    rules.check(graph, change_set(edit("m:1", 1, {"note": "x"}, {"note": None, "unit": "n"})))
    assert "unit" in says(graph, edit("m:1", 1, {"note": "x"}, {"note": None, "unit": "kg"}))


def test_an_old_base_is_fine_for_a_field_but_not_for_the_whole_object():
    graph = world()
    apply(graph, change_set(edit("m:1", 1, {"unit": "kg"}, {"unit": "n"})), 9)
    rules.check(graph, change_set(edit("m:1", 1, {"name": "b"}, {"name": "a"})))
    assert "version 2" in says(graph, retire("m:1", 1), by=BO)
    assert "version 2" in says(graph, edit("m:1", 1, {"status": "certified"}, {"status": "draft"}), by=BO)
    assert "version 2" in says(graph, edit("m:1", 1, {"status": "reviewed"}, {"status": "draft"}), by=BO)


def test_a_new_link_also_makes_the_base_old():
    graph = world()
    apply(graph, change_set(link("l:2", "m:1", "type:other")), 9)
    assert "version 2" in says(graph, edit("m:1", 1, {"status": "certified"}, {"status": "draft"}), by=BO)


def test_a_base_from_the_future_is_refused():
    assert "version 1" in says(world(), edit("m:1", 5, {"name": "b"}, {"name": "a"}))


# what exists


def test_ids_must_be_new_on_create_and_known_otherwise():
    assert "already exists" in says(world(), create("m:1"))
    assert "does not exist" in says(world(), edit("m:9", 1, {"x": 1}, {"x": None}))


def test_a_retired_object_takes_nothing_more():
    graph = world()
    apply(graph, change_set(retire("m:1", 1), by=BO), 9)
    assert "retired" in says(graph, edit("m:1", 2, {"name": "b"}, {"name": "a"}))
    assert "retired" in says(graph, link("l:2", "m:1", "type:x"))
    assert "retired" in says(graph, link("l:2", "r:1", "m:1"))
    assert "retired" in says(graph, retire("l:1", 1))
    assert "already exists" in says(graph, create("m:1"))


def test_links_join_live_objects():
    graph = world()
    assert "m:9" in says(graph, link("l:2", "r:1", "m:9"))
    assert "m:9" in says(graph, link("l:2", "m:9", "m:1"))
    assert "link" in says(graph, link("l:2", "l:1", "m:1"))
    assert "link" in says(graph, link("l:2", "r:1", "l:1"))
    assert "type:hub" in says(graph, link("l:2", "type:hub", "m:1"))
    rules.check(graph, change_set(create("m:3"), link("l:2", "m:3", "m:1")))
    assert "m:1" in says(graph, retire("m:1", 1), link("l:2", "r:1", "m:1"), by=BO)


def test_a_successor_must_be_live():
    graph = world()
    rules.check(graph, change_set(retire("m:1", 1, "m:2"), by=BO))
    assert "m:9" in says(graph, retire("m:1", 1, "m:9"))
    assert "m:1" in says(graph, retire("m:1", 1, "m:1"))
    assert "successor" in says(graph, retire("m:1", 1, "m:2"), retire("m:2", 1, "m:1"))


def test_a_links_own_status_and_owner_cannot_be_set():
    assert "link" in says(world(), edit("l:1", 1, {"status": "certified"}, {"status": None}))
    assert "link" in says(world(), edit("l:1", 1, {"owner": BO}, {"owner": None}))


# whose yes is needed

TOUCHES = {
    "edit": [edit("m:1", 2, {"name": "b"}, {"name": "a"})],
    "new field": [edit("m:1", 2, {"note": "b"}, {"note": None})],
    "owner": [edit("m:1", 2, {"owner": ANA}, {"owner": BO})],
    "status": [edit("m:1", 2, {"status": "draft"}, {"status": "certified"})],
    "certify again": [edit("m:1", 2, {"status": "certified"}, {"status": "certified"})],
    "retire": [retire("m:1", 2)],
    "link added": [link("l:2", "m:1", "type:x")],
    "link edited": [edit("l:1", 1, {"note": "x"}, {"note": None})],
    "link retired": [retire("l:1", 1)],
    "hidden among others": [create("x:1"), edit("m:2", 1, {"name": "z"}, {"name": "other"}), retire("l:1", 1)],
}


@pytest.mark.parametrize("way", TOUCHES)
def test_every_way_to_touch_a_certified_object_needs_its_owner(way):
    graph = world("certified")
    for by in (ANA, BOT):
        cs = change_set(*TOUCHES[way], by=by)
        rules.check(graph, cs)
        assert rules.required(graph, cs) == {BO}
        assert rules.deciders(graph, cs) == {BO}
    assert rules.required(graph, change_set(*TOUCHES[way], by=BO)) == set()


@pytest.mark.parametrize("status", ["draft", "reviewed"])
def test_nothing_waits_below_certified(status):
    graph = world(status)
    base = graph.get("m:1").version
    for change in (edit("m:1", base, {"name": "b"}, {"name": "a"}), link("l:2", "m:1", "type:x"), retire("m:1", base)):
        assert rules.required(graph, change_set(change)) == set()


def test_linking_to_a_certified_object_does_not_touch_it():
    assert rules.required(world("certified"), change_set(link("l:2", "r:1", "m:1"))) == set()


def test_certifying_needs_the_owner():
    graph = world()
    certify = edit("m:1", 1, {"status": "certified"}, {"status": "draft"})
    assert rules.required(graph, change_set(certify, by=BO)) == set()
    assert rules.required(graph, change_set(certify, by=BOT)) == {BO}


def test_an_object_without_an_owner_cannot_be_or_stay_certified():
    graph = world(owner=None)
    assert "no owner" in says(graph, edit("m:1", 1, {"status": "certified"}, {"status": "draft"}))
    claim = edit("m:1", 1, {"status": "certified", "owner": ANA}, {"status": "draft", "owner": None})
    assert "no owner" in says(graph, claim)
    assert "no owner" in says(world("certified"), edit("m:1", 2, {"owner": None}, {"owner": BO}), by=BO)


def test_two_owners_are_refused():
    graph = world("certified")
    apply(graph, change_set(edit("m:2", 1, {"status": "certified"}, {"status": "draft"}), by=CY), 9)
    both = [edit("m:1", 2, {"name": "b"}, {"name": "a"}), edit("m:2", 2, {"name": "b"}, {"name": "other"})]
    text = says(graph, *both)
    assert BO in text and CY in text and "split" in text
    rules.check(graph, change_set(*both, by=BO))
    assert rules.required(graph, change_set(*both, by=BO)) == {CY}


def test_who_decides_when_no_yes_is_required():
    graph = world(owner=None)
    assert rules.deciders(graph, change_set(edit("r:1", 1, {"x": 1}, {"x": None}))) is None
    assert rules.deciders(graph, change_set(edit("m:2", 1, {"x": 1}, {"x": None}))) == {CY}
    assert rules.deciders(graph, change_set(create("m:3", owner=BO), by=BOT)) == {BO}


# reviewing

REVIEW = edit("m:1", 1, {"status": "reviewed"}, {"status": "draft"})


def test_only_another_person_can_review():
    graph = world()
    rules.check(graph, change_set(REVIEW, by=BO))
    assert ANA in says(graph, REVIEW, by=ANA)
    assert "person" in says(graph, REVIEW, by=BOT)


def test_a_review_cannot_carry_an_edit():
    edited = edit("m:1", 1, {"status": "reviewed", "name": "b"}, {"status": "draft", "name": "a"})
    assert "review" in says(world(), edited, by=BO)
    assert "review" in says(world(), REVIEW, link("l:2", "m:1", "type:x"), by=BO)


def test_the_same_reviewer_can_review_again_but_the_author_still_cannot():
    graph = world("reviewed")
    again = edit("m:1", 2, {"status": "reviewed"}, {"status": "reviewed"})
    rules.check(graph, change_set(again, by=BO))
    assert ANA in says(graph, again, by=ANA)


def test_every_problem_is_reported_at_once():
    text = says(world(), edit("m:1", 1, {"name": "b"}, {"name": "zz"}), create("m:2"))
    assert "m:1" in text and "m:2" in text
