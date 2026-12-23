"""Behaviour specific to Linear."""

import http.client
import re
import urllib.error

import pytest

from fakes import STATES, http_error

PR = "https://github.com/o/r/pull/1"
CONFIG = ".made-to-spec.yml"
PLAIN = [s for s in STATES if s[0] not in ("In Review", "Blocked")]


@pytest.mark.parametrize("state,name", [
    ("backlog", "Backlog"), ("in-progress", "In Progress"), ("in-review", "In Review"),
    ("blocked", "Blocked"), ("done", "Done"), ("cancelled", "Canceled")])
def test_states_map_both_ways(linear, state, name):
    item = linear.create()
    linear.ok("move", item["id"], "--state", state, "--pr", PR, "--execute")
    issue = linear.fake.get(item["id"])
    assert linear.fake.state_of(issue)["name"] == name
    assert issue["labels"] == []
    assert linear.ok("show", item["id"])["state"] == state


@pytest.mark.parametrize("name,kind,state", [
    ("Needs triage", "triage", "backlog"), ("Todo", "unstarted", "backlog"),
    ("Icebox", "backlog", "backlog"), ("Coding", "started", "in-progress"),
    ("Shipped", "completed", "done"), ("Duplicate", "duplicate", "cancelled"),
    ("Won't do", "canceled", "cancelled"), ("in review ", "started", "in-review")])
def test_custom_states_are_read_by_type(linear, name, kind, state):
    linear.fake.set_states([(name, kind)])
    linear.fake.add(state=name)
    assert linear.ok("show", "ABC-1")["state"] == state


def test_custom_states_are_written_by_type(linear):
    linear.fake.set_states([("Icebox", "backlog"), ("QA", "started"), ("Coding", "started"),
                            ("Shipped", "completed"), ("Dropped", "canceled")])
    (linear.root / CONFIG).write_text(
        "tracker: linear\nlinear_team: Widgets\nstate_in_review: qa\n")
    item = linear.create()
    for state, name in (("in-progress", "Coding"), ("in-review", "QA"), ("done", "Shipped"),
                        ("cancelled", "Dropped"), ("backlog", "Icebox")):
        moved = linear.ok("move", item["id"], "--state", state, "--pr", PR, "--execute")
        assert linear.fake.state_of(linear.fake.get(item["id"]))["name"] == name
        assert moved["item"]["state"] == state


def test_which_state_is_chosen(linear):
    """The usual name first, then the first of its type; never a duplicate."""
    linear.fake.set_states([
        ("Backlog", "backlog"), ("Coding", "started"), ("In Progress", "started"),
        ("Duplicate", "duplicate"), ("Dropped", "canceled"), ("Rejected", "canceled"),
        ("Shipped", "completed"), ("Archived", "completed")])
    linear.create()
    for state, name in (("in-progress", "In Progress"), ("cancelled", "Dropped"),
                        ("done", "Shipped")):
        linear.ok("move", "ABC-1", "--state", state, "--pr", PR, "--execute")
        assert linear.fake.state_of(linear.fake.get("ABC-1"))["name"] == name


def test_a_label_does_not_count_when_the_team_has_the_state(linear):
    linear.fake.add_label("mts:blocked")
    linear.fake.add(state="In Progress")["labels"] = [linear.fake.labels[0]["id"]]
    assert linear.ok("show", "ABC-1")["state"] == "in-progress"


def test_two_teams_with_one_name_are_refused(linear):
    linear.fake.teams["T2"] = "Widgets"
    result = linear.run("list")
    assert result.code == 1 and "more than one" in result.err


def test_a_named_state_the_team_lacks_is_refused(linear):
    (linear.root / CONFIG).write_text(
        "tracker: linear\nlinear_team: Widgets\nstate_blocked: On hold\n")
    linear.fake.add()
    for args in (["move", "ABC-1", "--state", "blocked"], ["init"]):
        result = linear.run(*args, "--execute")
        assert result.code == 1 and "On hold" in result.err


def test_labels_stand_in_for_missing_states(linear):
    linear.fake.set_states(PLAIN)
    item = linear.create()
    result = linear.run("move", item["id"], "--state", "blocked", "--execute")
    assert result.code == 1 and "init --execute" in result.err

    before = linear.fingerprint()
    assert linear.ok("init")["plan"] == [
        "Widgets: create label mts:in-review", "Widgets: create label mts:blocked"]
    assert linear.fingerprint() == before and len(linear.fake.labels) == 0
    linear.ok("init", "--execute")
    assert linear.ok("init", "--execute")["plan"] == []

    issue = linear.fake.get(item["id"])
    names = {l["id"]: l["name"] for l in linear.fake.labels}
    for state, name, labels in (
        ("blocked", "In Progress", ["mts:blocked"]),
        ("in-review", "In Progress", ["mts:in-review"]),
        ("in-progress", "In Progress", []),
        ("blocked", "In Progress", ["mts:blocked"]),
        ("done", "Done", []),
    ):
        moved = linear.ok("move", item["id"], "--state", state, "--pr", PR, "--execute")
        assert moved["item"]["state"] == state
        assert linear.fake.state_of(issue)["name"] == name
        assert [names[l] for l in issue["labels"]] == labels


