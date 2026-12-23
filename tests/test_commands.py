"""The shared suite: behaviour every tracker backend must have."""

import pytest

STATES = ["backlog", "in-progress", "in-review", "blocked", "done", "cancelled"]
PR = "https://github.com/o/r/pull/1"
FIELDS = {"id", "title", "state", "parent", "children", "pr", "url", "body"}


# --- reading ---------------------------------------------------------------

def test_show_returns_the_whole_item(tracker):
    item = tracker.create("Fix: the thing", "# Goal\n\nDo it.")
    shown = tracker.ok("show", item["id"])
    assert shown == item
    assert set(shown) == FIELDS
    assert shown["title"] == "Fix: the thing"
    assert shown["body"] == "# Goal\n\nDo it."
    assert (shown["state"], shown["parent"], shown["children"], shown["pr"]) == (
        "backlog", None, [], None)


def test_show_comments(tracker):
    item = tracker.create()
    assert tracker.ok("show", item["id"], "--comments")["comments"] == []
    for text in ("First.", "Second\n\nwith two paragraphs."):
        tracker.ok("comment", item["id"], "--body-file", tracker.body(text), "--execute")
    shown = tracker.ok("show", item["id"], "--comments")
    assert [c["body"] for c in shown["comments"]] == [
        "First.", "Second\n\nwith two paragraphs."]
    assert all(set(c) == {"created", "trusted", "body"} and c["created"] and c["trusted"] is True
               for c in shown["comments"])
    assert shown["body"] == "The spec."


def test_a_body_keeps_its_indentation(tracker):
    assert tracker.create(body="\n    code\n\ntext  \n")["body"] == "    code\n\ntext  "


def test_list(tracker):
    assert tracker.ok("list") == {"items": []}
    a, b = tracker.create("A"), tracker.create("B")
    tracker.ok("move", b["id"], "--state", "blocked", "--execute")
    items = tracker.ok("list")["items"]
    assert [i["id"] for i in items] == [a["id"], b["id"]]
    assert all(set(i) == FIELDS - {"body"} for i in items)
    assert [i["id"] for i in tracker.ok("list", "--state", "blocked")["items"]] == [b["id"]]
    assert tracker.ok("list", "--state", "done") == {"items": []}


def test_parent_and_children(tracker):
    parent = tracker.create("Parent")
    child = tracker.create("Child", parent=parent["id"])
    assert child["parent"] == parent["id"]
    assert tracker.ok("show", parent["id"])["children"] == [
        {"id": child["id"], "state": "backlog"}]


# --- writing ---------------------------------------------------------------

def test_update_replaces_the_spec_and_keeps_comments(tracker):
    item = tracker.create()
    tracker.ok("comment", item["id"], "--body-file", tracker.body("Keep me."), "--execute")
    result = tracker.ok("update", item["id"], "--body-file", tracker.body("New."), "--execute")
    assert result["executed"] is True and result["plan"]
    assert result["item"]["body"] == "New."
    shown = tracker.ok("show", item["id"], "--comments")
    assert [c["body"] for c in shown["comments"]] == ["Keep me."]


def test_every_state_can_be_reached_from_every_other(tracker):
    item = tracker.create()
    for start in STATES:
        for end in STATES:
            for state in (start, end):
                extra = ["--pr", PR] if state == "done" else []
                moved = tracker.ok("move", item["id"], "--state", state, *extra, "--execute")
                assert moved["item"]["state"] == state


def test_repeating_a_move_changes_nothing(tracker):
    item = tracker.create()
    tracker.ok("move", item["id"], "--state", "in-review", "--pr", PR, "--execute")
    before = tracker.fingerprint()
    again = tracker.ok("move", item["id"], "--state", "in-review", "--pr", PR, "--execute")
    assert again["plan"] == []
    assert tracker.fingerprint() == before


def test_pr_is_stored_with_any_state_and_the_latest_wins(tracker):
    item = tracker.create()
    move = ("move", item["id"], "--state", "in-progress")
    tracker.ok(*move, "--execute")
    assert tracker.ok(*move, "--pr", PR, "--execute")["item"]["pr"] == PR
    assert tracker.ok(*move, "--pr", PR + "2", "--execute")["item"]["pr"] == PR + "2"
    assert tracker.ok("show", item["id"])["pr"] == PR + "2"


# --- done rules ------------------------------------------------------------

def test_done_needs_a_pr_or_a_reason(tracker):
    item = tracker.create()
    before = tracker.fingerprint()
    for extra in ([], ["--execute"]):
        result = tracker.run("move", item["id"], "--state", "done", *extra)
        assert result.code == 1
        assert "--pr" in result.err and "--no-pr" in result.err
    assert tracker.fingerprint() == before


