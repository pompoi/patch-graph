"""Bringing back what was retired."""

import pytest

from helpers import ANA, BO, BOT, CY, create, edit, link, restore, retire, submission, types
from patchgraph.door import Door
from patchgraph.people import Directory
from patchgraph.records import Refused


@pytest.fixture
def door(tmp_path):
    """m:1 is Bo's, was certified, uses type:hub, and is retired in favour of m:2. Cy's r:1, certified, uses it."""
    door = Door(tmp_path / "graph.db")
    door.submit(submission(create("m:1", name="a", owner=BO), link("l:1", "m:1", "type:hub"), create("m:2")), ANA)
    door.submit(submission(certify("m:1", 1)), BO)
    door.submit(submission(create("r:1", owner=CY), link("l:2", "r:1", "m:1")), ANA)
    door.submit(submission(certify("r:1", 1), seen=3), CY)
    door.submit(submission(retire("m:1", 2, "m:2")), BO)
    return door


def certify(id, base):
    return edit(id, base, {"status": "certified"}, {"status": "draft"})


def refused(call, *args):
    with pytest.raises(Refused) as error:
        call(*args)
    return "\n".join(error.value.problems)


def test_it_comes_back_as_a_draft_with_its_fields_and_links(door):
    assert door.submit(submission(restore("m:1", 3)), BO).versions == {"m:1": 4}
    view = door.show("m:1")
    assert not view.object.retired and view.object.version == 4
    assert view.object.status_seq == view.object.content_seq == 6
    assert view.object.fields == {"name": "a", "owner": BO, "status": "draft"}
    assert [l.id for l in view.links] == ["l:1"]
    assert door.submit(submission(edit("m:1", 4, {"name": "b"}, {"name": "a"})), BO).event == "applied"
    assert [e.event for e in door.history("m:1")] == ["applied"] * 5
    assert door.rebuild() == []


def test_only_its_owner_can_bring_it_back(door):
    for by in (ANA, BOT):
        held = door.submit(submission(restore("m:1", 3)), by)
        assert (held.event, held.deciders) == ("proposed", {BO})
        assert held.reasons == ["only its owner, person:bo, can restore m:1"]
    door.accept(held.change_set, BO)
    assert door.show("m:1").object.status == "draft"


def test_the_team_can_when_the_owner_has_left(door):
    team = {"teams": ["team:x"]}
    door.people = Directory.parse({"people": {BO: team | {"left": True}, CY: team, ANA: {}}})
    done = door.submit(submission(restore("m:1", 3)), CY)
    assert done.event == "applied" and door.history(done.change_set)[0].for_ == (BO,)


def test_anyone_can_when_it_has_no_owner(door):
    door.submit(submission(retire("m:2", 1)), ANA)
    assert door.submit(submission(restore("m:2", 2)), CY).event == "applied"


def test_it_takes_the_latest_version_and_something_retired(door):
    assert "now at version 3" in refused(door.submit, submission(restore("m:1", 2)), BO)
    assert "m:2: is not retired" in refused(door.submit, submission(restore("m:2", 1)), BO)
    assert "does not exist" in refused(door.submit, submission(restore("m:9", 1)), BO)
    door.submit(submission(restore("m:1", 3)), BO)
    assert "is not retired" in refused(door.submit, submission(restore("m:1", 4)), BO)


def test_a_restore_says_nothing_else(door):
    for extra in ({"set": {"name": "b"}}, {"expect": {"name": "a"}}, {"kind": "metric"}):
        assert "not used on restore" in refused(door.submit, submission(restore("m:1", 3) | extra), BO)
    assert "base" in refused(door.submit, submission({"id": "m:1", "op": "restore"}), BO)


def test_a_retired_object_still_takes_nothing_else(door):
    assert "restore it first" in refused(door.submit, submission(edit("m:1", 3, {"name": "b"}, {"name": "a"})), BO)
    assert "never reused" in refused(door.submit, submission(create("m:1")), BO)
    assert "retired" in refused(door.submit, submission(edit("l:1", 1, {"note": "x"}, {"note": None})), BO)


def test_what_points_at_it_stays_flagged_until_someone_looks(door):
    assert door.show("r:1").recheck == ["m:1 is retired"]
    door.submit(submission(restore("m:1", 3)), BO)
    assert door.show("r:1").recheck == ["m:1 has changed"]
    again = edit("r:1", 2, {"status": "certified"}, {"status": "certified"})
    assert "m:1, changed since" in refused(door.submit, submission(again, seen=5), CY)
    door.submit(submission(again, seen=6), CY)
    assert door.show("r:1").recheck == []


def test_restoring_counts_as_an_edit(door):
    review = edit("m:1", 4, {"status": "reviewed"}, {"status": "draft"})
    door.submit(submission(restore("m:1", 3)), BO)
    assert "has edited it" in refused(door.submit, submission(review, seen=6), BO)
    assert door.submit(submission(review, seen=6), CY).event == "applied"


def test_a_link_comes_back_when_both_ends_are_there(door):
    door.submit(submission(retire("l:2", 1)), CY)
    assert "l:2: to m:1 is retired" in refused(door.submit, submission(restore("l:2", 2)), CY)
    door.submit(submission(restore("m:1", 3)), BO)
    held = door.submit(submission(restore("l:2", 2)), ANA)
    assert held.deciders == {CY}  # r:1, where it starts, is certified
    door.accept(held.change_set, CY)
    assert door.show("l:2").object.fields == {}
    assert [l.id for l in door.show("r:1").links] == ["l:2"]


def test_a_link_to_a_type_that_has_left_stays_retired(door):
    door.submit(submission(restore("m:1", 3)), BO)
    door.submit(submission(retire("l:1", 1)), BO)
    door.load(types({"type:other": "other"}))
    assert "type:hub is not in the vault" in refused(door.submit, submission(restore("l:1", 2)), BO)


def test_links_retired_on_their_own_stay_retired_unless_restored_too(door):
    door.submit(submission(restore("m:1", 3)), BO)
    door.submit(submission(retire("l:1", 1)), BO)
    door.submit(submission(retire("m:1", 5)), BO)
    assert "starts from m:1, which is retired" in refused(door.submit, submission(restore("l:1", 2)), BO)
    door.submit(submission(restore("m:1", 6)), BO)
    assert door.show("m:1").links == []
    door.submit(submission(retire("m:1", 7)), BO)
    door.submit(submission(restore("l:1", 2), restore("m:1", 8)), BO)
    assert [l.id for l in door.show("m:1").links] == ["l:1"]


def test_an_edit_that_waited_through_it_fits_again(door):
    door.submit(submission(restore("m:1", 3)), BO)
    held = door.submit(submission(edit("m:1", 4, {"name": "b"}, {"name": "a"})), ANA, "cli", True).change_set
    door.submit(submission(retire("m:1", 4)), BO)
    assert door.queue()[0].outdated
    door.submit(submission(restore("m:1", 5)), BO)
    assert door.queue()[0].outdated == []
    assert door.accept(held, BO).event == "applied"