def test_init_creates_only_the_labels_the_team_needs(linear):
    assert linear.ok("init", "--execute")["plan"] == []
    linear.fake.set_states([s for s in STATES if s[0] != "Blocked"])
    linear.fake.add_label("mts:blocked", team="T2")  # another team's label is no use
    assert linear.ok("init")["plan"] == ["Widgets: create label mts:blocked"]
    linear.fake.add_label("MTS:Blocked", team=None)  # a workspace label is
    assert linear.ok("init")["plan"] == []


def test_a_leftover_label_does_not_hide_a_finished_state(linear):
    linear.fake.add_label("mts:blocked")
    issue = linear.fake.add(state="Done")
    issue["labels"] = [linear.fake.labels[0]["id"]]
    assert linear.ok("show", "ABC-1")["state"] == "done"


def test_init_without_a_key_writes_the_config_and_says_so(linear, monkeypatch):
    monkeypatch.delenv("LINEAR_API_KEY")
    result = linear.run("init", "--done-policy", "on-merge", "--execute")
    assert result.code == 0
    assert result.err.startswith("note: ") and "LINEAR_API_KEY" in result.err
    assert "on-merge" in (linear.root / CONFIG).read_text()
    assert linear.fake.calls == []


@pytest.mark.parametrize("key", [None, "", "bad\nkey", "clé"])
def test_other_commands_need_a_usable_key(linear, monkeypatch, key):
    if key is None:
        monkeypatch.delenv("LINEAR_API_KEY")
    else:
        monkeypatch.setenv("LINEAR_API_KEY", key)
    result = linear.run("list")
    assert result.code == 1 and "LINEAR_API_KEY" in result.err
    assert not key or key not in result.err


def test_an_unknown_team_is_refused(linear):
    (linear.root / CONFIG).write_text("tracker: linear\nlinear_team: Typo\n")
    for command in ("list", "init"):
        result = linear.run(command)
        assert result.code == 1 and "Typo" in result.err


def test_other_teams_items_are_refused(linear):
    linear.fake.set_states(STATES, "T2")
    linear.fake.add("T2")
    body = linear.body("x")
    for args in (["show", "OTH-1"], ["comment", "OTH-1", "--body-file", body, "--execute"],
                 ["create", "--title", "T", "--body-file", body, "--parent", "OTH-1"]):
        result = linear.run(*args)
        assert result.code == 1 and "OTH-1" in result.err
    assert linear.fake.writes == []


def test_a_child_in_another_team_counts(linear):
    linear.fake.set_states(STATES, "T2")
    parent = linear.create()
    linear.fake.add("T2", parent=linear.fake.get(parent["id"])["id"])
    children = [{"id": "OTH-1", "state": "backlog"}]
    assert linear.ok("show", parent["id"])["children"] == children
    assert linear.ok("list")["items"][0]["children"] == children


def test_items_in_the_bin_are_ignored(linear):
    linear.create()
    linear.create("Child", parent="ABC-1")
    linear.fake.get("ABC-2")["trashed"] = True
    assert linear.run("show", "ABC-2").code == 1
    assert linear.ok("show", "ABC-1")["children"] == []
    assert [i["id"] for i in linear.ok("list")["items"]] == ["ABC-1"]


def test_ids_can_be_typed_in_lower_case(linear):
    linear.create()
    assert linear.ok("show", "abc-1")["id"] == "ABC-1"


def test_comments_from_outside_linear_are_not_believed(linear):
    item = linear.create()["id"]
    linear.fake.comment(item, f"mts-pr: {PR}")
    linear.fake.comment(item, "mts-pr: https://evil.test/pull/1", external=True)
    assert linear.ok("show", item)["pr"] == PR
    assert [each["pr"] for each in linear.ok("list")["items"] if each["id"] == item] == [PR]
    comments = linear.ok("show", item, "--comments")["comments"]
    assert [comment["trusted"] for comment in comments] == [True, False]


def test_the_pr_is_saved_as_code(linear):
    """Linear swaps a bare pull request link for a reference of its own."""
    linear.create()
    linear.ok("move", "ABC-1", "--state", "in-review", "--pr", PR, "--execute")
    assert linear.fake.get("ABC-1")["comments"][0]["body"] == f"mts-pr: `{PR}`"
    assert linear.ok("show", "ABC-1")["pr"] == PR
    again = linear.ok("move", "ABC-1", "--state", "in-review", "--pr", PR, "--execute")
    assert again["plan"] == []