def test_done_with_a_stored_pr(tracker):
    item = tracker.create()
    tracker.ok("move", item["id"], "--state", "in-review", "--pr", PR, "--execute")
    done = tracker.ok("move", item["id"], "--state", "done", "--execute")
    assert (done["item"]["state"], done["item"]["pr"]) == ("done", PR)


def test_done_without_a_pr_records_the_reason(tracker):
    item = tracker.create()
    tracker.ok("move", item["id"], "--state", "done", "--no-pr", "Docs only", "--execute")
    shown = tracker.ok("show", item["id"], "--comments")
    assert shown["state"] == "done"
    assert "Docs only" in shown["comments"][-1]["body"]


@pytest.mark.parametrize("state", STATES)
def test_done_needs_every_child_finished(tracker, state):
    parent = tracker.create("Parent")
    child = tracker.create("Child", parent=parent["id"])
    tracker.ok("move", child["id"], "--state", state, "--pr", PR, "--execute")
    result = tracker.run("move", parent["id"], "--state", "done", "--pr", PR, "--execute")
    if state in ("done", "cancelled"):
        assert result.code == 0
    else:
        assert result.code == 1
        assert child["id"] in result.err
        assert tracker.ok("show", parent["id"])["state"] == "backlog"


# --- dry run ---------------------------------------------------------------

def test_nothing_is_written_without_execute(tracker):
    item = tracker.create()
    body = tracker.body("Changed.")
    before = tracker.fingerprint()
    for args in (
        ["init", "--done-policy", "on-merge"],
        ["create", "--title", "Another", "--body-file", body],
        ["update", item["id"], "--body-file", body],
        ["comment", item["id"], "--body-file", body],
        ["move", item["id"], "--state", "in-progress", "--pr", PR],
        ["move", item["id"], "--state", "done", "--no-pr", "Why"],
    ):
        result = tracker.ok(*args)
        assert result["executed"] is False
        assert result["item"] is None
        assert result["plan"] and all(isinstance(line, str) for line in result["plan"])
        assert tracker.fingerprint() == before, args


def test_the_first_create_can_be_a_dry_run(tracker):
    before = tracker.fingerprint()
    tracker.ok("create", "--title", "A", "--body-file", tracker.body("x"))
    assert tracker.fingerprint() == before


# --- exit codes ------------------------------------------------------------

def test_unknown_items_are_refused(tracker):
    body = tracker.body("x")
    for bad in (tracker.unknown_id, "nonsense", "../../etc/passwd"):
        for args in (
            ["show", bad],
            ["update", bad, "--body-file", body, "--execute"],
            ["comment", bad, "--body-file", body, "--execute"],
            ["move", bad, "--state", "blocked", "--execute"],
            ["create", "--title", "T", "--body-file", body, "--parent", bad, "--execute"],
        ):
            result = tracker.run(*args)
            assert result.code == 1, args
            assert result.out == ""
            assert result.err.startswith("error: ") and bad in result.err


def test_bad_body_files_are_refused(tracker):
    item = tracker.create()
    empty = tracker.body(" \n\n")
    binary = tracker.root.parent / "binary"
    binary.write_bytes(b"\xff\xfe\x00")
    for path in (empty, binary, tracker.root / "missing.md", tracker.root):
        for args in (["create", "--title", "T"], ["update", item["id"]], ["comment", item["id"]]):
            result = tracker.run(*args, "--body-file", path, "--execute")
            assert result.code == 1
            assert result.err.startswith("error: ")


@pytest.mark.parametrize("args", [
    [],
    ["unknown"],
    ["show"],
    ["list", "--state", "nearly"],
    ["show", "X", "--execute"],
    ["show", "bad\udcff"],
    ["create", "--title", "T"],
    ["create", "--title", " ", "--body-file", "f"],
    ["create", "--title", "two\nlines", "--body-file", "f"],
    ["move", "X"],
    ["move", "X", "--state", "nearly"],
    ["move", "X", "--state", "done", "--no-pr", " "],
    ["move", "X", "--state", "done", "--pr", "not a url"],
    ["move", "X", "--state", "done", "--pr", "https://x.test/1\nstate: done"],
    ["move", "X", "--state", "done", "--pr", "https://x.test/a[1]"],
    ["move", "X", "--state", "done", "--pr", "https://x.test/a(1)"],
    ["move", "X", "--state", "done", "--pr", "https://x.test/a`1"],
    ["move", "X", "--state", "done", "--pr", PR, "--no-pr", "both"],
    ["move", "X", "--state", "blocked", "--no-pr", "only for done"],
])
def test_bad_usage_exits_2(tracker, args):
    result = tracker.run(*args)
    assert result.code == 2
    assert result.out == ""
    assert result.err.startswith("error: ")


def test_help_exits_0(tracker):
    assert tracker.run("--help").code == 0
