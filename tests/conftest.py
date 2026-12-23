"""Shared fixtures.

A Harness sets up one tracker backend for the shared suite in
test_commands.py. To run that suite against another backend, write a Harness
for it and add it to HARNESSES.
"""

import copy
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from fakes import FakeGitHub, FakeLinear

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "mts.py"


def load_mts():
    spec = importlib.util.spec_from_file_location("mts", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(cwd, *args):
    return subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "-c", "commit.gpgsign=false", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout


def snapshot(root):
    """Every path under root (outside .git), with the bytes of each file."""
    return {
        str(p.relative_to(root)): p.read_bytes() if p.is_file() else None
        for p in sorted(root.rglob("*"))
        if ".git" not in p.relative_to(root).parts
    }


class Result:
    def __init__(self, code, out, err):
        self.code, self.out, self.err = code, out, err

    @property
    def json(self):
        return json.loads(self.out)


class Harness:
    """Runs mts.py in a throwaway project."""

    unknown_id = ""

    def __init__(self, root, monkeypatch, capsys):
        self.root, self.capsys = root, capsys
        self.mts = load_mts()
        monkeypatch.chdir(root)
        monkeypatch.delenv("LINEAR_API_KEY", raising=False)
        # As if init had already installed the rules.
        (root / "AGENTS.md").write_text(self.mts.RULES_BLOCK, encoding="utf-8")
        (root / "CLAUDE.md").write_text("@AGENTS.md\n")
        self.setup(monkeypatch)

    def setup(self, monkeypatch):
        raise NotImplementedError

    def fingerprint(self):
        """Anything that changes when the tracker or project is written to."""
        raise NotImplementedError

    def run(self, *args):
        self.capsys.readouterr()
        code = self.mts.main([str(a) for a in args])
        captured = self.capsys.readouterr()
        return Result(code, captured.out, captured.err)

    def ok(self, *args):
        result = self.run(*args)
        assert result.code == 0, result.err
        assert result.err == ""
        return result.json

    def body(self, text):
        path = self.root.parent / "body.md"
        path.write_text(text, encoding="utf-8")
        return path

    def create(self, title="An item", body="The spec.", parent=None):
        args = ["create", "--title", title, "--body-file", self.body(body)]
        if parent:
            args += ["--parent", parent]
        return self.ok(*args, "--execute")["item"]


class FilesHarness(Harness):
    unknown_id = "T-9999"

    def setup(self, monkeypatch):
        git(self.root, "init", "-q", "-b", "main")
        (self.root / ".made-to-spec.yml").write_text("tracker: files\n")

    def fingerprint(self):
        return snapshot(self.root)


class GitHubHarness(Harness):
    unknown_id = "#9999"

    def setup(self, monkeypatch):
        self.fake = FakeGitHub()
        monkeypatch.setattr(self.mts.subprocess, "run", self.fake.run)
        for name in ("bug", "mts:in-progress", "mts:in-review", "mts:blocked"):
            self.fake.add_label(name)
        (self.root / ".made-to-spec.yml").write_text("tracker: github\ngithub_repo: o/r\n")

    def fingerprint(self):
        return snapshot(self.root), copy.deepcopy(self.fake.issues), list(self.fake.writes)


class LinearHarness(Harness):
    unknown_id = "ABC-9999"

    def setup(self, monkeypatch):
        self.fake = FakeLinear()
        monkeypatch.setenv("LINEAR_API_KEY", "lin_test_key")
        monkeypatch.setattr(self.mts.urllib.request, "urlopen", self.fake.urlopen)
        monkeypatch.setattr(self.mts.time, "sleep", lambda seconds: None)
        (self.root / ".made-to-spec.yml").write_text("tracker: linear\nlinear_team: Widgets\n")

    def fingerprint(self):
        return snapshot(self.root), copy.deepcopy(self.fake.issues), list(self.fake.writes)


HARNESSES = {"files": FilesHarness, "github": GitHubHarness, "linear": LinearHarness}


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    return root


@pytest.fixture(params=sorted(HARNESSES))
def tracker(request, project, monkeypatch, capsys):
    return HARNESSES[request.param](project, monkeypatch, capsys)


@pytest.fixture
def files(project, monkeypatch, capsys):
    return FilesHarness(project, monkeypatch, capsys)


@pytest.fixture
def github(project, monkeypatch, capsys):
    return GitHubHarness(project, monkeypatch, capsys)


@pytest.fixture
def linear(project, monkeypatch, capsys):
    return LinearHarness(project, monkeypatch, capsys)