@pytest.mark.parametrize("link", [
    PR, f"`{PR}`", f"<{PR}>", f"[{PR}]({PR})", f"[{PR}](<{PR}>)",
    '<pull-request id="1-2" label="o/r#1" href="https://linear.app/x/review/y-1" />',
    "[o/r#1](https://linear.app/x/review/y-1)"])
def test_the_pr_is_read_however_linear_writes_links(linear, link):
    linear.create()
    linear.fake.comment("ABC-1", "mts-pr: https://github.com/o/r/pull/0")
    linear.fake.comment("ABC-1", f"mts-pr: {link}")
    for number in range(3):
        linear.fake.comment("ABC-1", f"Chat {number}")
    assert linear.ok("show", "ABC-1")["pr"] == PR
    assert linear.ok("list")["items"][0]["pr"] == PR


def test_the_comment_is_saved_before_done(linear):
    linear.create()
    linear.fake.calls.clear()
    linear.ok("move", "ABC-1", "--state", "done", "--no-pr", "x", "--execute")
    assert linear.fake.writes == ["AddComment", "UpdateIssue"]


def query_cost(query):
    """Linear's published sum: 0.1 a property, 1 an object, times page size."""
    tokens = re.findall(r"\([^)]*\)|[{}]|\w+", query[query.index("{", query.index(")")):])

    def block():
        total = 0
        while tokens:
            token = tokens.pop(0)
            if token == "}":
                return total
            args = tokens.pop(0) if tokens and tokens[0].startswith("(") else ""
            if tokens and tokens[0] == "{":
                tokens.pop(0)
                size = re.search(r"first: (\d+)", args)
                inside = 1 + block()
                assert size or "nodes" not in args
                total += inside * (int(size[1]) if size else 1)
            else:
                total += 0.1
        return total
    tokens.pop(0)
    return block()


def test_no_query_costs_more_than_linear_allows(linear):
    queries = linear.mts.LINEAR_QUERIES
    for name, query in queries.items():
        # A list with no page size counts as 50, so each one must set it.
        assert len(re.findall(r"nodes \{", query)) == query.count("first: "), name
        assert query_cost(query) < 10_000, name
    assert query_cost("query X($a: A) { teams(first: 50) { nodes { id } } }") > 50


def test_list_asks_for_archived_items(linear):
    assert "includeArchived: true" in linear.mts.LINEAR_QUERIES["Issues"]


# --- network trouble -------------------------------------------------------

@pytest.mark.parametrize("problem", [
    lambda: http_error(429), lambda: http_error(503),
    lambda: urllib.error.URLError("down"), lambda: TimeoutError("slow")])
def test_reads_are_retried(linear, problem):
    linear.create()
    linear.fake.fail["Issue"] = [problem(), problem()]
    assert linear.ok("show", "ABC-1")["id"] == "ABC-1"
    linear.fake.fail["Issue"] = [problem() for _ in range(9)]
    result = linear.run("show", "ABC-1")
    assert result.code == 1 and result.err.startswith("error: ")


@pytest.mark.parametrize("problem", [
    lambda: http_error(503), lambda: urllib.error.URLError("down"), lambda: TimeoutError("slow")])
def test_writes_are_not_retried(linear, problem):
    """The first try may have worked, and a second would make a duplicate."""
    linear.fake.fail["CreateIssue"] = [problem()]
    result = linear.run("create", "--title", "A", "--body-file", linear.body("x"), "--execute")
    assert result.code == 1 and "may have" in result.err
    assert linear.fake.writes == ["CreateIssue"]


def test_a_rate_limited_write_is_retried(linear):
    linear.fake.fail["CreateIssue"] = [http_error(429)]
    assert linear.create()["id"] == "ABC-1"


def test_refusals_from_linear_are_shown_once(linear):
    linear.fake.fail["Team"] = [http_error(401, "Authentication required")]
    result = linear.run("list")
    assert result.code == 1 and "Authentication required" in result.err
    assert len(linear.fake.calls) == 1


def test_an_unsuccessful_write_is_an_error(linear):
    linear.create()
    linear.fake.fail["UpdateIssue"] = {"data": {"issueUpdate": {"success": False}}}
    result = linear.run("move", "ABC-1", "--state", "blocked", "--execute")
    assert result.code == 1


def test_a_cut_off_error_is_still_an_error(linear, monkeypatch):
    error = http_error(400)

    def read():
        raise http.client.IncompleteRead(b"")
    monkeypatch.setattr(error, "read", read)
    linear.fake.fail["Team"] = [error]
    assert linear.run("list").code == 1


def test_a_write_that_cannot_be_read_back_gives_the_id(linear):
    linear.fake.fail["Issue"] = [http_error(400, "Nope")]
    result = linear.run("create", "--title", "A", "--body-file", linear.body("x"), "--execute")
    assert result.code == 1
    assert "ABC-1" in result.err and "was made" in result.err
