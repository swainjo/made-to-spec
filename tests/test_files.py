"""Behaviour specific to the files tracker."""

import json
import os
import shutil
import stat
import subprocess
import sys

import pytest

from conftest import SCRIPT, git, snapshot

TRACKS = "docs/tracks"


def track(h, name):
    return h.root / TRACKS / name


def test_file_layout(files):
    parent = files.create("Parent")
    item = files.create("Add: a Café / log-in!", "# Goal\n\nText.", parent=parent["id"])
    assert item["id"] == "T-0002"
    assert item["url"] == "docs/tracks/0002-add-a-cafe-log-in.md"
    text = track(files, "0002-add-a-cafe-log-in.md").read_text()
    head, body = text.split("---\n")[1:]
    keys = dict(line.split(": ", 1) for line in head.splitlines())
    assert list(keys) == ["id", "title", "state", "parent", "created", "updated"]
    assert keys["title"] == "Add: a Café / log-in!"
    assert keys["parent"] == "T-0001"
    assert body == "\n# Goal\n\nText.\n"


def test_log_layout(files):
    item = files.create()
    files.ok("comment", item["id"], "--body-file", files.body("Hello."), "--execute")
    text = (files.root / item["url"]).read_text()
    assert "\nThe spec.\n\n## Log\n\n### 20" in text
    assert text.endswith("Z\n\nHello.\n")


def test_title_with_no_letters_still_gets_a_name(files):
    assert files.create("日本")["url"] == "docs/tracks/0001-item.md"


def test_long_titles_make_short_names(files):
    assert len(os.path.basename(files.create("word " * 90)["url"])) < 70


def test_custom_folder(files):
    (files.root / ".made-to-spec.yml").write_text("tracker: files\ntracks_dir: specs/open\n")
    assert files.create("A")["url"] == "specs/open/0001-a.md"


def test_folder_linked_outside_the_project_is_refused(files):
    outside = files.root.parent / "outside"
    outside.mkdir()
    (files.root / "docs").symlink_to(outside)
    result = files.run("create", "--title", "A", "--body-file", files.body("x"), "--execute")
    assert result.code == 1
    assert list(outside.iterdir()) == []


def test_other_files_in_the_folder_are_ignored(files):
    item = files.create()
    track(files, "README.md").write_text("Hello")
    track(files, "notes-0001-x.md").write_text("Hello")
    assert [i["id"] for i in files.ok("list")["items"]] == [item["id"]]


def test_hand_edits_survive(files):
    item = files.create()
    path = files.root / item["url"]
    path.write_text(path.read_text().replace("state: backlog", "state: backlog\nowner: Sam"))
    os.chmod(path, 0o664)
    files.ok("move", item["id"], "--state", "blocked", "--execute")
    text = path.read_text()
    assert "owner: Sam\n" in text and "state: blocked\n" in text
    assert stat.S_IMODE(path.stat().st_mode) == 0o664


def test_a_spec_may_contain_rules_and_a_comment_may_contain_a_log_heading(files):
    item = files.create("A", "One\n\n---\n\nTwo: 2")
    files.ok("comment", item["id"], "--body-file", files.body("a\n\n## Log\n\nb"), "--execute")
    shown = files.ok("show", item["id"], "--comments")
    assert shown["body"] == "One\n\n---\n\nTwo: 2"
    assert [c["body"] for c in shown["comments"]] == ["a\n\n## Log\n\nb"]


def test_text_that_would_break_the_log_is_refused(files):
    item = files.create()
    before = files.fingerprint()
    for command, text in (
        ("update", "Spec\n\n## Log\n\nmine"),
        ("comment", "a\n\n### 2026-01-01T00:00:00Z\n\nb"),
    ):
        result = files.run(command, item["id"], "--body-file", files.body(text), "--execute")
        assert result.code == 1
    assert files.fingerprint() == before


def test_a_comment_that_would_break_the_log_fails_the_dry_run_too(files):
    item = files.create()
    body = files.body("### 2026-01-01T00:00:00Z")
    assert files.run("comment", item["id"], "--body-file", body).code == 1


def test_text_under_log_without_a_date_is_refused(files):
    """A hand-written '## Log' in the spec must not hide what follows it."""
    item = files.create()
    path = files.root / item["url"]
    path.write_text(path.read_text() + "\n```\n## Log\n```\n\nPart 2\n")
    result = files.run("show", item["id"])
    assert result.code == 1
    assert "0001-an-item.md" in result.err and "## Log" in result.err


