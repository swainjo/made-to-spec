"""The rules init installs in AGENTS.md, and the line it adds to CLAUDE.md."""

import re

import pytest

from conftest import snapshot

START, END = "<!-- made-to-spec:start -->", "<!-- made-to-spec:end -->"
INIT = ("init", "--tracker", "files", "--execute")


@pytest.fixture
def bare(files):
    """A project with neither file."""
    for name in ("AGENTS.md", "CLAUDE.md", ".made-to-spec.yml"):
        (files.root / name).unlink()
    return files


def read(h, name):
    return (h.root / name).read_bytes().decode("utf-8")


def test_the_rules_are_all_there(bare):
    bare.ok(*INIT)
    text = read(bare, "AGENTS.md")
    assert text.startswith(START) and text.endswith(END + "\n")
    rules = re.findall(r"^(\d)\. (.*)$", text, re.M)
    assert [number for number, _ in rules] == list("12345")
    for (_, rule), words in zip(rules, (
        ("item is the spec", "before"),
        ("second spec or plan", "Superpowers", "writing-plans", "in the item"),
        ("branch name", "commits", "PR", "`Refs <ID>`", "never `Fixes` or `Closes`"),
        ("wrong or incomplete", "stop", "update the item with the user"),
        ("mts-close", "Never set an item to `done` yourself"),
    )):
        for word in words:
            assert word in rule
    assert read(bare, "CLAUDE.md") == "@AGENTS.md\n"


def test_the_exact_rules(bare):
    """The user agreed these words, so changing them should be deliberate."""
    bare.ok(*INIT)
    assert read(bare, "AGENTS.md") == """\
<!-- made-to-spec:start -->
## Made-to-spec

Work here is tracked as items. An item is a Linear issue, a GitHub issue or a track
file, as set in `.made-to-spec.yml`.

1. The item is the spec. Read it before you write any code.
2. Do not write a second spec or plan file into the repo. If a skill normally does that (such as Superpowers brainstorming or writing-plans), put the result in the item instead.
3. Create the branch and PR yourself, with the item's ID in the branch name, commits and PR. Write `Refs <ID>`, never `Fixes` or `Closes`, so that the tracker does not close the item by itself.
4. If the spec turns out to be wrong or incomplete, stop and update the item with the user. Do not quietly build something else.
5. When the work is finished, run the `mts-close` skill. Never set an item to `done` yourself.
<!-- made-to-spec:end -->
"""


def test_windows_files_get_windows_lines(bare):
    for name in ("AGENTS.md", "CLAUDE.md"):
        (bare.root / name).write_bytes(b"ours\r\n")
    bare.ok(*INIT)
    for name in ("AGENTS.md", "CLAUDE.md"):
        data = (bare.root / name).read_bytes()
        assert data.count(b"\n") == data.count(b"\r\n") > 2


def test_a_failed_label_leaves_the_project_alone(github):
    for name in ("AGENTS.md", "CLAUDE.md"):
        (github.root / name).unlink()
    del github.fake.labels["mts:blocked"]
    github.fake.fail["CreateLabel"] = {"errors": [{"message": "No"}]}
    before = snapshot(github.root)
    assert github.run("init", "--execute").code == 1
    assert snapshot(github.root) == before


@pytest.mark.parametrize("name", ["AGENTS.md", "CLAUDE.md"])
@pytest.mark.parametrize("text", ["```\ncode", "- a\n\n  ~~~sh\n  code\n", "<!-- note", "```\na\n```\n```"])
def test_a_file_that_ends_inside_code_or_a_comment_is_refused(bare, name, text):
    (bare.root / name).write_text(text)
    before = snapshot(bare.root)
    result = bare.run(*INIT)
    assert result.code == 1 and name in result.err and "never closed" in result.err
    assert snapshot(bare.root) == before


def test_links_in_a_circle_are_refused(bare):
    (bare.root / "CLAUDE.md").symlink_to("AGENTS.md")
    (bare.root / "AGENTS.md").symlink_to("CLAUDE.md")
    result = bare.run(*INIT)
    assert result.code == 1 and result.err.startswith("error: ")


def test_a_dry_run_changes_nothing(bare):
    before = snapshot(bare.root)
    plan = bare.ok("init", "--tracker", "files")["plan"]
    assert "AGENTS.md: add the Made-to-spec rules" in plan
    assert "CLAUDE.md: add the line @AGENTS.md" in plan
    assert snapshot(bare.root) == before


def test_twice_changes_nothing(bare):
    (bare.root / "AGENTS.md").write_text("# Ours")
    bare.ok(*INIT)
    before = snapshot(bare.root)
    assert bare.ok(*INIT)["plan"] == []
    assert snapshot(bare.root) == before


@pytest.mark.parametrize("ours", [
    b"# Ours\n\nBe kind.\n", b"no newline at the end", b"\n\n", b"",
    b"windows\r\nlines\r\n", b"mixed\r\nline\nendings\r", "\ufeffBOM and é\n".encode()])
