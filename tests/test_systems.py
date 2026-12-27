"""Systems and datastores: what exists comes from the config, what people say goes through the door."""

import pytest

from helpers import ANA, BO, BOT, CY, create, edit, link, restore, retire, submission, types
from patchgraph.door import Door
from patchgraph.people import Directory
from patchgraph.records import Refused
from patchgraph.systems import read_config

TEAM = "team:data"
STORES = {
    "sales": {"system": "bq", "dataset": "acme.sales", "location": "eu", "owner": BO},
    "crm": {"system": "bq"},
}


def config(stores=STORES, systems=("bq",)):
    return read_config({"systems": {name: {} for name in systems}, "datastores": stores})


def stores(**changes):
    """The config with fields of `sales` changed. None removes one."""
    sales = {k: v for k, v in (STORES["sales"] | changes).items() if v is not None}
    return config(STORES | {"sales": sales})


# reading the config


def test_ids_come_from_names_unless_graph_id_says_otherwise():
    items = config({"a": {"system": "bq"}, "new": {"system": "bq", "graph_id": "store:old", "x": None}})
    assert [(i.id, i.kind, i.name, i.fields) for i in items] == [
        ("system:bq", "system", "bq", {}),
        ("store:a", "datastore", "a", {"system": "system:bq"}),
        ("store:old", "datastore", "new", {"system": "system:bq"}),
    ]


def test_a_renamed_system_keeps_its_datastores():
    items = read_config({"systems": {"b": {"graph_id": "system:a"}}, "datastores": {"s": {"system": "b"}}})
    assert items[1].fields == {"system": "system:a"}


@pytest.mark.parametrize(
    "raw, says",
    [
        ([], "systems"),
        ({}, "nothing"),
        ({"systems": {}}, "nothing"),
        ({"systems": {"a": {}}, "stores": {}}, "stores"),
        ({"systems": []}, "systems"),
        ({"systems": {"a": 1}}, "a"),
        ({"systems": {"a b": {}}}, "a b"),
        ({"systems": {"a": {"graph_id": "store:a"}}}, "graph_id"),
        ({"systems": {"a": {"graph_id": 1}}}, "graph_id"),
        ({"systems": {"a": {"owner": "bo"}}}, "owner"),
        ({"systems": {"a": {"status": "certified"}}}, "status"),
        ({"systems": {"a": {"x": {"y": 1}}}}, "x"),
        ({"systems": {"a": {"x y": 1}}}, "x y"),
        ({"systems": {"a": {}, "b": {"graph_id": "system:a"}}}, "a and b"),
        ({"systems": {"a": {}}, "datastores": {"s": {}}}, "system"),
        ({"systems": {"a": {}}, "datastores": {"s": {"system": "z"}}}, "z"),
        (
            {"systems": {"a": {}}, "datastores": {n: {"system": "a", "dataset": "d"} for n in "st"}},
            "s and t",
        ),
    ],
)
def test_a_config_that_makes_no_sense_is_refused(raw, says):
    with pytest.raises(ValueError, match=says):
        read_config(raw)


# through the door


@pytest.fixture
def door(tmp_path):
    """store:sales is Bo's according to the config, and has a note, certified, at version 2. store:crm has no owner."""
    door = Door(tmp_path / "graph.db")
    door.load(types({"type:hub_a": "hub_a"}, "acme.sales"))
    door.load_systems(config())
    door.submit(submission(describe("store:sales", note="a")), ANA)
    door.submit(submission(certify("store:sales", 1)), BO)
    return door


def describe(id, **set):
    return create(id, kind="datastore", **set)


def certify(id, base, old="draft"):
    return edit(id, base, {"status": "certified"}, {"status": old})


def refused(call, *args):
    with pytest.raises(Refused) as error:
        call(*args)
    return "\n".join(error.value.problems)


def test_what_people_write_follows_the_usual_rules_with_the_owner_from_the_config(door):
    change = edit("store:sales", 2, {"note": "b"}, {"note": "a"})
    held = door.submit(submission(change), ANA)
    assert (held.event, held.deciders) == ("proposed", {BO})
    door.accept(held.change_set, BO)
    view = door.show("store:sales")
    assert (view.owner, view.object.version, view.object.fields["note"]) == (BO, 3, "b")
    assert view.item.fields["location"] == "eu"
    assert door.rebuild() == []


