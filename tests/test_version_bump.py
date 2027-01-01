"""The CI check that a change to what installs run also raises the version (MTS-10)."""

import json
import os
import subprocess
import sys

import pytest

from conftest import ROOT

SCRIPT = ROOT / ".github/check_version.py"
ENV = dict(
    os.environ,
    GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
    GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
    GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid",
)
FILES = ["skills/a/SKILL.md", "scripts/mts.py", "docs/linear-mcp.md", "README.md"]


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, env=ENV, check=True, capture_output=True)


def write(repo, name, text):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def commit(repo):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", "c")


def set_version(repo, version):
    write(repo, "plugin.json", json.dumps({"version": version}))


@pytest.fixture
def repo(tmp_path):
    """A repo at 0.9.0 on main, with a pull request branch checked out."""
    git(tmp_path, "init", "-q")
    git(tmp_path, "symbolic-ref", "HEAD", "refs/heads/main")
    for name in FILES:
        write(tmp_path, name, f"{name}\n")
    set_version(tmp_path, "0.9.0")
    commit(tmp_path)
    git(tmp_path, "switch", "-q", "-c", "pr")
    return tmp_path


def check(repo, base="main"):
    commit(repo)
    return subprocess.run(
        [sys.executable, str(SCRIPT), base], cwd=repo, env=ENV, capture_output=True, text=True
    )


def add(repo):
    write(repo, "skills/b/SKILL.md", "new\n")
    return ["skills/b/SKILL.md"]


def edit_skill(repo):
    write(repo, "skills/a/SKILL.md", "reworded\n")
    return ["skills/a/SKILL.md"]


def edit_script(repo):
    write(repo, "scripts/mts.py", "changed\n")
    return ["scripts/mts.py"]


def edit_doc(repo):
    write(repo, "docs/linear-mcp.md", "changed\n")
    return ["docs/linear-mcp.md"]


def delete(repo):
    (repo / "skills/a/SKILL.md").unlink()
    return ["skills/a/SKILL.md"]


def move_out(repo):
    (repo / "skills/a/SKILL.md").rename(repo / "old-skill.md")
    return ["skills/a/SKILL.md"]


def non_ascii(repo):
    write(repo, "skills/a/é.md", "new\n")
    return ["skills/a/é.md"]


CHANGES = [add, edit_skill, edit_script, edit_doc, delete, move_out, non_ascii]


@pytest.mark.parametrize("change", CHANGES)
def test_change_without_a_higher_version_fails(repo, change):
    names = change(repo)
    result = check(repo)
    assert result.returncode == 1
    for name in names:
        assert name in result.stderr
    assert "0.9.0 on main" in result.stderr
    assert "0.9.0 in this pull request" in result.stderr
    for manifest in ("plugin.json", ".claude-plugin/plugin.json", ".claude-plugin/marketplace.json"):
        assert manifest in result.stderr


@pytest.mark.parametrize("change", CHANGES)
def test_change_with_a_higher_version_passes(repo, change):
    change(repo)
    set_version(repo, "0.9.1")
    result = check(repo)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("version, code", [("0.10.0", 0), ("1.0.0", 0), ("0.8.9", 1), ("0.9.0", 1)])
def test_versions_compare_as_numbers(repo, version, code):
    edit_script(repo)
    set_version(repo, version)
    assert check(repo).returncode == code


def test_other_files_need_no_new_version(repo):
    write(repo, "README.md", "changed\n")
    write(repo, "scripts/other.py", "new\n")
    result = check(repo)
    assert result.returncode == 0, result.stderr


def advance_main(repo, change, version):
    git(repo, "switch", "-q", "main")
    change(repo)
    set_version(repo, version)
    commit(repo)
    git(repo, "switch", "-q", "pr")


def test_compares_with_the_tip_of_the_target_branch(repo):
    edit_script(repo)
    set_version(repo, "0.9.1")
    commit(repo)
    advance_main(repo, edit_doc, "0.9.1")
    result = check(repo)
    assert result.returncode == 1
    assert "0.9.1 on main" in result.stderr


def test_ignores_what_only_the_target_branch_changed(repo):
    write(repo, "README.md", "changed\n")
    commit(repo)
    advance_main(repo, edit_doc, "0.9.1")
    result = check(repo)
    assert result.returncode == 0, result.stderr


def test_missing_target_branch_fails(repo):
    result = check(repo, "origin/nope")
    assert result.returncode == 1
    assert "origin/nope" in result.stderr


@pytest.mark.parametrize("manifest", [None, "not json", "{}", '{"version": "1.2"}', '{"version": 2}'])
@pytest.mark.parametrize("branch", ["main", "pr"])
def test_unreadable_version_fails(repo, branch, manifest):
    git(repo, "switch", "-q", branch)
    if manifest is None:
        (repo / "plugin.json").unlink()
    else:
        write(repo, "plugin.json", manifest)
    commit(repo)
    if branch == "main":
        git(repo, "switch", "-q", "pr")
    result = check(repo)
    assert result.returncode == 1
    assert "cannot read the version" in result.stderr