def test_dates(files, monkeypatch):
    times = [f"2026-01-0{day}T00:00:00Z" for day in (1, 2, 3)]
    def at(day):
        monkeypatch.setattr(files.mts, "now", lambda: times[day])
    at(0)
    item = files.create()
    path = files.root / item["url"]
    assert f"created: {times[0]}\nupdated: {times[0]}\n" in path.read_text()
    at(1)
    files.ok("comment", item["id"], "--body-file", files.body("x"), "--execute")
    assert f"created: {times[0]}\nupdated: {times[1]}\n" in path.read_text()
    assert files.ok("show", item["id"], "--comments")["comments"][0]["created"] == times[1]
    at(2)
    files.ok("update", item["id"], "--body-file", files.body("New"), "--execute")
    assert f"updated: {times[2]}\n" in path.read_text()


def test_windows_line_endings_are_kept(files):
    item = files.create("A", "One\n\nTwo")
    path = files.root / item["url"]
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    files.ok("move", item["id"], "--state", "blocked", "--execute")
    data = path.read_bytes()
    assert b"state: blocked\r\n" in data
    assert data.count(b"\n") == data.count(b"\r\n")


def test_new_files_have_normal_permissions(files):
    old = os.umask(0o022)
    try:
        path = files.root / files.create()["url"]
    finally:
        os.umask(old)
    assert stat.S_IMODE(path.stat().st_mode) == 0o644


def test_a_failed_write_leaves_the_file_as_it_was(files, monkeypatch):
    item = files.create()
    before = files.fingerprint()

    def fail(*args):
        raise OSError("disk full")
    monkeypatch.setattr(files.mts.os, "replace", fail)
    result = files.run("move", item["id"], "--state", "blocked", "--execute")
    monkeypatch.undo()
    assert result.code == 1 and "disk full" in result.err
    assert snapshot(files.root) == before


def test_writes_at_the_same_time_all_survive(files):
    def start(*args):
        return subprocess.Popen([sys.executable, str(SCRIPT), *args, "--execute"],
                                cwd=files.root, stdout=subprocess.DEVNULL)
    item = files.create("First")
    body = str(files.body("x"))
    jobs = [start("create", "--title", "Same", "--body-file", body) for _ in range(6)]
    jobs += [start("comment", item["id"], "--body-file", body) for _ in range(6)]
    assert [job.wait() for job in jobs] == [0] * 12
    assert len(files.ok("list")["items"]) == 7
    assert len(files.ok("show", item["id"], "--comments")["comments"]) == 6


# --- IDs -------------------------------------------------------------------

def test_two_files_with_one_id_stop_every_command(files):
    item = files.create("First")
    text = (files.root / item["url"]).read_text()
    track(files, "0001-second.md").write_text(text)
    body = files.body("x")
    before = files.fingerprint()
    for args in (
        ["list"], ["show", "T-0001"], ["init", "--done-policy", "on-merge", "--execute"],
        ["create", "--title", "T", "--body-file", body, "--execute"],
        ["update", "T-0001", "--body-file", body, "--execute"],
        ["comment", "T-0001", "--body-file", body, "--execute"],
        ["move", "T-0001", "--state", "blocked", "--execute"],
    ):
        result = files.run(*args)
        assert result.code == 1, args
        assert "0001-first.md" in result.err and "0001-second.md" in result.err
    assert files.fingerprint() == before


@pytest.mark.parametrize("old,new", [
    ("id: T-0001", "id: T-0002"),
    ("id: T-0001\n", ""),
    ("state: backlog", "state: nearly"),
    ("title: First\n", ""),
    ("---\n", "", ),
    ("title: First", "title First"),
])
def test_a_damaged_file_is_named(files, old, new):
    item = files.create("First")
    path = files.root / item["url"]
    path.write_text(path.read_text().replace(old, new))
    result = files.run("list")
    assert result.code == 1
    assert "0001-first.md" in result.err


def test_ids_skip_numbers_used_on_any_branch(files):
    files.create("One")
    git(files.root, "add", "-A")
    git(files.root, "commit", "-qm", "one")
    git(files.root, "switch", "-qc", "local")
    files.create("Two")
    files.create("Three")
    git(files.root, "add", "-A")
    git(files.root, "commit", "-qm", "more")
    git(files.root, "switch", "-q", "main")
    assert files.create("Four")["id"] == "T-0004"

    clone = files.root.parent / "clone"
    git(files.root.parent, "clone", "-q", str(files.root), str(clone))
    os.chdir(clone)
    assert files.create("In the clone")["id"] == "T-0004"  # Four was never committed


