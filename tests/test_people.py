"""Who speaks for an owner: teams, people who have left, and the steward."""

import json

import pytest

from helpers import ANA, BO, BOT, CY, create, edit, link, retire, submission
from patchgraph.door import Door
from patchgraph.people import EVERYONE, Directory
from patchgraph.records import Refused

DEE, EVE = "person:dee", "person:eve"
DATA, SALES, EMPTY = "team:data", "team:sales", "team:empty"


def directory(left=(), steward=DEE, **more):
    """Ana sells. Bo and Cy are on the data team. Dee is the steward, and Eve has no team."""
    teams = {ANA: [SALES], BO: [DATA], CY: [DATA], DEE: [], EVE: [], "person:old": [EMPTY]} | more
    left = {"person:old", *left}
    people = {id: {"teams": t, **({"left": True} if id in left else {})} for id, t in teams.items()}
    return Directory.parse({"steward": steward, "people": people})


def test_an_owner_who_is_here_speaks_alone():
    assert directory().speakers(BO) == {BO}
    assert directory().gone(BO) is None


def test_a_team_speaks_through_any_member_who_is_here():
    assert directory().speakers(DATA) == {BO, CY}
    assert directory(left=[BO]).speakers(DATA) == {CY}


def test_the_team_steps_in_for_someone_who_has_left():
    people = directory(left=[BO])
    assert people.speakers(BO) == {CY} and people.gone(BO) == "person:bo has left"


def test_the_steward_steps_in_only_when_nobody_else_can():
    everyone_left = directory(left=[BO, CY])
    for owner in (BO, CY, DATA, EMPTY, "person:nobody", "team:nobody"):
        assert everyone_left.speakers(owner) == {DEE}, owner
    assert directory(left=[EVE]).speakers(EVE) == {DEE}
    assert DEE not in directory(left=[BO]).speakers(BO)
    assert directory(left=[EVE], steward=SALES).speakers(EVE) == {ANA}
    assert directory(left=[EVE, DEE]).speakers(EVE) == set()
    assert directory(left=[EVE], steward=None).speakers(EVE) == set()


def test_without_a_directory_everyone_speaks_for_themselves():
    assert EVERYONE.speakers(BO) == {BO} and EVERYONE.gone(BO) is None
    assert EVERYONE.speakers(DATA) == set() and "team:data" in EVERYONE.gone(DATA)


@pytest.mark.parametrize(
    "raw, says",
    [
        ([], "object"),
        ({}, "people"),
        ({"people": {}, "extra": 1}, "extra"),
        ({"people": {"ana": {}}}, "ana"),
        ({"people": {ANA: []}}, ANA),
        ({"people": {ANA: {"teams": "team:x"}}}, "teams"),
        ({"people": {ANA: {"teams": ["x"]}}}, "teams"),
        ({"people": {ANA: {"left": "yes"}}}, "left"),
        ({"people": {ANA: {"gone": True}}}, "gone"),
        ({"people": {ANA: {}}, "steward": "person:zed"}, "person:zed"),
        ({"people": {ANA: {}}, "steward": "team:zed"}, "team:zed"),
        ({"people": {ANA: {}}, "steward": 3}, "steward"),
    ],
)
def test_a_directory_that_makes_no_sense_is_refused(raw, says):
    with pytest.raises(ValueError, match=says):
        Directory.parse(raw)


# through the door


@pytest.fixture
def door(tmp_path):
    """m:1 is Bo's, t:1 the data team's; both certified, at version 2."""
    door = Door(tmp_path / "graph.db", people=directory())
    door.submit(submission(create("m:1", name="a", owner=BO), create("t:1", name="a", owner=DATA)), ANA)
    door.submit(submission(edit("m:1", 1, {"status": "certified"}, {"status": "draft"})), BO)
    door.submit(submission(edit("t:1", 1, {"status": "certified"}, {"status": "draft"})), CY)
    return door


def rename(id, base=2):
    return edit(id, base, {"name": "b"}, {"name": "a"})


def refused(call, *args):
    with pytest.raises(Refused) as error:
        call(*args)
    return "\n".join(error.value.problems)


