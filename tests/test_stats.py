"""mts.py stats: counting what mts-close recorded."""

import json
import re

import pytest

NONE = {"items_checked": 0, "first_check_passed": 0, "checks": 0,
        "rows": {"met": 0, "not_met": 0, "not_verifiable": 0}, "unreadable": 0}
HEAD = "| Criterion | Result | Evidence |\n|---|---|---|\n"


def table(*results):
    return HEAD + "".join(f"| It works | {result} | `run` |\n" for result in results)


def check(*results):
    return f"Outcome.\n\n{table(*results)}\nmts-checked: abc123"


def counts(items=0, passed=0, checks=0, met=0, not_met=0, not_verifiable=0, unreadable=0):
    return {"items_checked": items, "first_check_passed": passed, "checks": checks,
            "rows": {"met": met, "not_met": not_met, "not_verifiable": not_verifiable},
            "unreadable": unreadable}


def record(tracker, item, *bodies):
    for body in bodies:
        tracker.ok("comment", item["id"], "--body-file", tracker.body(body), "--execute")


# --- every tracker ---------------------------------------------------------

def test_no_checks_is_all_zero(tracker):
    assert tracker.ok("stats") == NONE
    record(tracker, tracker.create(), "A note.", table("met"))  # a table, but no mts-checked line
    assert tracker.ok("stats") == NONE


def test_stats_counts_first_and_newest_checks(tracker):
    first, second, third, _ = (tracker.create(name) for name in "ABCD")
    record(tracker, first, check("met", "not met"), "Fixed it.", "More.", check("met", "met"))
    record(tracker, second, check("met", "not verifiable"))
    record(tracker, third, "No table.\n\nmts-checked: abc123", check("met"))
    assert tracker.ok("stats") == counts(
        items=3, passed=1, checks=5, met=4, not_verifiable=1, unreadable=1)


def test_stats_reads_items_in_every_state(tracker):
    states = ("backlog", "in-progress", "in-review", "blocked", "cancelled")
    for state in states:
        item = tracker.create(state)
        record(tracker, item, check("met"))
        tracker.ok("move", item["id"], "--state", state, "--execute")
    item = tracker.create("done")
    record(tracker, item, check("met"))
    tracker.ok("move", item["id"], "--state", "done", "--no-pr", "a test", "--execute")
    assert tracker.ok("stats") == counts(items=6, passed=6, checks=6, met=6)


def test_stats_changes_nothing(tracker):
    record(tracker, tracker.create(), check("met"))
    before = tracker.fingerprint()
    tracker.ok("stats")
    assert tracker.fingerprint() == before


@pytest.mark.parametrize("args", [("stats", "1"), ("stats", "--execute"), ("stats", "--items")])
def test_bad_usage_exits_2(tracker, args):
    result = tracker.run(*args)
    assert (result.code, result.out) == (2, "")


# --- one tracker -----------------------------------------------------------

def test_strangers_are_not_counted(github):
    github.create()
    github.fake.comment(1, check("met"), "NONE")
    assert github.ok("stats") == NONE


def test_comments_from_outside_linear_are_not_counted(linear):
    item = linear.create()
    linear.fake.comment(item["id"], check("met"), external=True)
    assert linear.ok("stats") == NONE


def test_linear_leaves_out_deleted_issues_and_other_teams(linear):
    record(linear, linear.create(), check("met"))
    linear.fake.get("ABC-1")["trashed"] = True
    other = linear.fake.add("T2")
    linear.fake.comment(other["identifier"], check("met"))
    assert linear.ok("stats") == NONE


def test_an_unreachable_tracker_exits_1(github):
    github.fake.fail["Issues"] = {"errors": [{"message": "Something went wrong"}]}
    result = github.run("stats")
    assert (result.code, result.out) == (1, "")
    assert "Something went wrong" in result.err


def test_linear_without_a_key_exits_1(linear, monkeypatch):
    monkeypatch.delenv("LINEAR_API_KEY")
    result = linear.run("stats")
    assert (result.code, result.out) == (1, "")


# --- from a file -----------------------------------------------------------

def comment(body, created="2026-01-01T00:00:00Z", trusted=True):
    return {"created": created, "trusted": trusted, "body": body}


