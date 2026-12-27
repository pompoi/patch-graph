"""Types in the data layer: where their IDs come from, and what happens when one goes."""

import pytest

from helpers import ANA, BO, create, edit, link, retire, submission, types
from patchgraph.catalogue import Catalogue
from patchgraph.door import Door
from patchgraph.records import Refused
from patchgraph.vault import read_manifest


def model(name, graph_id=None, **more):
    meta = {"graph_id": graph_id} if graph_id else {}
    return {"resource_type": "model", "name": name, "config": {"meta": meta}, **more}


def manifest(*models):
    """The parts of dbt's manifest.json that matter, as dbt 1.12 writes them."""
    return {"nodes": {f"model.vault.{n}.{m['name']}": m for n, m in enumerate(models)}}


# reading dbt's file


def names(raw):
    return {item.id: item.name for item in read_manifest(raw)}


def test_a_type_is_named_after_its_table():
    tables = ("hub_customer", "link_customer_contract", "event_recording", "sat_customer", "stg_customer", "github_x")
    assert names(manifest(*map(model, tables))) == {
        "type:hub_customer": "hub_customer",
        "type:link_customer_contract": "link_customer_contract",
        "type:event_recording": "event_recording",
    }


def test_graph_id_wins_over_the_name_and_makes_any_model_a_type():
    assert names(manifest(model("hub_account", "type:hub_customer"), model("people", "type:hub_person"))) == {
        "type:hub_customer": "hub_account",
        "type:hub_person": "people",
    }


def test_only_models_count_and_only_their_latest_version():
    old, new = model("hub_x", version=1, latest_version=2), model("hub_x", version=2, latest_version=2)
    snapshot = model("hub_y") | {"resource_type": "snapshot"}
    assert names(manifest(old, new, snapshot)) == {"type:hub_x": "hub_x"}


@pytest.mark.parametrize(
    "raw, says",
    [
        ([], "manifest"),
        ({}, "manifest"),
        ({"nodes": []}, "manifest"),
        ({"nodes": {"a": 1}}, "a"),
        ({"nodes": {"a": {"resource_type": "model"}}}, "a"),
        (manifest(model("stg_x")), "no types"),
        (manifest(model("hub_x", "hub_y")), "hub_x"),
        (manifest(model("hub_x", 3)), "hub_x"),
        (manifest(model("hub_x", "person:ana")), "hub_x"),
        (manifest(model("hub_account", "type:hub_customer"), model("hub_customer")), "hub_account and hub_customer"),
    ],
)
def test_a_file_that_makes_no_sense_is_refused(raw, says):
    with pytest.raises(ValueError, match=says):
        read_manifest(raw)


def test_a_type_knows_its_dataset():
    [item] = read_manifest(manifest(model("hub_x", database="acme", schema="sales")))
    assert item.fields == {"dataset": "acme.sales"}
    assert read_manifest(manifest(model("hub_x", schema="sales")))[0].fields == {}


# keeping track over time


def test_until_types_are_loaded_nothing_is_known_to_be_wrong():
    assert Catalogue("the vault").missing("type:anything") is None


def test_what_went_and_what_came_with_it():
    vault = Catalogue("the vault").load(types({"type:a": "a", "type:b": "b"}))
    vault = vault.load(types({"type:a": "a", "type:c": "c"}))
    assert vault.missing("type:a") is None
    assert vault.missing("type:z") == "type:z is not in the vault"
    went = "type:b is no longer in the vault"
    assert vault.missing("type:b") == f"{went}; type:c appeared when it went, so it may have been renamed"
    later = vault.load(types({"type:a": "a", "type:c": "c", "type:d": "d"}))
    assert "type:d" not in later.missing("type:b") and "type:c" in later.missing("type:b")
    assert later.load(types({"type:a": "a"})).missing("type:b") == went


# through the door


