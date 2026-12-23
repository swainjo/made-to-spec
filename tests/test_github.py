"""Behaviour specific to GitHub Issues."""

import subprocess

import pytest

PR = "https://github.com/o/r/pull/1"
LABELS = ["mts:in-progress", "mts:in-review", "mts:blocked"]


@pytest.mark.parametrize("state,issue_state,reason,labels", [
    ("backlog", "OPEN", None, []),
    ("in-progress", "OPEN", None, ["mts:in-progress"]),
    ("in-review", "OPEN", None, ["mts:in-review"]),
    ("blocked", "OPEN", None, ["mts:blocked"]),
    ("done", "CLOSED", "COMPLETED", []),
    ("cancelled", "CLOSED", "NOT_PLANNED", []),
])
def test_states_map_both_ways(github, state, issue_state, reason, labels):
    item = github.create()
    issue = github.fake.issues[1]
    issue["labels"] = ["bug"]
    github.ok("move", item["id"], "--state", state, "--pr", PR, "--execute")
    assert (issue["state"], issue["stateReason"]) == (issue_state, reason)
    assert sorted(issue["labels"]) == sorted(["bug"] + labels)
    assert github.ok("show", item["id"])["state"] == state


@pytest.mark.parametrize("reason,state", [
    ("COMPLETED", "done"), ("NOT_PLANNED", "cancelled"), ("DUPLICATE", "cancelled"),
    (None, "cancelled")])
def test_closed_issues(github, reason, state):
    github.create()
    github.fake.issues[1].update(state="CLOSED", stateReason=reason, labels=["mts:blocked"])
    assert github.ok("show", "#1")["state"] == state


def test_only_one_state_label_is_left(github):
    github.create()
    github.fake.issues[1]["labels"] = LABELS[:]
    assert github.ok("show", "#1")["state"] == "blocked"
    github.ok("move", "#1", "--state", "in-review", "--execute")
    assert github.fake.issues[1]["labels"] == ["mts:in-review"]


def test_ids(github):
    assert github.create()["id"] == "#1"
    assert github.ok("show", "1") == github.ok("show", "#1")
    for bad in ("0", "#0", "##1", "o/r#1", "1.0", "99999999999"):
        assert github.run("show", bad).code == 1


def test_a_missing_label_is_explained(github):
    github.create()
    del github.fake.labels["mts:blocked"]
    before = github.fingerprint()
    result = github.run("move", "#1", "--state", "blocked", "--pr", PR, "--execute")
    assert result.code == 1
    assert "mts:blocked" in result.err and "init --execute" in result.err
    assert github.fingerprint() == before


def test_init_creates_only_missing_labels(github):
    del github.fake.labels["mts:blocked"]
    del github.fake.labels["mts:in-review"]
    github.fake.add_label("MTS:In-Review")
    before = github.fingerprint()
    plan = github.ok("init")["plan"]
    assert plan == ["o/r: create label mts:blocked"]
    assert github.fingerprint() == before
    github.ok("init", "--execute")
    assert github.fake.writes == ["CreateLabel"]
    assert github.ok("init", "--execute")["plan"] == []


def test_a_label_in_other_capitals_works(github):
    del github.fake.labels["mts:blocked"]
    github.fake.add_label("MTS:Blocked")
    github.create()
    assert github.ok("move", "#1", "--state", "blocked", "--execute")["item"]["state"] == "blocked"


def test_init_for_a_repo_that_cannot_be_read(github):
    (github.root / ".made-to-spec.yml").unlink()
    result = github.run("init", "--tracker", "github", "--github-repo", "o/typo", "--execute")
    assert result.code == 1 and "o/typo" in result.err
    assert not (github.root / ".made-to-spec.yml").exists()


# --- the stored PR ---------------------------------------------------------

def test_the_pr_is_a_comment_and_the_latest_wins(github):
    github.create()
    github.ok("move", "#1", "--state", "in-review", "--pr", PR, "--execute")
    assert github.fake.issues[1]["comments"][0]["body"] == f"mts-pr: {PR}"
    github.fake.comment(1, f"Note\n\nmts-pr: {PR}2\r\nmore")
    assert github.ok("show", "#1")["pr"] == PR + "2"
    assert github.ok("list")["items"][0]["pr"] == PR + "2"


def test_an_old_pr_comment_is_still_found(github):
    github.create()
    github.fake.comment(1, f"mts-pr: {PR}")
    for number in range(7):
        github.fake.comment(1, f"Chat {number}")
    assert github.ok("show", "#1")["pr"] == PR
    assert github.ok("list")["items"][0]["pr"] == PR
    assert len(github.ok("show", "#1", "--comments")["comments"]) == 8