@pytest.fixture
def from_file(files):
    """Runs stats --items on a list of items, in a project with no config."""
    (files.root / ".made-to-spec.yml").unlink()

    def run(content):
        text = content if isinstance(content, str) else json.dumps(content)
        path = files.root.parent / "items.json"
        path.write_text(text, encoding="utf-8")
        return files.run("stats", "--items", path)

    return run


@pytest.fixture
def one(from_file):
    """The counts for one item with one comment."""
    def run(body):
        result = from_file([{"id": "A-1", "comments": [comment(body)]}])
        assert result.code == 0, result.err
        return result.json
    return run


def test_items_file_gives_the_same_counts(tracker):
    first, second = tracker.create("A"), tracker.create("B")
    record(tracker, first, check("not met"), check("met"))
    record(tracker, second, "Text only.\n\nmts-checked: abc")
    shown = [tracker.ok("show", item["id"], "--comments") for item in (first, second)]
    path = tracker.body(json.dumps(shown))
    assert tracker.ok("stats", "--items", path) == tracker.ok("stats") == counts(
        items=2, checks=3, met=1, unreadable=1)


def test_empty_items_file(from_file):
    assert from_file([]).json == NONE


def test_comments_are_put_in_order_of_time(from_file):
    result = from_file([{"comments": [
        comment(check("met"), "2026-01-02T00:00:00.500Z"),
        comment(check("not verifiable"), "2026-01-02T00:30:00+01:00"),  # 1 January, 23:30 UTC
        comment(check("not met"), "2026-01-01T00:00:00Z")]}])
    assert result.json == counts(items=1, checks=3, met=1)


def test_an_unreadable_newest_check_adds_no_rows(from_file):
    result = from_file([{"comments": [
        comment(check("met"), "2026-01-01T00:00:00Z"),
        comment(check("maybe"), "2026-01-02T00:00:00Z")]}])
    assert result.json == counts(items=1, passed=1, checks=2, unreadable=1)


def test_untrusted_comments_in_a_file_are_left_out(from_file):
    assert from_file([{"comments": [comment(check("met"), trusted=False)]}]).json == NONE


@pytest.mark.parametrize("content", [
    "", "not json", "{}", '"text"', "[1]", '[{"id": "A-1"}]', '[{"comments": null}]',
    '[{"comments": ["text"]}]',
    json.dumps([{"comments": [{"created": "2026-01-01T00:00:00Z", "body": "x"}]}]),
    json.dumps([{"comments": [{"created": "2026-01-01T00:00:00Z", "trusted": True}]}]),
    json.dumps([{"comments": [{"trusted": True, "body": "x"}]}]),
    json.dumps([{"comments": [comment("x", created="yesterday")]}]),
    json.dumps([{"comments": [comment("x", trusted="false")]}]),
    json.dumps([{"comments": [comment(check("met"))]}, {"id": "A-2"}])])
def test_a_bad_items_file_is_refused(from_file, content):
    result = from_file(content)
    assert (result.code, result.out) == (1, "")
    assert re.match(r"error: .*items\.json", result.err)


def test_a_missing_items_file_is_refused(files):
    result = files.run("stats", "--items", "none.json")
    assert (result.code, result.out) == (1, "")


# --- reading a check comment -----------------------------------------------

@pytest.mark.parametrize("cell, key", [
    ("met", "met"), ("Met", "met"), ("**met**", "met"), ("`met`", "met"), ("__MET__", "met"),
    ("met, after a fix", "met"), ("**Met.** See below", "met"), ("**not met**", "not_met"),
    ("Not met: it fails", "not_met"), ("not verifiable", "not_verifiable"),
    ('`Not verifiable` ("fine by me")', "not_verifiable")])
def test_result_cells(one, cell, key):
    assert one(check(cell))["rows"] == {**NONE["rows"], key: 1}


@pytest.mark.parametrize("cell", ["", "metric", "yes", "unmet", "not", "not yet met", "partly met",
                                  "not metered", "✅"])
def test_a_result_that_is_not_one_of_the_three_is_unreadable(one, cell):
    assert one(check("met", cell)) == counts(items=1, checks=1, unreadable=1)