@pytest.fixture
def door(tmp_path):
    """m:1 is Bo's, certified, and uses type:hub_a."""
    door = Door(tmp_path / "graph.db")
    door.load(types({"type:hub_a": "hub_a", "type:hub_b": "hub_b"}))
    door.submit(submission(create("m:1", name="a", owner=BO), link("l:1", "m:1", "type:hub_a")), ANA)
    door.submit(submission(edit("m:1", 1, {"status": "certified"}, {"status": "draft"})), BO)
    return door


def refused(call, *args):
    with pytest.raises(Refused) as error:
        call(*args)
    return "\n".join(error.value.problems)


def test_a_link_to_a_type_that_does_not_exist_is_refused(door):
    assert "type:hub_c is not in the vault" in refused(door.submit, submission(link("l:2", "m:1", "type:hub_c")), BO)
    door.load(types({"type:hub_b": "hub_b"}))
    assert "no longer in the vault" in refused(door.submit, submission(link("l:2", "m:1", "type:hub_a")), BO)
    assert door.submit(submission(link("l:2", "m:1", "type:hub_b")), BO).event == "applied"


def test_a_waiting_link_goes_out_of_date_with_its_type(door):
    held = door.submit(submission(link("l:2", "m:1", "type:hub_b")), ANA).change_set
    door.load(types({"type:hub_a": "hub_a"}))
    assert "type:hub_b is no longer in the vault" in door.queue()[0].outdated[0]
    assert "type:hub_b is no longer in the vault" in refused(door.accept, held, BO)


def test_losing_a_type_flags_what_uses_it_and_keeps_the_status(door):
    done = door.load(types({"type:hub_b": "hub_b", "type:hub_new": "hub_new"}))
    assert (done.new, done.gone, done.back) == (["type:hub_new"], ["type:hub_a"], [])
    assert done.broken == {"type:hub_a": ["m:1"]}
    view = door.show("m:1")
    assert view.object.status == "certified" and view.object.version == 2
    assert "type:hub_new appeared when it went" in view.recheck[0]


def test_a_rename_with_graph_id_changes_nothing_but_the_name(door):
    done = door.load(types({"type:hub_a": "hub_z", "type:hub_b": "hub_b"}))
    assert (done.renamed, done.new, done.gone, done.broken) == ([("type:hub_a", "hub_a", "hub_z")], [], [], {})
    view = door.show("m:1")
    assert view.recheck == [] and view.names == {"type:hub_a": "hub_z"}


def test_adding_graph_id_afterwards_clears_the_flag(door):
    door.load(types({"type:hub_z": "hub_z", "type:hub_b": "hub_b"}))
    done = door.load(types({"type:hub_a": "hub_z", "type:hub_b": "hub_b"}))
    assert (done.back, done.gone, done.broken) == (["type:hub_a"], ["type:hub_z"], {})
    assert door.show("m:1").recheck == []
    assert "type:hub_a appeared when it went" in door.store.load().vault.missing("type:hub_z")


def test_a_link_that_was_retired_no_longer_counts(door):
    door.submit(submission(retire("l:1", 1)), BO)
    assert door.load(types({"type:hub_b": "hub_b"})).broken == {}
    assert door.show("m:1").recheck == []


def test_the_first_load_checks_the_links_already_there(tmp_path):
    door = Door(tmp_path / "graph.db")
    door.submit(submission(create("m:1"), link("l:1", "m:1", "type:typo"), create("m:2")), ANA)
    door.submit(submission(link("l:2", "m:2", "type:typo")), ANA)
    door.submit(submission({"id": "m:2", "op": "retire", "base": 2}), ANA)
    done = door.load(types({"type:hub_a": "hub_a"}))
    assert (done.count, done.new, done.broken) == (1, [], {"type:typo": ["m:1"]})


def test_types_are_remembered_and_are_not_part_of_the_log(door):
    door.load(types({"type:hub_b": "hub_b"}))
    again = Door(door.path)
    assert "no longer" in again.show("m:1").recheck[0]
    assert again.rebuild() == [] and len(again.store.entries()) == 2
