from helpers import ANA, BO, change_set, create, edit, link, retire
from patchgraph.graph import Graph, apply, recheck, touched


def build(*change_sets):
    graph = Graph()
    for seq, cs in enumerate(change_sets, start=1):
        apply(graph, cs, seq)
    return graph


def status(id, base, new, old, by=BO):
    return change_set(edit(id, base, {"status": new}, {"status": old}), by=by)


def test_a_new_object_is_a_draft_at_version_1():
    graph = build(change_set(create("m:1", name="Active"), link("l:1", "m:1", "type:hub")))
    metric = graph.get("m:1")
    assert (metric.version, metric.status, metric.fields["name"]) == (1, "draft", "Active")
    assert metric.author == ANA


def test_one_change_set_adds_one_version_however_much_it_touches():
    graph = build(
        change_set(create("m:1", name="a")),
        change_set(edit("m:1", 1, {"name": "b"}, {"name": "a"}), link("l:1", "m:1", "type:hub")),
    )
    assert graph.get("m:1").version == 2


def test_a_link_touches_the_object_it_starts_from_and_not_its_target():
    graph = build(change_set(create("r:1")), change_set(create("m:1")))
    cs = change_set(link("l:1", "r:1", "m:1"))
    assert touched(graph, cs) == {"l:1", "r:1"}
    apply(graph, cs, 3)
    assert (graph.get("r:1").version, graph.get("m:1").version) == (2, 1)
    cs = change_set(retire("l:1", 1))
    assert touched(graph, cs) == {"l:1", "r:1"}
    apply(graph, cs, 4)
    assert (graph.get("r:1").version, graph.get("l:1").retired) == (3, True)


def test_null_clears_a_field():
    graph = build(
        change_set(create("m:1", name="a", unit=None)),
        change_set(edit("m:1", 1, {"name": None}, {"name": "a"})),
    )
    assert graph.get("m:1").fields == {"status": "draft"}


def test_an_edit_drops_reviewed_to_draft_and_leaves_certified():
    for level, after in (("reviewed", "draft"), ("certified", "certified")):
        graph = build(
            change_set(create("m:1", name="a", owner=BO)),
            status("m:1", 1, level, "draft"),
            change_set(edit("m:1", 2, {"name": "b"}, {"name": "a"})),
        )
        assert graph.get("m:1").status == after


def test_a_link_change_drops_reviewed_to_draft():
    graph = build(
        change_set(create("m:1")),
        status("m:1", 1, "reviewed", "draft"),
        change_set(link("l:1", "m:1", "type:hub")),
    )
    assert graph.get("m:1").status == "draft"


def test_marking_reviewed_does_not_make_the_reviewer_the_author():
    graph = build(change_set(create("m:1")), status("m:1", 1, "reviewed", "draft"))
    assert (graph.get("m:1").author, graph.get("m:1").version) == (ANA, 2)


def test_editors_are_remembered_until_the_next_review():
    graph = build(
        change_set(create("m:1", name="a")),
        change_set(edit("m:1", 1, {"name": "b"}, {"name": "a"}), by="agent:claude"),
    )
    assert graph.get("m:1").editors == {ANA, "agent:claude"}
    apply(graph, status("m:1", 2, "reviewed", "draft"), 3)
    assert (graph.get("m:1").editors, graph.get("m:1").author) == (frozenset(), "agent:claude")
    apply(graph, change_set(edit("m:1", 3, {"name": "c"}, {"name": "b"}), by=BO), 4)
    assert graph.get("m:1").editors == {BO}


def test_retiring_keeps_the_object_and_names_its_successor():
    graph = build(change_set(create("m:1")), change_set(create("m:2")), change_set(retire("m:1", 1, "m:2")))
    assert graph.get("m:1").retired and graph.get("m:1").fields["successor"] == "m:2"


def certified_report():
    """A certified report that uses a metric, after four change sets."""
    return build(
        change_set(create("m:1", name="a")),
        change_set(create("r:1", owner=BO)),
        change_set(link("l:1", "r:1", "m:1")),
        status("r:1", 2, "certified", "draft"),
    )


def test_recheck_is_flagged_when_a_target_changes_and_the_status_stays():
    graph = certified_report()
    assert recheck(graph, "r:1") == []
    apply(graph, change_set(edit("m:1", 1, {"name": "b"}, {"name": "a"})), 5)
    assert recheck(graph, "r:1") == ["m:1 has changed"]
    assert graph.get("r:1").status == "certified"
    apply(graph, status("r:1", 3, "certified", "certified"), 6)
    assert recheck(graph, "r:1") == []


def test_recheck_ignores_a_status_change_on_the_target():
    graph = certified_report()
    apply(graph, status("m:1", 1, "reviewed", "draft"), 5)
    assert recheck(graph, "r:1") == []


def test_recheck_says_when_a_target_is_retired_and_skips_drafts_and_retired_links():
    graph = certified_report()
    apply(graph, change_set(retire("m:1", 1)), 5)
    assert recheck(graph, "r:1") == ["m:1 is retired"]
    apply(graph, change_set(retire("l:1", 1)), 6)
    assert recheck(graph, "r:1") == []
    apply(graph, change_set(create("r:2"), link("l:2", "r:2", "m:1")), 7)
    assert recheck(graph, "r:2") == []


def test_a_copy_is_separate():
    graph = certified_report()
    copy = graph.copy()
    apply(copy, change_set(edit("m:1", 1, {"name": "b"}, {"name": "a"})), 5)
    assert graph.get("m:1").fields["name"] == "a" and copy.get("m:1").version == 2