READABLE = {
    "escaped bars": HEAD + "| a \\| not met | met | `x \\| y` |",
    "as Linear stores it": "| Criterion | Result | Evidence |\n| -- | -- | -- |\n| a | met | b |",
    "no outer bars": "Criterion | Result\n:--|:-:\na | met",
    "columns in another order": "| **Result** | Criterion |\n|---|---|\n| met | not met |",
    "Windows line ends": (HEAD + "| a | met | b |").replace("\n", "\r\n"),
    "another table": "| Setting | Value |\n|---|---|\n| a | not met |\n\n" + table("met"),
    "code blocks with other content": (
        "```\n| a | b |\n```\n\n- Output:\n\n  ```\n  done\n  ```\n\n" + table("met")),
    "output folded away": (
        "<details>\n<summary>Output</summary>\n\n```\n<div>\n```\n\n</details>\n\n" + table("met")),
    "the table folded away": (
        "<details>\n<summary>Results</summary>\n\n" + table("met") + "\n</details>"),
    "HTML in code": HEAD + "| The page has a `<table>` | met | `<td>x</td>` |",
    "a link from Linear": (
        '<issue id="1" label="A-2" href="https://linear.app/x" />\n\n' + table("met")),
    "an example in a long code block": (
        "````\n```\n" + table("not met") + "```\n````\n\n" + table("met")),
    "an example in a code block": "```\n" + table("not met") + "```\n\n" + table("met"),
}


@pytest.mark.parametrize("name", READABLE)
def test_readable_tables(one, name):
    end = "\r\n" if "\r" in READABLE[name] else "\n"
    body = f"{READABLE[name]}{end}{end}mts-checked: abc"
    assert one(body) == counts(items=1, passed=1, checks=1, met=1)


def test_all_tables_with_a_result_column_count(one):
    assert one(f"{table('met')}\n{table('not met')}\nmts-checked: abc") == counts(
        items=1, checks=1, met=1, not_met=1)


def test_the_line_may_follow_the_table_directly(one):
    assert one(table("met") + "mts-checked: abc") == counts(items=1, passed=1, checks=1, met=1)


UNREADABLE = {
    "no table": "All good.",
    "no rows": HEAD,
    "no Result column": "| Criterion | Outcome |\n|---|---|\n| a | met |",
    "one of two tables has no rows": f"{table('met')}\n{HEAD}",
    "a row with no Result cell": HEAD + "| a |\n| b | met | c |",
    "a line break in a cell": HEAD + "| a | met | one\ntwo |\n| b | not met | c |",
    # The blank line ends the table, so the last row would be lost.
    "a blank line in a cell": HEAD + "| a | met | one\n\ntwo |\n| b | not met | c |",
    "a second table after a line that starts with code": (
        f"{table('met')}\n```x``` is the command\n\n{table('maybe')}"),
    # A bar that is not escaped moves the cells along.
    "a row with a cell too many": HEAD + "| x|met | not met | y |",
    "a row with a cell too few": HEAD + "| a | met |",
    "only a table in a code block": "```\n" + table("met") + "```",
}


@pytest.mark.parametrize("name", UNREADABLE)
def test_unreadable_tables(one, name):
    assert one(f"{UNREADABLE[name]}\n\nmts-checked: abc") == counts(
        items=1, checks=1, unreadable=1)


HTML_TABLE = ("<table>\n<tr><th>Criterion</th><th>Result</th></tr>\n"
              "<tr><td>a</td><td>not met</td></tr>\n</table>")