def test_it_shows_before_anyone_has_written_anything(door):
    view = door.show("store:crm")
    assert (view.object, view.owner, view.within, view.holds) == (None, None, "system:bq", [])
    assert door.show("store:sales").holds == ["type:hub_a"]
    assert door.show("type:hub_a").within == "store:sales"
    assert door.show("system:bq").holds == ["store:crm", "store:sales"]
    assert door.show("store:nope") is None


def test_only_what_is_in_the_config_can_be_described(door):
    assert "not in the config" in refused(door.submit, submission(describe("store:x", note="a")), ANA)
    assert "its kind is datastore" in refused(door.submit, submission(create("store:crm", kind="system")), ANA)
    door.load_systems(config({"sales": STORES["sales"]}))
    assert "no longer in the config" in refused(door.submit, submission(describe("store:crm")), ANA)


def test_nothing_can_be_described_before_the_config_is_loaded(tmp_path):
    door = Door(tmp_path / "graph.db")
    assert "not in the config" in refused(door.submit, submission(describe("store:x")), ANA)


def test_what_the_config_says_cannot_be_changed_through_the_door(door):
    for name, old in (("location", "eu"), ("owner", BO), ("system", "system:bq"), ("name", None)):
        change = edit("store:sales", 2, {name: ANA}, {name: old})
        assert f"{name} comes from the config" in refused(door.submit, submission(change), BO)
    assert "comes from the config" in refused(door.submit, submission(describe("store:crm", system="x")), ANA)


def test_an_edit_can_rely_on_what_the_config_says(door):
    change = edit("store:sales", 2, {"note": "b"}, {"note": "a", "location": "us"})
    assert "location is now 'eu'" in refused(door.submit, submission(change), BO)
    change["expect"]["location"] = "eu"
    assert door.submit(submission(change), BO).event == "applied"


def test_someone_can_claim_what_the_config_gives_no_owner(door):
    door.submit(submission(describe("store:crm", owner=CY)), ANA)
    assert door.show("store:crm").owner == CY
    assert door.submit(submission(edit("store:crm", 1, {"owner": ANA}, {"owner": CY})), ANA).deciders == {CY}
    door.load_systems(config(STORES | {"crm": {"system": "bq", "owner": BO}}))
    assert door.show("store:crm").owner == BO


def test_an_owner_dropped_from_the_config_keeps_the_say_until_handed_over(door):
    door.load_systems(stores(owner=None))
    assert door.show("store:sales").owner == BO
    change = submission(edit("store:sales", 2, {"note": "b"}, {"note": "a"}))
    assert door.submit(change, ANA).deciders == {BO}
    hand_over = edit("store:sales", 2, {"owner": CY}, {"owner": None})
    assert door.submit(submission(hand_over), ANA).deciders == {BO}
    assert door.submit(submission(hand_over), BO).event == "applied"
    assert door.show("store:sales").owner == CY


def test_certifying_takes_an_owner_from_either_side(door):
    door.submit(submission(describe("store:crm", note="a")), ANA)
    assert "no owner" in refused(door.submit, submission(certify("store:crm", 1)), ANA)
    door.load_systems(config(STORES | {"crm": {"system": "bq", "owner": CY}}))
    assert door.submit(submission(certify("store:crm", 1)), ANA).deciders == {CY}
    assert door.submit(submission(certify("store:crm", 1)), CY).event == "applied"


def test_a_change_in_the_config_asks_for_another_look(door):
    door.load_systems(config())
    assert door.show("store:sales").recheck == []
    done = door.load_systems(stores(location="us"))
    assert done.changed == ["store:sales"]
    view = door.show("store:sales")
    assert view.recheck == ["what the config says about it has changed"] and view.object.status == "certified"
    door.submit(submission(certify("store:sales", 2, "certified"), seen=view.seen), BO)
    assert door.show("store:sales").recheck == []


def test_a_datastore_that_goes_keeps_its_notes_and_is_flagged(door):
    done = door.load_systems(config({"crm": STORES["crm"], "sales2": {"system": "bq"}}))
    assert done.gone == ["store:sales"] and done.broken == {"store:sales": ["type:hub_a", "its own notes"]}
    view = door.show("store:sales")
    assert view.object.fields["note"] == "a" and view.owner == BO
    assert "store:sales2 appeared when it went" in view.recheck[0]
    done = door.load_systems(config({"crm": STORES["crm"], "sales2": STORES["sales"] | {"graph_id": "store:sales"}}))
    assert (done.back, done.gone, done.broken) == (["store:sales"], ["store:sales2"], {})