def test_a_member_edits_what_the_team_owns_at_once(door):
    done = door.submit(submission(rename("t:1")), CY)
    assert done.event == "applied"
    assert door.history(done.change_set)[0].for_ == (DATA,)


def test_anyone_else_waits_for_any_one_member(door):
    held = door.submit(submission(rename("t:1")), ANA)
    assert (held.event, held.deciders) == ("proposed", {BO, CY})
    assert "only person:bo or person:cy" in refused(door.accept, held.change_set, DEE)
    door.accept(held.change_set, BO)
    assert [(e.event, e.by, e.for_) for e in door.history(held.change_set)] == [
        ("proposed", ANA, ()), ("applied", BO, (DATA,)),
    ]


def test_an_agent_never_speaks_for_a_team(door):
    held = door.submit(submission(rename("t:1")), BOT)
    assert held.event == "proposed"
    refused(door.accept, held.change_set, BOT)


def test_the_team_decides_when_the_owner_has_left(door):
    held = door.submit(submission(rename("m:1")), ANA).change_set
    assert "only person:bo" in refused(door.accept, held, CY)
    door.people = directory(left=[BO])
    assert door.show("m:1").gone == "person:bo has left"
    [waiting] = door.queue(by=CY)
    assert waiting.deciders == {CY}
    assert waiting.standing == ["you can decide as a member of team:data, because person:bo has left"]
    assert door.queue(by=DEE) == []
    door.accept(held, CY)
    assert door.history(held)[-1].for_ == (BO,)
    assert door.show("m:1").object.owner == BO


def test_someone_who_has_left_can_do_nothing(door):
    held = door.submit(submission(rename("m:1")), ANA).change_set
    own = door.submit(submission(rename("t:1")), ANA).change_set
    door.people = directory(left=[BO, ANA])
    assert "has left" in refused(door.accept, held, BO)
    assert "has left" in refused(door.decline, held, BO, "no")
    assert "has left" in refused(door.withdraw, own, ANA, "no")
    assert "has left" in refused(door.submit, submission(create("x:1")), BO)
    assert "not in the directory" in refused(door.submit, submission(create("x:1")), "person:zed")
    assert door.queue(by=BO) == []


def test_a_team_mate_can_hand_over_and_retire(door):
    door.people = directory(left=[BO])
    assert door.submit(submission(edit("m:1", 2, {"owner": CY}, {"owner": BO})), CY).event == "applied"
    assert door.show("m:1").gone is None
    assert door.submit(submission(retire("t:1", 2)), CY).event == "applied"


def test_the_steward_acts_only_when_nobody_else_can(door):
    assert door.submit(submission(rename("m:1")), DEE).event == "proposed"
    door.people = directory(left=[BO])
    assert door.submit(submission(rename("m:1")), DEE).event == "proposed"
    door.people = directory(left=[BO, CY])
    assert door.queue(by=DEE)[0].standing == ["you can decide as the steward, because person:bo has left"]
    done = door.submit(submission(rename("t:1")), DEE)
    assert (done.event, door.history(done.change_set)[0].for_) == ("applied", (DATA,))


def test_when_nobody_can_speak_the_door_says_so(door):
    held = door.submit(submission(rename("m:1")), ANA).change_set
    door.people = directory(left=[BO, CY, DEE])
    assert "nobody can speak for person:bo" in refused(door.submit, submission(rename("m:1")), ANA)
    assert "nobody can speak for person:bo" in refused(door.accept, held, ANA)
    assert "nobody" in refused(door.decline, held, ANA, "no")
    assert "nobody can speak for person:bo" in door.queue()[0].outdated[0]


def test_nothing_is_held_for_nobody(door):
    door.submit(submission(create("d:1", name="a", owner=BO)), ANA)
    door.people = directory(left=[BO, CY, DEE])
    assert "nobody can speak for person:bo" in refused(door.submit, submission(rename("d:1", 1)), ANA, "cli", True)
    assert door.submit(submission(rename("d:1", 1)), ANA).event == "applied"


