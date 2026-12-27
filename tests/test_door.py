import sqlite3
import threading

import pytest

from helpers import ANA, BO, BOT, CY, create, edit, link, retire, submission
from patchgraph.door import Door
from patchgraph.records import Refused

RENAME = submission(edit("m:1", 2, {"name": "b"}, {"name": "a"}))


@pytest.fixture
def door(tmp_path):
    """m:1 is certified, owned by Bo, at version 2 and called a."""
    door = Door(tmp_path / "graph.db")
    door.submit(submission(create("m:1", name="a", unit="n", owner=BO)), ANA)
    door.submit(submission(edit("m:1", 1, {"status": "certified"}, {"status": "draft"})), BO)
    return door


def dump(door):
    with sqlite3.connect(door.path) as db:
        return list(db.iterdump())


def refused(call, *args, **kwargs):
    with pytest.raises(Refused) as error:
        call(*args, **kwargs)
    return "\n".join(error.value.problems)


def events(door, cs_id):
    return [entry.event for entry in door.history(cs_id)]


def test_an_ordinary_edit_applies_at_once(door):
    done = door.submit(submission(create("m:2")), ANA)
    assert (done.event, done.change_set, done.versions) == ("applied", "cs:3", {"m:2": 1})
    assert events(door, "cs:3") == ["applied"]


def test_an_edit_to_a_certified_object_waits_until_its_owner_accepts(door):
    held = door.submit(RENAME, ANA)
    assert (held.event, held.deciders) == ("proposed", {BO})
    assert door.show("m:1").object.fields["name"] == "a"
    done = door.accept(held.change_set, BO)
    assert (done.event, done.versions) == ("applied", {"m:1": 3})
    shown = door.show("m:1").object
    assert (shown.fields["name"], shown.status, shown.author) == ("b", "certified", ANA)
    assert [(e.event, e.by) for e in door.history(held.change_set)] == [("proposed", ANA), ("applied", BO)]


def test_edits_to_different_fields_both_land_and_to_the_same_field_clash(door):
    door.submit(submission(create("m:2", name="a", unit="n")), ANA)
    door.submit(submission(edit("m:2", 1, {"name": "b"}, {"name": "a"})), ANA)
    door.submit(submission(edit("m:2", 1, {"unit": "kg"}, {"unit": "n"})), CY)
    assert "'b'" in refused(door.submit, submission(edit("m:2", 1, {"name": "c"}, {"name": "a"})), CY)
    fields = door.show("m:2").object.fields
    assert (fields["name"], fields["unit"], door.show("m:2").object.version) == ("b", "kg", 3)


def test_a_change_set_applies_completely_or_not_at_all(door):
    before = dump(door)
    assert "m:9" in refused(door.submit, submission(create("m:2"), edit("m:9", 1, {"x": 1}, {"x": None})), ANA)
    assert dump(door) == before


def test_a_refused_write_leaves_no_trace(door):
    before = dump(door)
    refused(door.submit, submission(edit("m:1", 2, {"name": "b"}, {"name": "zz"})), ANA)
    refused(door.submit, {"changes": []}, ANA)
    refused(door.submit, submission(create("m:2")), "nobody")
    assert dump(door) == before
    assert door.submit(submission(create("m:2")), ANA).change_set == "cs:3"


def test_a_failure_halfway_leaves_no_trace(door, monkeypatch):
    before = dump(door)

    def broken(*args):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(door.store, "save", broken)
    with pytest.raises(RuntimeError):
        door.submit(submission(create("m:2")), ANA)
    assert dump(door) == before


def test_a_waiting_edit_that_no_longer_fits_cannot_be_accepted(door):
    held = door.submit(RENAME, ANA).change_set
    assert door.queue()[0].outdated == []
    door.submit(submission(edit("m:1", 2, {"name": "z"}, {"name": "a"})), BO)
    before = dump(door)
    assert "'z'" in refused(door.accept, held, BO)
    assert dump(door) == before
    [waiting] = door.queue()
    assert "'z'" in waiting.outdated[0]
    door.decline(held, BO, "renamed already")
    assert door.queue() == [] and events(door, held) == ["proposed", "rejected"]


def test_a_waiting_edit_survives_an_edit_to_another_field(door):
    held = door.submit(RENAME, ANA).change_set
    door.submit(submission(edit("m:1", 2, {"unit": "kg"}, {"unit": "n"})), BO)
    assert door.accept(held, BO).versions == {"m:1": 4}