def test_existing_text_is_kept_byte_for_byte(bare, ours):
    others = ("GEMINI.md", ".cursorrules", "AGENTS.override.md", "sub/AGENTS.md",
              ".claude/CLAUDE.md", ".github/copilot-instructions.md")
    for name in others:
        path = bare.root / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"theirs")
    for name in ("AGENTS.md", "CLAUDE.md"):
        (bare.root / name).write_bytes(ours)
    bare.ok(*INIT)
    for name, added in (("AGENTS.md", START), ("CLAUDE.md", "@AGENTS.md")):
        now = (bare.root / name).read_bytes()
        assert now.startswith(ours) and added.encode() in now[len(ours):].splitlines()
    for name in others:
        assert (bare.root / name).read_bytes() == b"theirs"


def test_old_rules_are_replaced_in_place(files):
    (files.root / "AGENTS.md").write_bytes(
        f"before\r\n{START}\r\nold rules\r\n{END}\r\nafter\n".encode())
    assert files.ok("init", "--execute")["plan"] == ["AGENTS.md: update the Made-to-spec rules"]
    text = read(files, "AGENTS.md")
    assert text.startswith(f"before\r\n{START}\r\n") and text.endswith(f"{END}\r\nafter\n")
    assert "old rules" not in text and text.count(START) == 1
    assert files.ok("init", "--execute")["plan"] == []


@pytest.mark.parametrize("text", [
    START, END, f"{END}\n{START}", f"{START}\n{END}\n{START}\n{END}", f"{START}\n{START}\n{END}"])
def test_damaged_markers_are_refused(bare, text):
    (bare.root / "AGENTS.md").write_text(text)
    before = snapshot(bare.root)
    result = bare.run(*INIT)
    assert result.code == 1 and "AGENTS.md" in result.err and "marker" in result.err
    assert snapshot(bare.root) == before


@pytest.mark.parametrize("line,present", [
    ("@AGENTS.md", True), ("See @AGENTS.md for more.", True), ("@./AGENTS.md", True),
    ("- @AGENTS.md", True), ("(@AGENTS.md)", True), ("\ufeff@AGENTS.md", True),
    ("```\ncode\n```\n@AGENTS.md", True), ("a ` tick\n\n@AGENTS.md\n\nand ` tick", True),
    ("`@AGENTS.md`", False), ("``@AGENTS.md``", False), ("```\n@AGENTS.md\n```", False),
    ("~~~\n@AGENTS.md\n~~~", False), ("- a:\n\n  ```\n  @AGENTS.md\n  ```", False),
    ("````md\n```\n@AGENTS.md\n```\n````", False), ("<!--\n@AGENTS.md\n-->", False),
    ("<!-- @AGENTS.md -->", False), ("@docs/AGENTS.md", False), ("@AGENTS.md.bak", False),
    ("me@AGENTS.md", False), ("Read AGENTS.md", False)])
def test_the_claude_line_is_added_only_when_missing(files, line, present):
    (files.root / "CLAUDE.md").write_text(line + "\n")
    plan = files.ok("init", "--execute")["plan"]
    assert plan == ([] if present else ["CLAUDE.md: add the line @AGENTS.md"])
    assert files.ok("init", "--execute")["plan"] == []


@pytest.mark.parametrize("link,target", [("CLAUDE.md", "AGENTS.md"), ("AGENTS.md", "CLAUDE.md")])
def test_one_file_under_both_names(bare, link, target):
    (bare.root / target).write_text("ours\n")
    (bare.root / link).symlink_to(target)
    bare.ok(*INIT)
    assert (bare.root / link).is_symlink()
    text = read(bare, target)
    assert text.startswith("ours\n") and text.count(START) == 1
    assert "\n@AGENTS.md" not in text  # it would import itself
    assert bare.ok(*INIT)["plan"] == []


def test_claude_linked_to_a_missing_agents_file(bare):
    (bare.root / "CLAUDE.md").symlink_to("AGENTS.md")
    bare.ok(*INIT)
    assert (bare.root / "CLAUDE.md").is_symlink()
    assert read(bare, "CLAUDE.md").count(START) == 1


def test_a_file_outside_the_project_is_not_written(bare, tmp_path_factory):
    shared = tmp_path_factory.mktemp("shared") / "AGENTS.md"
    shared.write_text("everyone's")
    (bare.root / "AGENTS.md").symlink_to(shared)
    result = bare.run(*INIT)
    assert result.code == 1 and "outside" in result.err
    assert shared.read_text() == "everyone's"
    assert not (bare.root / ".made-to-spec.yml").exists()


@pytest.mark.parametrize("make", [
    lambda path: path.mkdir(), lambda path: path.write_bytes(b"\xff\xfe"),
    lambda path: path.symlink_to("missing.md")])
@pytest.mark.parametrize("name", ["AGENTS.md", "CLAUDE.md"])
def test_unusable_files_are_refused_before_anything_is_written(bare, name, make):
    make(bare.root / name)
    before = snapshot(bare.root)
    result = bare.run(*INIT)
    assert result.code == 1 and name in result.err
    assert snapshot(bare.root) == before