LOST = {
    "an HTML table": HTML_TABLE,
    "an HTML table on one line": "See: " + HTML_TABLE.replace("\n", ""),
    "an HTML table in capitals": HTML_TABLE.upper(),
    "an HTML table in a list": "- " + HTML_TABLE.replace("\n", "\n  "),
    "an HTML table after escaped backticks": "\\`" + HTML_TABLE.replace("\n", "") + "\\`",
    "an HTML table between code on two lines": "`a\n` " + HTML_TABLE.replace("\n", "") + " `b`",
    "an HTML table in backticks right under HTML": (
        "<div>\n`" + HTML_TABLE.replace("\n", "") + "`"),
    "an HTML table in backticks under HTML after a code block in a list": (
        "- ```\n\n<div>\n`" + HTML_TABLE.replace("\n", "") + "`"),
    "an HTML table in backticks after a code block in a quote": (
        "> ```\n<div>\n```\n`" + HTML_TABLE.replace("\n", "") + "`"),
    "after backticks right under details": "<details>\n```\n\n" + table("not met") + "\n```\n</details>",
    "after backticks under a summary": (
        "<details><summary>Output</summary>\n```\nx\n\n" + table("not met") + "\n```\n</details>"),
    "after backticks right under a closing tag": "</div>\n```\n\n" + table("not met") + "\n```",
    "after backticks under an unknown tag": "<my-box>\n```\n\n" + table("not met") + "\n```",
    "after backticks in a processing instruction": (
        "<?x\n```\n?>\n\n" + table("not met") + "\n```\nx\n```\n```"),
    "in a block quote": "> " + table("not met").rstrip("\n").replace("\n", "\n> "),
    "in a block quote with no outer bars": "> A | Result\n> ---|---\n> a | not met",
    "in a list": "- " + table("not met").rstrip("\n").replace("\n", "\n  "),
    "in a list with no outer bars": "- A | Result\n  ---|---\n  a | not met",
    "indented": "    " + table("not met").rstrip("\n").replace("\n", "\n    "),
    "after indented backticks": "    ```\n\n" + table("not met"),
    "after backticks that are never closed": "```\n\n" + table("not met"),
    "after a code block in a list": "- ```\n  code\n  ```\n\n" + table("not met"),
    "after a code block in a quote": "> ```\n> code\n\n" + table("not met") + "\n```\nx\n```",
    "between two list code blocks": (
        "- ```\n  x\n  ```\n\n" + table("not met") + "\n- ```\n  x\n  ```"),
    "after a fence that closes with its list": (
        "- a\n  ```\n  x\n\n" + table("not met") + "\n```\n"),
    "after a fence of another kind": "```\nx\n```~~~\n```\n\n" + table("not met"),
    "after backticks in HTML": "<pre>\n```\n</pre>\n\n" + table("not met") + "\n```\nx\n```\n```",
    "after backticks in an HTML comment": (
        "<!--\n```\n-->\n\n" + table("not met") + "\n```\nx\n```\n```"),
    "in a quote right after another table": (
        "| A | B |\n|---|---|\n> " + table("not met").rstrip("\n").replace("\n", "\n> ")),
    "right after another table": "| A | B |\n|---|---|\n" + table("not met"),
    "with a one-column rule": "Result\n:-:\nnot met",
}


@pytest.mark.parametrize("name", LOST)
@pytest.mark.parametrize("order", ["last", "first"])
def test_a_second_table_is_never_lost(one, name, order):
    """It may be counted or make the comment unreadable, but not vanish."""
    parts = [table("met"), LOST[name]]
    body = "\n\n".join(parts if order == "last" else parts[::-1])
    result = one(f"{body}\n\nmts-checked: abc")
    assert result["first_check_passed"] == 0
    assert result["unreadable"] == 1 or result["rows"]["not_met"] == 1


# Python counts all of these as white space. Markdown does not.
ODD_SPACES = ["\u00a0", "\u2003", "\u3000", "\x85", "\u2028", "\x1c", "\v", "\f"]


@pytest.mark.parametrize("space", ODD_SPACES, ids=ascii)
@pytest.mark.parametrize("text", [
    "| A | B |\n|---|---|\n| a | b |\n{}\n" + table("not met"),  # not a blank line
    "<div>\n{}\n```\n\n" + table("not met") + "\n```",
    "| A | Result{} |\n|---|---|\n| a | not met |",
    "A | Result\n---|---{}\na | not met",
    "{}" + table("not met"),
    "```\n```{}\n```\n\n" + table("not met")])
def test_odd_spaces_never_hide_a_row(one, space, text):
    result = one(f"{table('met')}\n{text.format(space)}\n\nmts-checked: abc")
    assert result["first_check_passed"] == 0
    assert result["unreadable"] == 1 or result["rows"]["not_met"] == 1


def test_a_no_break_space_in_a_cell_can_be_read(one):
    body = HEAD + "| 5\u00a0MB | \u00a0met\u00a0 | a\u00a0b |\n\nmts-checked: abc"
    assert one(body) == counts(items=1, passed=1, checks=1, met=1)


def test_lone_carriage_returns_end_a_line(one):
    assert one(check("met", "not met").replace("\n", "\r")) == counts(
        items=1, checks=1, met=1, not_met=1)


def test_text_about_the_line_is_not_a_check(one):
    assert one(f"{table('met')}\nEnd it with `mts-checked: SHA`.") == NONE