def test_a_waiting_retirement_goes_out_of_date_with_any_change(door):
    held = door.submit(submission(retire("m:1", 2)), ANA).change_set
    door.submit(submission(link("l:1", "m:1", "type:hub")), BO)
    assert "version 3" in refused(door.accept, held, BO)


def test_only_the_owner_accepts_or_declines(door):
    held = door.submit(RENAME, ANA).change_set
    for other in (ANA, CY, BOT):
        assert BO in refused(door.accept, held, other)
    for other in (CY, BOT):
        assert BO in refused(door.decline, held, other, "no")
    assert events(door, held) == ["proposed"]


def test_only_the_author_withdraws(door):
    held = door.submit(RENAME, ANA).change_set
    assert ANA in refused(door.withdraw, held, BO, "no")
    door.withdraw(held, ANA, "changed my mind")
    [_, entry] = door.history(held)
    assert (entry.event, entry.by, entry.reason) == ("rejected", ANA, "changed my mind")


def test_saying_no_needs_a_reason(door):
    held = door.submit(RENAME, ANA).change_set
    assert "reason" in refused(door.decline, held, BO, " ")
    assert "reason" in refused(door.withdraw, held, ANA, None)


def test_the_new_owner_decides_after_a_handover(door):
    held = door.submit(RENAME, ANA).change_set
    door.submit(submission(edit("m:1", 2, {"owner": CY}, {"owner": BO})), BO)
    assert CY in refused(door.accept, held, BO)
    assert door.accept(held, CY).event == "applied"


def test_a_decision_is_final(door):
    held = door.submit(RENAME, ANA).change_set
    door.accept(held, BO)
    before = dump(door)
    for call, args in ((door.accept, ()), (door.decline, ("no",)), (door.withdraw, ("no",))):
        assert "already applied" in refused(call, held, BO, *args)
    assert "cs:99" in refused(door.accept, "cs:99", BO)
    assert "nonsense" in refused(door.accept, "nonsense", BO)
    assert dump(door) == before


def test_a_writer_can_ask_to_wait(door):
    held = door.submit(submission(create("m:2", name="x")), BOT, wait=True)
    assert (held.event, held.deciders) == ("proposed", None)
    assert door.show("m:2") is None
    assert "person" in refused(door.accept, held.change_set, BOT)
    assert door.accept(held.change_set, CY).event == "applied"


def test_two_waiting_sets_that_create_the_same_id(door):
    one, two = (door.submit(submission(create("m:2", name=n)), BOT, wait=True).change_set for n in "ab")
    door.accept(one, CY)
    assert "already exists" in refused(door.accept, two, CY)


def test_the_queue_shows_what_a_person_can_decide(door):
    held = door.submit(RENAME, ANA).change_set
    asked = door.submit(submission(create("m:2")), BOT, wait=True).change_set
    assert [w.change_set.id for w in door.queue()] == [held, asked]
    assert [w.change_set.id for w in door.queue(by=BO)] == [held, asked]
    assert [w.change_set.id for w in door.queue(by=CY)] == [asked]
    assert door.queue(by=BOT) == []