def test_ids_on_branches_when_the_folder_is_a_link(files):
    (files.root / "specs").mkdir()
    (files.root / "docs").mkdir()
    (files.root / "docs/tracks").symlink_to("../specs")
    files.create("One")
    git(files.root, "add", "-A")
    git(files.root, "commit", "-qm", "one")
    git(files.root, "switch", "-qc", "other")
    files.create("Two")
    git(files.root, "add", "-A")
    git(files.root, "commit", "-qm", "two")
    git(files.root, "switch", "-q", "main")
    assert files.create("Three")["id"] == "T-0003"


def test_a_git_failure_is_not_ignored(files, tmp_path, monkeypatch):
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "git").write_text("#!/bin/sh\necho 'fatal: dubious ownership' >&2\nexit 128\n")
    (shim / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim}{os.pathsep}{os.environ['PATH']}")
    result = files.run("create", "--title", "A", "--body-file", files.body("x"), "--execute")
    assert result.code == 1 and "dubious ownership" in result.err


@pytest.mark.parametrize("name,item_id", [
    ("2-short.md", "T-0002"), ("00002-long.md", "T-00002"), ("0002-x.md", "T-00002")])
def test_numbers_must_be_written_the_standard_way(files, name, item_id):
    text = (files.root / files.create("A")["url"]).read_text()
    track(files, name).write_text(text.replace("T-0001", item_id))
    result = files.run("list")
    assert result.code == 1 and name in result.err


def test_ids_in_a_subfolder_of_a_repo(files):
    sub = files.root / "app"
    sub.mkdir()
    shutil.copy(files.root / ".made-to-spec.yml", sub)
    os.chdir(sub)
    files.create("One")
    git(files.root, "add", "-A")
    git(files.root, "commit", "-qm", "one")
    shutil.rmtree(sub / "docs")
    assert files.create("Two")["id"] == "T-0002"


def test_works_outside_git(files):
    shutil.rmtree(files.root / ".git")
    assert files.create()["id"] == "T-0001"
    assert files.create()["id"] == "T-0002"


def test_ids_pass_9999(files):
    item = files.create("A")
    path = files.root / item["url"]
    text = path.read_text().replace("T-0001", "T-9999")
    path.rename(path.with_name("9999-a.md"))
    path.with_name("9999-a.md").write_text(text)
    assert files.create("B")["id"] == "T-10000"
    assert [i["id"] for i in files.ok("list")["items"]] == ["T-9999", "T-10000"]


# --- git (D10) -------------------------------------------------------------

def test_git_is_only_ever_read(files, tmp_path, monkeypatch):
    git(files.root, "add", "-A")
    git(files.root, "commit", "-qm", "start")
    head = git(files.root, "rev-parse", "HEAD")
    shim, log = tmp_path / "bin", tmp_path / "git.log"
    shim.mkdir()
    (shim / "git").write_text(
        f'#!/bin/sh\necho "$1" >> "{log}"\nexec "{shutil.which("git")}" "$@"\n')
    (shim / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim}{os.pathsep}{os.environ['PATH']}")

    item = files.create()
    body = files.body("x")
    files.ok("init", "--done-policy", "on-merge", "--execute")
    files.ok("update", item["id"], "--body-file", body, "--execute")
    files.ok("comment", item["id"], "--body-file", body, "--execute")
    files.ok("move", item["id"], "--state", "done", "--no-pr", "x", "--execute")
    files.ok("list")

    assert set(log.read_text().split()) <= {"rev-parse", "for-each-ref", "ls-tree"}
    monkeypatch.undo()
    assert git(files.root, "rev-parse", "HEAD") == head
    assert git(files.root, "diff", "--cached", "--name-only") == ""


# --- as a real process -----------------------------------------------------

def test_runs_as_a_script(files):
    def run(*args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=files.root,
                              capture_output=True, text=True, encoding="utf-8",
                              env={**os.environ, "PYTHONIOENCODING": "ascii"})
    files.body("Spec with an é.")
    done = run("create", "--title", "Café", "--body-file", "../body.md", "--execute")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["item"]["title"] == "Café"
    assert run("show", "T-0002").returncode == 1
    assert run("nope").returncode == 2
    assert "__pycache__" not in " ".join(snapshot(files.root))
