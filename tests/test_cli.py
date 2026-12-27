import json
from pathlib import Path

import pytest

from helpers import ANA, BO, BOT, CY, create, edit, restore, retire, submission
from patchgraph.cli import main

EXAMPLES = Path(__file__).parent.parent / "examples"
CREATE, CERTIFY, TIGHTEN, RENAME, DESCRIBE = (str(p) for p in sorted(EXAMPLES.glob("[0-9]*.json")))
PEOPLE = str(EXAMPLES / "people.json")
SYSTEMS = str(EXAMPLES / "systems.json")


@pytest.fixture
def run(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("PATCHGRAPH_DB", str(tmp_path / "graph.db"))

    def run(*args, code=0):
        try:
            got = main([str(a) for a in args])
        except SystemExit as stop:
            got = stop.code
        out, err = capsys.readouterr()
        assert got == code, out + err
        assert "Traceback" not in err
        return out if code == 0 else err

    return run


@pytest.fixture
def send(run, tmp_path):
    def send(*changes, by=ANA, code=0, wait=False, reason="because"):
        path = tmp_path / "sent.json"
        path.write_text(json.dumps(submission(*changes, reason=reason)))
        return run("submit", path, "--as", by, *(["--wait"] if wait else []), code=code)

    return send


def certified(run):
    run("submit", CREATE, "--as", BO)
    run("submit", CERTIFY, "--as", BO)


def test_the_examples_tell_the_story_in_the_readme(run):
    assert run("submit", CREATE, "--as", BO) == "cs:1 applied, 7f3a:12 is now version 1, 7f3a:13 is now version 1\n"
    assert run("submit", CERTIFY, "--as", BO) == "cs:2 applied, 7f3a:12 is now version 2\n"
    assert run("submit", TIGHTEN, "--as", ANA) == "cs:3 proposed: 7f3a:12 is certified and owned by person:bo\n"
    assert run("queue", "--as", BO) == (
        'cs:3  person:ana  "Align with the four-week reporting cycle"\n'
        '      7f3a:12  target.filter: "recordings_30d > 0" → "recordings_28d > 0"\n'
    )
    assert run("accept", "cs:3", "--as", BO) == "cs:3 applied, 7f3a:12 is now version 3\n"
    shown = run("show", "7f3a:12")
    assert "metric" in shown and "version 3" in shown and "certified" in shown and '"recordings_28d > 0"' in shown
    assert "type:hub_customer" in shown and "seen: 4" in shown
    history = run("history", "7f3a:12").splitlines()
    assert len(history) == 4 and "proposed" in history[2] and "applied" in history[3] and BO in history[3]
    assert run("rebuild") == "The current graph matches the log.\n"


def test_the_second_story_in_the_readme(run, monkeypatch):
    certified(run)
    run("submit", TIGHTEN, "--as", BO)
    assert run("--people", PEOPLE, "submit", RENAME, "--as", ANA) == (
        "cs:4 proposed: 7f3a:12 is certified and owned by person:bo (person:bo has left); person:cy can decide\n"
    )
    monkeypatch.setenv("PATCHGRAPH_PEOPLE", PEOPLE)
    assert "you can decide as a member of team:analytics, because person:bo has left" in run("queue", "--as", CY)
    assert run("orphans") == "7f3a:12  metric  person:bo has left, person:cy can hand it over\n"
    assert "needs a new owner: person:bo has left" in run("show", "7f3a:12")
    run("accept", "cs:4", "--as", CY)
    assert "applied  person:cy for person:bo" in run("history", "cs:4")
    assert "has left" in run("submit", RENAME, "--as", BO, code=1)


def test_the_third_story_in_the_readme(run):
    certified(run)
    before, renamed, fixed = sorted((EXAMPLES / "vault").glob("*.json"))
    assert run("load", before) == "3 types in the vault\n"
    assert "link:uses → type:hub_customer  (7f3a:13)" in run("show", "7f3a:12")
    assert run("load", renamed) == (
        "3 types in the vault\n"
        "new: type:hub_account\n"
        "gone: type:hub_customer\n"
        "type:hub_customer is no longer in the vault; type:hub_account appeared when it went, so it may have been"
        " renamed (used by 7f3a:12)\n"
        "If a table was renamed, give it graph_id: type:hub_customer in dbt and load again.\n"
    )
    assert "needs re-check: type:hub_customer is no longer in the vault" in run("show", "7f3a:12")
    fixed_text = run("load", fixed)
    assert "back: type:hub_customer, the table hub_account" in fixed_text and "gone: type:hub_account" in fixed_text
    assert "used by" not in fixed_text and "If a table" not in fixed_text
    shown = run("show", "7f3a:12")
    assert "re-check" not in shown and "link:uses → type:hub_customer, now named hub_account  (7f3a:13)" in shown


def test_a_table_name_that_comes_back_may_be_another_table(run):
    first, second, last = sorted((EXAMPLES / "vault").glob("*.json"))
    run("load", first)
    run("load", second)
    assert "back: type:hub_customer, the table hub_customer; if this is a different table" in run("load", first)
    run("load", second)
    assert "back: type:hub_customer, the table hub_account\n" in run("load", last)


def test_the_fourth_story_in_the_readme(run, tmp_path):
    certified(run)
    run("load", sorted((EXAMPLES / "vault").glob("*.json"))[-1])
    assert run("load-systems", SYSTEMS) == "2 systems and datastores in the config\n"
    assert run("submit", DESCRIBE, "--as", ANA) == "cs:3 applied, store:sales is now version 1\n"
    assert run("show", "store:sales") == (
        "store:sales  datastore  version 1  draft  owned by team:analytics\n"
        "  part of: system:bigquery\n"
        "  holds: type:hub_contract, type:hub_customer, type:link_customer_contract\n"
        '  dataset: "acme.sales"  (from the config)\n'
        '  location: "eu"  (from the config)\n'
        '  note: "Closed deals only"\n'
        "  last edited by person:ana\n"
        "  seen: 3\n"
    )
    assert run("show", "type:hub_customer") == (
        "type:hub_customer  type, now named hub_account\n"
        "  stored in: store:sales\n"
        '  dataset: "acme.sales"  (from the vault)\n'
        "  seen: 3\n"
    )
    assert "system:bigquery  system\n  holds: store:sales\n" in run("show", "system:bigquery")


def test_show_says_when_the_config_overrides_what_someone_wrote(run, tmp_path):
    run("load-systems", SYSTEMS)
    run("submit", DESCRIBE, "--as", ANA)
    config = json.loads(Path(SYSTEMS).read_text())
    config["datastores"]["sales"]["note"] = "All deals"
    path = tmp_path / "later.json"
    path.write_text(json.dumps(config))
    assert run("load-systems", path) == "2 systems and datastores in the config\nchanged: store:sales\n"
    text = run("show", "store:sales")
    assert '  note: "All deals"  (from the config)\n' in text
    assert '  note: "Closed deals only"  (not used, since the config gives it too)\n' in text


def test_a_datastore_that_goes_says_what_it_held(run, tmp_path):
    run("load", sorted((EXAMPLES / "vault").glob("*.json"))[0])
    run("load-systems", SYSTEMS)
    run("submit", DESCRIBE, "--as", ANA)
    config = json.loads(Path(SYSTEMS).read_text())
    config["datastores"] = {"crm": {"system": "bigquery", "dataset": "acme.crm"}}
    path = tmp_path / "later.json"
    path.write_text(json.dumps(config))
    text = run("load-systems", path)
    assert "new: store:crm\ngone: store:sales\n" in text
    assert "store:sales is no longer in the config; store:crm appeared when it went" in text
    assert "(used by type:hub_contract, type:hub_customer, type:link_customer_contract, its own notes)" in text
    assert "If one was renamed, give it graph_id: store:sales in the config and load again." in text
    assert "in no listed datastore: type:hub_contract, type:hub_customer, type:link_customer_contract" in text
    assert "store:sales is no longer in the config" in run("show", "store:sales")
    path.write_text('{"systems": {}}')
    assert "later.json" in run("load-systems", path, code=2)


def test_loading_again_says_what_was_renamed(run):
    first, _, last = sorted((EXAMPLES / "vault").glob("*.json"))
    run("load", first)
    assert "renamed: type:hub_customer, from hub_customer to hub_account\n" in run("load", last)


def test_a_file_that_is_no_manifest_changes_nothing(run, tmp_path):
    run("load", sorted((EXAMPLES / "vault").glob("*.json"))[0])
    path = tmp_path / "bad.json"
    for content in ("{", "[]", "{}", '{"nodes": {}}'):
        path.write_text(content)
        assert "bad.json" in run("load", path, code=2)
    assert "nowhere.json" in run("load", tmp_path / "nowhere.json", code=2)


def test_nothing_needs_a_new_owner_once_handed_over(run, send, monkeypatch):
    certified(run)
    assert "--people" in run("orphans", code=2)
    monkeypatch.setenv("PATCHGRAPH_PEOPLE", PEOPLE)
    send(edit("7f3a:12", 2, {"owner": CY}, {"owner": BO}), by=CY)
    assert run("orphans") == "Every owner is here.\n"


@pytest.mark.parametrize("content", ["{", "[]", '{"people": {"ana": {}}}', '{"people": {}, "people": {}}'])
def test_a_bad_people_file_stops_everything(run, tmp_path, content):
    certified(run)
    path = tmp_path / "people.json"
    path.write_text(content)
    assert "people.json" in run("--people", path, "queue", code=2)
    assert "nowhere.json" in run("--people", tmp_path / "nowhere.json", "queue", code=2)


def test_a_waiting_restore_reads_well(run, send):
    certified(run)
    send(retire("7f3a:12", 2), by=BO)
    assert "only its owner, person:bo, can restore 7f3a:12" in send(restore("7f3a:12", 3), by=ANA)
    assert "      7f3a:12  restore metric\n" in run("queue")
    run("accept", "cs:4", "--as", BO)
    assert "7f3a:12  metric  version 4  draft  owned by person:bo" in run("show", "7f3a:12")


def test_decline_and_withdraw(run):
    certified(run)
    run("submit", TIGHTEN, "--as", ANA)
    assert run("decline", "cs:3", "--as", BO, "--reason", "not now") == "cs:3 rejected\n"
    run("submit", TIGHTEN, "--as", ANA)
    assert run("withdraw", "cs:4", "--as", ANA, "--reason", "oops") == "cs:4 rejected\n"
    assert run("queue") == "Nothing is waiting.\n"
    assert "not now" in run("history", "cs:3")


def test_why_it_waits(run, send):
    run("submit", CREATE, "--as", BO)
    assert "only its owner, person:bo, can certify 7f3a:12" in run("submit", CERTIFY, "--as", ANA)
    assert send(create("m:1"), by=BOT, wait=True) == "cs:3 proposed: waiting for any person, as asked\n"
    asked = send(edit("7f3a:12", 1, {"note": 1}, {"note": None}), wait=True)
    assert asked == "cs:4 proposed: waiting for person:bo, as asked\n"


def test_a_refusal_shows_what_is_there_now(run, send):
    certified(run)
    text = send(edit("7f3a:12", 2, {"name": "x"}, {"name": "old"}), code=1)
    assert text.startswith("refused: 7f3a:12: name is now 'Active customers'")
    assert "version 2" in text


def test_the_queue_says_what_changed_since_and_what_no_longer_fits(run, send):
    certified(run)
    run("submit", TIGHTEN, "--as", ANA)
    send(edit("7f3a:12", 2, {"name": "x"}, {"name": "Active customers"}), by=BO)
    assert "written against version 2, now 3" in run("queue") and "outdated" not in run("queue")
    send(edit("7f3a:12", 3, {"target.filter": "y"}, {"target.filter": "recordings_30d > 0"}), by=BO)
    assert "outdated: 7f3a:12: target.filter is now 'y'" in run("queue")


def test_the_queue_shows_every_kind_of_change(run, send):
    run("submit", CREATE, "--as", BO)
    assert "only its owner, person:bo, can retire 7f3a:12" in send(retire("7f3a:12", 1), by=BOT)
    take = edit("7f3a:12", 1, {"owner": ANA}, {"owner": BO})
    assert "only its owner, person:bo, can hand 7f3a:12 over" in send(take)
    send(create("m:1", name="a"), retire("7f3a:13", 1), by=BOT, wait=True)
    send(retire("7f3a:12", 1, None), by=BOT, wait=True)
    text = run("queue")
    assert "m:1  create metric" in text and 'name: null → "a"' in text
    assert "7f3a:13  retire link:uses from 7f3a:12 to type:hub_customer" in text
    assert "7f3a:12  retire metric" in text


def test_the_queue_names_the_object_a_changed_link_belongs_to(run, send):
    run("submit", CREATE, "--as", BO)
    send(edit("7f3a:13", 1, {"note": "x"}, {"note": None}), by=BOT, wait=True)
    assert '7f3a:13 (link:uses from 7f3a:12 to type:hub_customer)  note: null → "x"' in run("queue")


def test_text_from_a_writer_cannot_disguise_itself(run, send):
    send(create("m:1", name="a\x1b[2Kb\u202e"), by=BOT, wait=True, reason="fine\nm:1  retire")
    text = run("queue")
    assert "\x1b" not in text and "\u202e" not in text and "\nm:1  retire" not in text


@pytest.mark.parametrize(
    "content",
    ["", "{", '{"reason": "a", "reason": "b"}', '{"x": NaN}', "[" * 100_000, '"\\ud800"', "[1, 2]"],
)
def test_broken_files_are_explained(run, tmp_path, content):
    path = tmp_path / "bad.json"
    path.write_text(content)
    assert len(run("submit", path, "--as", ANA, code=1).splitlines()) == 1


def test_wrong_use(run, tmp_path, monkeypatch):
    assert "no-such.json" in run("submit", tmp_path / "no-such.json", "--as", ANA, code=2)
    assert "--as" in run("submit", CREATE, code=2)
    for args in (["show", "m:1"], ["queue"], ["history", "m:1"], ["rebuild"], ["accept", "cs:1", "--as", BO]):
        assert "no graph at" in run(*args, code=2)
    assert not (tmp_path / "graph.db").exists()
    (tmp_path / "graph.db").write_text("this is not a database, it is a shopping list" * 30)
    assert "graph.db" in run("queue", code=2)
    monkeypatch.setenv("PATCHGRAPH_DB", str(tmp_path / "nowhere" / "graph.db"))
    assert "nowhere" in run("submit", CREATE, "--as", BO, code=2)


def test_an_empty_file_name_is_not_a_place_to_keep_a_graph(run, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert "--db" in run("--db", "", "submit", CREATE, "--as", BO, code=2)
    monkeypatch.setenv("PATCHGRAPH_DB", "")
    run("submit", CREATE, "--as", BO)
    assert (tmp_path / "patchgraph.db").exists()


def test_asking_for_something_that_is_not_there(run):
    run("submit", CREATE, "--as", BO)
    assert "m:9" in run("show", "m:9", code=1)
    assert "m:9" in run("history", "m:9", code=1)
    assert "cs:9" in run("history", "cs:9", code=1)