def test_two_simultaneous_accepts_give_one_result(door):
    held = door.submit(RENAME, ANA).change_set
    ready, results = threading.Barrier(8), []

    def accept():
        own = Door(door.path)
        ready.wait()
        try:
            results.append(own.accept(held, BO).event)
        except Refused as error:
            results.append(error.problems[0])

    threads = [threading.Thread(target=accept) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("applied") == 1 and len(results) == 8
    assert events(door, held) == ["proposed", "applied"]


def test_the_database_itself_refuses_to_edit_history(door):
    door.submit(RENAME, ANA)
    for table in ("change_set", "change", "log"):
        for statement in (f"DELETE FROM {table}", f"UPDATE {table} SET rowid = rowid"):
            with sqlite3.connect(door.path) as db, pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(statement)


def test_history_of_an_object_includes_its_links_and_what_was_declined(door):
    door.submit(submission(link("l:1", "m:1", "type:hub")), BO)
    held = door.submit(RENAME, ANA).change_set
    door.decline(held, BO, "no")
    assert [(e.change_set, e.event) for e in door.history("m:1")] == [
        ("cs:1", "applied"), ("cs:2", "applied"), ("cs:3", "applied"), (held, "proposed"), (held, "rejected"),
    ]


def test_show_gives_links_and_recheck(door):
    door.submit(submission(create("t:1", name="x"), link("l:1", "m:1", "t:1")), BO)
    door.submit(submission(edit("m:1", 3, {"status": "certified"}, {"status": "certified"}), seen=3), BO)
    assert door.show("m:1").recheck == []
    door.submit(submission(edit("t:1", 1, {"name": "y"}, {"name": "x"})), ANA)
    shown = door.show("m:1")
    assert [link.to for link in shown.links] == ["t:1"] and shown.recheck == ["t:1 has changed"]
    assert shown.object.status == "certified"


def test_a_waiting_certification_goes_out_of_date_when_a_target_changes(door):
    door.submit(submission(create("t:1", name="x"), create("m:2", owner=BO), link("l:2", "m:2", "t:1")), ANA)
    held = door.submit(submission(edit("m:2", 1, {"status": "certified"}, {"status": "draft"}), seen=3), BOT).change_set
    door.submit(submission(edit("t:1", 1, {"name": "y"}, {"name": "x"})), ANA)
    assert "t:1" in door.queue()[0].outdated[0]
    assert "t:1" in refused(door.accept, held, BO)


def test_nobody_has_seen_the_future(door):
    assert "log entry 2" in refused(door.submit, submission(create("m:2"), seen=3), ANA)
    assert door.submit(submission(create("m:2"), seen=2), ANA).event == "applied"


def test_seen_is_kept_and_show_says_where_the_log_is(door):
    assert door.show("m:1").seen == 2
    door.submit(submission(create("m:2"), seen=2), ANA)
    assert door.store.change_set("cs:3").seen == 2 and door.show("m:1").seen == 3


def test_a_file_from_an_earlier_version_is_named_as_such(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE change_set (id TEXT PRIMARY KEY, "by" TEXT)')
    with pytest.raises(sqlite3.DatabaseError, match="earlier version"):
        Door(path)


def test_rebuild_repairs_a_damaged_current_state(door):
    assert door.rebuild() == []
    with sqlite3.connect(door.path) as db:
        db.execute("UPDATE object SET version = 9 WHERE id = 'm:1'")
    assert door.rebuild() == ["m:1"]
    assert door.show("m:1").object.version == 2 and door.rebuild() == []


def test_everything_survives_reopening(door):
    held = door.submit(RENAME, ANA).change_set
    again = Door(door.path)
    assert again.show("m:1") == door.show("m:1")
    assert again.accept(held, BO).event == "applied"


def test_a_waiting_certification_can_still_be_declined_after_the_owner_leaves(door):
    door.submit(submission(create("m:2", owner=BO)), ANA)
    held = door.submit(submission(edit("m:2", 1, {"status": "certified"}, {"status": "draft"})), BOT).change_set
    door.submit(submission(edit("m:2", 1, {"owner": None}, {"owner": BO})), BO)
    assert [(w.change_set.id, w.deciders) for w in door.queue(by=CY)] == [(held, None)]
    assert "version 2" in refused(door.accept, held, CY)
    assert door.decline(held, CY, "nobody owns it").event == "rejected"


def test_a_failed_commit_does_not_leave_the_file_locked(door):
    door.store.db.execute("PRAGMA busy_timeout = 50")
    reader = sqlite3.connect(door.path, isolation_level=None)
    reader.execute("BEGIN")
    reader.execute("SELECT * FROM log").fetchall()
    before = dump(door)
    with pytest.raises(sqlite3.OperationalError):
        door.submit(submission(create("m:2")), ANA)
    reader.execute("ROLLBACK")
    assert dump(door) == before
    assert door.submit(submission(create("m:2")), ANA).event == "applied"


def test_the_owner_decides_a_held_change_to_a_link(door):
    door.submit(submission(create("m:2", owner=CY), link("l:2", "m:2", "type:hub")), ANA)
    held = door.submit(submission(retire("l:2", 1)), BOT, wait=True)
    assert held.deciders == {CY}


def test_rebuild_removes_what_the_log_does_not_know_and_restores_what_is_missing(door):
    with sqlite3.connect(door.path) as db:
        db.execute("UPDATE object SET id = 'm:ghost' WHERE id = 'm:1'")
    assert door.rebuild() == ["m:1", "m:ghost"]
    assert door.show("m:ghost") is None and door.show("m:1").object.version == 2


def test_changes_are_read_back_in_the_order_they_were_written(door):
    ids = [f"z:{n}" for n in (3, 1, 2)]
    held = door.submit(submission(*map(create, ids)), ANA, wait=True).change_set
    assert [change.id for change in door.store.change_set(held).changes] == ids