def test_a_system_is_no_guess_for_a_datastore_that_went(door):
    door.load_systems(config({"sales": STORES["sales"]}, systems=("bq", "new")))
    assert door.store.load().systems.missing("store:crm") == "store:crm is no longer in the config"


def test_types_that_moved_with_their_dataset_are_not_lost(door):
    done = door.load_systems(config({"other": {"system": "bq", "dataset": "acme.sales"}}))
    assert done.broken == {"store:sales": ["its own notes"]}
    assert done.loose == [] and door.show("type:hub_a").within == "store:other"


def test_types_in_no_listed_datastore_are_named(door):
    assert door.load_systems(config({"crm": STORES["crm"]})).loose == ["type:hub_a"]
    assert door.load(types({"type:hub_b": "hub_b"}, "acme.other")).loose == ["type:hub_b"]


def test_notes_can_be_retired_only_when_the_thing_itself_is_gone(door):
    assert "still in the config" in refused(door.submit, submission(retire("store:sales", 2)), BO)
    door.load_systems(config({"crm": STORES["crm"]}))
    assert door.submit(submission(retire("store:sales", 2)), ANA).deciders == {BO}
    door.submit(submission(retire("store:sales", 2)), BO)
    assert "no longer in the config" in refused(door.submit, submission(restore("store:sales", 3)), BO)
    door.load_systems(config())
    assert door.submit(submission(restore("store:sales", 3)), BO).event == "applied"


def test_links_neither_start_nor_end_at_a_system(door):
    door.submit(submission(create("m:1", owner=BO)), BO)
    for change in (link("l:1", "m:1", "store:sales"), link("l:1", "store:sales", "type:hub_a")):
        assert "links cannot start or end at store:sales" in refused(door.submit, submission(change), BO)
    assert "store:sales" in refused(door.submit, submission(retire("m:1", 1, "store:sales")), BO)


def test_agents_can_suggest_but_not_decide(door):
    assert door.submit(submission(describe("store:crm", note="a")), BOT).event == "applied"
    held = door.submit(submission(edit("store:sales", 2, {"note": "b"}, {"note": "a"})), BOT).change_set
    assert "only person:bo" in refused(door.accept, held, BOT)


def test_asking_to_wait_goes_to_the_owner_in_the_config(tmp_path, door):
    door.load_systems(config(STORES | {"crm": {"system": "bq", "owner": CY}}))
    assert door.submit(submission(describe("store:crm", note="a")), ANA, "cli", True).deciders == {CY}


def test_orphans_covers_owners_named_in_the_config(door):
    team = {"teams": [TEAM]}
    door.people = Directory.parse({"people": {BO: team | {"left": True}, CY: team, ANA: {}}})
    door.submit(submission(describe("store:crm", owner=ANA)), ANA)
    [orphan] = door.orphans()
    assert (orphan.id, orphan.gone, orphan.speakers, orphan.in_config) == ("store:sales", f"{BO} has left", {CY}, True)
    door.load_systems(config({"crm": STORES["crm"]}))
    assert [(o.id, o.in_config) for o in door.orphans()] == [("store:sales", False)]


def test_orphans_tells_the_config_from_the_door(door):
    door.people = Directory.parse({"people": {BO: {"left": True}, CY: {"left": True}, ANA: {}}, "steward": ANA})
    door.submit(submission(describe("store:crm", note="a")), ANA)
    door.load_systems(config({"new": {"system": "bq", "owner": BO}, "crm": {"system": "bq", "owner": CY}}))
    assert [(o.id, o.in_config) for o in door.orphans()] == [
        ("store:crm", True),
        ("store:new", True),  # nobody has written about it
        ("store:sales", False),
    ]
    door.load_systems(config({"crm": {"system": "bq"}}))
    assert ("store:crm", False) in [(o.id, o.in_config) for o in door.orphans()]


def test_a_type_with_no_dataset_is_in_no_datastore(door):
    assert door.load(types({"type:hub_a": "hub_a"})).loose == ["type:hub_a"]
    assert door.show("type:hub_a").within is None


def test_retired_notes_are_not_left_behind(door):
    door.load_systems(config({"crm": STORES["crm"]}))
    door.submit(submission(retire("store:sales", 2)), BO)
    assert door.load_systems(config({"crm": STORES["crm"]})).broken == {"store:sales": ["type:hub_a"]}