def test_new_owners_must_be_known_and_here(door):
    for owner, says in (("person:boo", "not in the directory"), ("person:old", "has left"), (EMPTY, "no members"),
                        ("team:typo", "not in the directory")):
        assert says in refused(door.submit, submission(create("x:1", owner=owner)), ANA)
        assert says in refused(door.submit, submission(edit("m:1", 2, {"owner": owner}, {"owner": BO})), BO)
    held = door.submit(submission(edit("m:1", 2, {"owner": EVE}, {"owner": BO})), ANA).change_set
    door.people = directory(left=[EVE])
    assert "person:eve has left" in refused(door.accept, held, BO)


def test_one_person_who_speaks_for_two_owners_is_enough(door):
    both = submission(rename("m:1"), rename("t:1"))
    held = door.submit(both, ANA)
    assert held.deciders == {BO}
    assert "only person:bo" in refused(door.accept, held.change_set, CY)
    door.accept(held.change_set, BO)
    assert door.history(held.change_set)[-1].for_ == (DATA,)
    door.submit(submission(create("s:1", name="a", owner=ANA)), ANA)
    door.submit(submission(edit("s:1", 1, {"status": "certified"}, {"status": "draft"})), ANA)
    assert "split" in refused(door.submit, submission(rename("s:1"), edit("m:1", 3, {"name": "c"}, {"name": "b"})), EVE)


def test_when_nobody_speaks_for_all_owners_any_more_each_can_still_decline(door):
    held = door.submit(submission(rename("m:1"), rename("t:1")), ANA).change_set
    door.people = directory(**{BO: [SALES]})
    assert "split" in refused(door.accept, held, BO)
    assert [w.deciders for w in door.queue(by=CY)] == [{BO, CY}]
    door.decline(held, CY, "no")
    assert door.history(held)[-1].for_ == (DATA,)


def test_someone_who_has_left_is_not_any_person(door):
    door.submit(submission(create("d:1", name="a")), ANA)
    door.submit(submission(rename("d:1", 1)), ANA, "cli", True)
    assert len(door.queue(by=BO)) == 1
    door.people = directory(left=[BO])
    assert door.queue(by=BO) == [] and len(door.queue(by=CY)) == 1


def test_teams_are_not_made_through_the_door(door):
    assert "team: IDs are not created" in refused(door.submit, submission(create("team:new")), ANA)


def test_an_author_who_has_left_no_longer_counts_as_a_yes(door):
    door.submit(submission(create("s:1", name="a", owner=ANA)), ANA)
    door.submit(submission(edit("s:1", 1, {"status": "certified"}, {"status": "draft"})), ANA)
    held = door.submit(submission(rename("s:1")), ANA, "cli", True).change_set
    door.people = directory(left=[ANA], **{EVE: [SALES]})
    assert "only person:eve" in refused(door.accept, held, BO)
    door.accept(held, EVE)
    assert door.history(held)[-1].for_ == (ANA,)


def test_a_held_change_with_no_yes_required_still_goes_to_whoever_speaks_for_the_owner(door):
    door.submit(submission(create("d:1", name="a", owner=BO)), ANA)
    held = door.submit(submission(rename("d:1", 1)), BOT, "cli", True)
    door.people = directory(left=[BO])
    door.decline(held.change_set, CY, "no")
    assert door.history(held.change_set)[-1].for_ == (BO,)


def test_orphans_lists_what_needs_a_new_owner(door):
    door.submit(submission(create("d:1", owner=BO), create("d:2"), link("l:1", "d:1", "m:1")), ANA)
    door.submit(submission(create("d:3", owner=BO)), ANA)
    door.submit(submission(retire("d:3", 1)), BO)
    assert door.orphans() == []
    door.people = directory(left=[BO])
    assert [(o.object.id, o.gone, o.speakers) for o in door.orphans()] == [
        ("d:1", "person:bo has left", {CY}), ("m:1", "person:bo has left", {CY}),
    ]


def test_rebuilding_does_not_depend_on_who_has_left_since(door):
    door.submit(submission(rename("m:1")), BO)
    door.people = directory(left=[BO, CY, DEE])
    assert door.rebuild() == []


def test_the_log_keeps_on_whose_behalf(door):
    [(stored,)] = door.store.db.execute('SELECT "for" FROM log WHERE seq = 3').fetchall()
    assert json.loads(stored) == [DATA]