def test_strangers_cannot_set_the_pr(github):
    """Anyone can comment on a public repo."""
    github.create()
    github.fake.comment(1, f"mts-pr: {PR}", "MEMBER")
    for association in ("NONE", "CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR"):
        github.fake.comment(1, "mts-pr: https://evil.test/pull/1", association)
    assert github.ok("show", "#1")["pr"] == PR
    github.fake.comment(1, f"mts-pr: {PR}3", "NONE", mine=True)
    assert github.ok("show", "#1")["pr"] == PR + "3"


def test_comments_from_strangers_are_marked(github):
    """So that a skill never believes a stranger's record of a check."""
    github.create()
    for association, mine in (("MEMBER", False), ("CONTRIBUTOR", False), ("NONE", False),
                              ("NONE", True)):
        github.fake.comment(1, "mts-checked: abc", association, mine=mine)
    comments = github.ok("show", "#1", "--comments")["comments"]
    assert [comment["trusted"] for comment in comments] == [True, False, False, True]


def test_text_about_the_pr_line_is_not_the_pr(github):
    github.create()
    github.fake.comment(1, f"Use `mts-pr: {PR}` to set it. See mts-pr: {PR}")
    assert github.ok("show", "#1")["pr"] is None


# --- other -----------------------------------------------------------------

def test_a_child_in_another_repo_has_a_full_id(github):
    github.create()
    github.create("Child", parent="#1")
    github.fake.issues[2]["repo"] = "o/other"
    assert github.ok("show", "#1")["children"] == [{"id": "o/other#2", "state": "backlog"}]


BROKEN = {"errors": [{"message": "Something went wrong"}]}


def test_a_failed_close_leaves_the_old_state(github):
    github.create()
    github.ok("move", "#1", "--state", "blocked", "--execute")
    github.fake.fail["CloseIssue"] = BROKEN
    result = github.run("move", "#1", "--state", "done", "--no-pr", "x", "--execute")
    assert result.code == 1
    assert "Something went wrong" in result.err and "Already done: added a comment" in result.err
    assert github.ok("show", "#1")["state"] == "blocked"


def test_a_failed_reopen_leaves_the_old_state(github):
    github.create()
    github.ok("move", "#1", "--state", "done", "--pr", PR, "--execute")
    github.fake.fail["ReopenIssue"] = BROKEN
    assert github.run("move", "#1", "--state", "blocked", "--execute").code == 1
    assert github.ok("show", "#1")["state"] == "done"


def test_state_labels_in_other_capitals_are_removed(github):
    github.create()
    del github.fake.labels["mts:blocked"]
    github.fake.add_label("MTS:Blocked")
    github.fake.issues[1]["labels"] = ["MTS:Blocked"]
    github.ok("move", "#1", "--state", "in-review", "--execute")
    assert github.fake.issues[1]["labels"] == ["mts:in-review"]


def test_a_renamed_repo_is_refused_before_any_write(github):
    github.create()
    github.fake.calls.clear()
    github.fake.renamed_to = "o/new"
    result = github.run("move", "#1", "--state", "blocked", "--execute")
    assert result.code == 1 and "renamed" in result.err
    result = github.run("create", "--title", "A", "--body-file", github.body("x"), "--execute")
    assert result.code == 1 and "renamed" in result.err
    assert github.run("list").code == 1
    assert github.fake.writes == []


def test_a_write_with_no_clear_answer_says_so(github, monkeypatch):
    real = github.fake.run

    def run(argv, **kwargs):
        if "mutation" in kwargs["input"]:
            return subprocess.CompletedProcess(argv, 1, "", "HTTP 502")
        return real(argv, **kwargs)
    monkeypatch.setattr(github.mts.subprocess, "run", run)
    result = github.run("create", "--title", "A", "--body-file", github.body("x"), "--execute")
    assert result.code == 1 and "may have been made" in result.err


def test_list_asks_for_every_state_and_the_newest_comments(github):
    query = github.mts.GITHUB_QUERIES["Issues"]
    assert "states:" not in query and "filterBy" not in query
    assert "comments(last: 50)" in query


@pytest.mark.parametrize("failure,text", [
    (FileNotFoundError(2, "No such file", "gh"), "not installed"),
    (subprocess.CompletedProcess([], 4, "", "To get started, please run: gh auth login"),
     "gh auth login"),
    (subprocess.CompletedProcess([], 0, "<html>", ""), "gh"),
])
def test_gh_problems_are_explained(github, monkeypatch, failure, text):
    def run(*args, **kwargs):
        if isinstance(failure, Exception):
            raise failure
        return failure
    monkeypatch.setattr(github.mts.subprocess, "run", run)
    result = github.run("list")
    assert result.code == 1
    assert result.err.startswith("error: ") and text in result.err
