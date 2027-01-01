#!/usr/bin/env python3
"""Read and change Made-to-spec items, whichever tracker the project uses.

Run from the project root. Reads print one JSON object. Writes print their
plan and change nothing unless --execute is given.

Exit codes: 0 success, 1 refused or failed, 2 bad usage.

GitHub needs the gh command, signed in. Linear needs LINEAR_API_KEY.
Needs Python 3.9 or later and nothing outside the standard library.
"""

from __future__ import annotations

import argparse
import contextlib
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, NamedTuple, Optional

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None

STATES = ("backlog", "in-progress", "in-review", "blocked", "done", "cancelled")
FINISHED = ("done", "cancelled")


class Refused(Exception):
    """The request is valid but can't be carried out. Exit code 1."""


class BadUsage(Exception):
    """The command line is wrong. Exit code 2."""


class Plan(NamedTuple):
    """What a write would do. run() does it and returns the item's ID."""

    lines: list
    run: Callable[[], Optional[str]]


def line_ending(data: bytes) -> str:
    return "\r\n" if data.partition(b"\n")[0].endswith(b"\r") else "\n"


def write_atomic(path: Path, text: str) -> None:
    """Replace path in one step, keeping its permissions and line endings."""
    newline = line_ending(path.read_bytes()) if path.exists() else "\n"
    write_exact(path, text.replace("\n", newline))


def write_exact(path: Path, text: str) -> None:
    """Replace path in one step, with text exactly as given."""
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".mts-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as out:
            out.write(text)
        if path.exists():
            os.chmod(temp, path.stat().st_mode & 0o7777)
        else:
            umask = os.umask(0)
            os.umask(umask)
            os.chmod(temp, 0o666 & ~umask)
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


@contextlib.contextmanager
def one_writer(root: Path):
    """Make writers in the same project take turns, so none is lost."""
    if not fcntl:
        yield
        return
    folder = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX)
        yield
    finally:
        os.close(folder)  # also unlocks


# --- config ----------------------------------------------------------------

CONFIG = ".made-to-spec.yml"
TRACKERS = ("linear", "github", "files")
CHOICES = {
    "tracker": TRACKERS,
    "done_policy": ("explicit", "on-merge"),
    "interview": ("grilling", "superpowers", "agy-grill-me", "none"),
    "cold_read": ("superpowers", "egm", "manual", "none"),
}
# Keys that mean something to one tracker only.
OWNER = {
    "linear_team": "linear",
    "github_repo": "github",
    "tracks_dir": "files",
    "state_in_review": "linear",
    "state_blocked": "linear",
}
KEYS = ("tracker", "done_policy", "linear_team", "github_repo", "tracks_dir",
        "interview", "cold_read", "verify", "state_in_review", "state_blocked")
REQUIRED = {"linear": "linear_team", "github": "github_repo"}

CONFIG_LINE = re.compile(r"([a-z_]+):(?:[ \t]+(.*?))?([ \t]+#.*|[ \t]*)")


def parse_config(text: str) -> dict:
    """Read flat `key: value` lines. Raises ValueError on anything else."""
    values = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = CONFIG_LINE.fullmatch(line)
        if not match or not match[2]:
            raise ValueError(f"line {number} is not `key: value`")
        key = match[1]
        if key not in KEYS:
            raise ValueError(f"line {number}: unknown key '{key}'")
        if key in values:
            raise ValueError(f"line {number}: '{key}' is set twice")
        values[key] = match[2]
    return values


def check_config(values: dict) -> None:
    """Raise ValueError if the values don't make a usable config."""
    if "tracker" not in values:
        raise ValueError("'tracker' is missing")
    for key, value in values.items():
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError(f"'{key}' must be one of: {', '.join(CHOICES[key])}")
        if parse_value(value) != value:
            raise ValueError(f"'{key}' must be one line, with no ' #' in it")
    needed = REQUIRED.get(values["tracker"])
    if needed and needed not in values:
        raise ValueError(f"'{needed}' is required when tracker is {values['tracker']}")
    if "github_repo" in values and not re.fullmatch(r"[\w.-]+/[\w.-]+", values["github_repo"]):
        raise ValueError("'github_repo' must be owner/name")
    if values["tracker"] == "linear" and same_name(
            values.get("state_in_review", "In Review"), values.get("state_blocked", "Blocked")):
        raise ValueError("'state_in_review' and 'state_blocked' must be different states")
    if re.search(r"\s", values.get("verify", "")):
        raise ValueError("'verify' must be manual, none or one skill's name, with no spaces")
    if "tracks_dir" in values:
        parts = values["tracks_dir"].lower().replace("\\", "/").split("/")
        if (Path(values["tracks_dir"]).is_absolute() or ".." in parts or ".git" in parts
                or not Path(values["tracks_dir"]).parts):
            raise ValueError("'tracks_dir' must be a folder inside the project")


def parse_value(value: str) -> Optional[str]:
    """The value as it would read back from the file, or None if it wouldn't."""
    match = CONFIG_LINE.fullmatch(f"key: {value}")
    return match[2] if match and len(value.splitlines()) == 1 else None


def read_config(root: Path) -> dict:
    try:
        values = parse_config((root / CONFIG).read_text(encoding="utf-8"))
        check_config(values)
    except FileNotFoundError:
        raise Refused(f"no {CONFIG} in {root}. Run mts-setup, or run from the project root.")
    except ValueError as error:
        raise Refused(f"{CONFIG}: {error}")
    return values


def edit_config(text: str, old: dict, new: dict) -> str:
    """Change only the lines whose values changed, keeping comments."""
    lines = []
    for line in text.splitlines():
        match = CONFIG_LINE.fullmatch(line)
        key = match[1] if match else None
        if key in old and key not in new:
            continue
        if key in old and old[key] != new[key]:
            line = f"{key}: {new[key]}{match[3].rstrip()}"
        lines.append(line)
    lines += [f"{key}: {new[key]}" for key in KEYS if key in new and key not in old]
    return "\n".join(lines) + "\n"


# --- the rules in AGENTS.md ------------------------------------------------

RULES_START = "<!-- made-to-spec:start -->"
RULES_END = "<!-- made-to-spec:end -->"
RULES_BLOCK = f"""{RULES_START}
## Made-to-spec

Work here is tracked as items. An item is a Linear issue, a GitHub issue or a track
file, as set in `.made-to-spec.yml`.

1. The item is the spec. Read it before you write any code.
2. Do not write a second spec or plan file into the repo. If a skill normally does that (such as Superpowers brainstorming or writing-plans), put the result in the item instead.
3. Create the branch and PR yourself, with the item's ID in the branch name, commits and PR. Write `Refs <ID>`, never `Fixes` or `Closes`, so that the tracker does not close the item by itself.
4. If the spec turns out to be wrong or incomplete, stop and update the item with the user. Do not quietly build something else.
5. When the work is finished, run the `mts-close` skill. Never set an item to `done` yourself.
{RULES_END}
"""
IMPORT_LINE = "@AGENTS.md"
# Code blocks, code spans and comments. Claude Code ignores imports inside them.
# A block or comment that is never closed runs to the end, and sets "open".
NOT_TEXT = re.compile(
    r"^[ \t>]*(?:(?:[-*+]|[0-9]+[.)])[ \t]+)*(?P<fence>`{3,}(?![^\n]*`)|~{3,})[^\n]*"
    r"(?:\n(?:.*?\n)??[ \t>]*(?P=fence)[`~]*[ \t]*\r?$|(?P<open_code>.*\Z))"
    r"|(?<!`)(?P<ticks>`+)(?!`)(?:(?!\n[ \t\r]*\n).)+?(?<!`)(?P=ticks)(?!`)"
    r"|<!--(?:.*?-->|(?P<open_comment>.*\Z))", re.M | re.S)
IMPORT = re.compile(r"(?<![^\s(])@(?:\./)?AGENTS\.md(?![\w/-]|\.\w)")


def read_instructions(root: Path, name: str) -> str:
    """The file's exact text, or "" if there is none."""
    path = root / name
    try:
        target = path.resolve()
    except RuntimeError:  # Python 3.12 and earlier
        raise Refused(f"{name} is a link that leads back to itself")
    if root.resolve() not in target.parents:
        raise Refused(f"{name} is a link to a file outside the project, so it was left alone")
    if not path.exists():
        if path.is_symlink() and target != root.resolve() / "AGENTS.md":
            raise Refused(f"{name} is a link to a file that does not exist")
        return ""
    if not path.is_file():
        raise Refused(f"{name} is not a file")
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise Refused(f"{name} is not UTF-8 text")


def add_at_end(name: str, text: str, addition: str) -> str:
    for match in NOT_TEXT.finditer(text):
        if match["open_code"] is not None or match["open_comment"] is not None:
            raise Refused(f"{name} has a code block or comment that is never closed, so text "
                          "added at the end would be part of it. Close it, then try again.")
    newline = line_ending(text.encode("utf-8"))
    if text and not text.endswith("\n"):
        text += newline
    return text + (newline if text else "") + addition.replace("\n", newline)


def plan_rules(root: Path) -> Plan:
    """Install the rules in AGENTS.md, and have CLAUDE.md read that file."""
    agents, claude = root / "AGENTS.md", root / "CLAUDE.md"
    lines, writes = [], []

    text = read_instructions(root, "AGENTS.md")
    start, end = text.find(RULES_START), text.find(RULES_END)
    if start < 0 and end < 0:
        lines.append("AGENTS.md: add the Made-to-spec rules")
        writes.append((agents, add_at_end("AGENTS.md", text, RULES_BLOCK)))
    elif text.count(RULES_START) != 1 or text.count(RULES_END) != 1 or end < start:
        raise Refused(f"AGENTS.md has damaged markers. Leave one {RULES_START} and one "
                      f"{RULES_END} after it, or remove both, then try again.")
    else:
        end += len(RULES_END)
        block = RULES_BLOCK.rstrip("\n").replace("\n", line_ending(text.encode("utf-8")))
        if text[start:end] != block:
            lines.append("AGENTS.md: update the Made-to-spec rules")
            writes.append((agents, text[:start] + block + text[end:]))

    text = read_instructions(root, "CLAUDE.md")
    if claude.resolve() != agents.resolve() and not IMPORT.search(
            NOT_TEXT.sub("", text.lstrip("\ufeff"))):
        lines.append(f"CLAUDE.md: add the line {IMPORT_LINE}")
        writes.append((claude, add_at_end("CLAUDE.md", text, IMPORT_LINE + "\n")))

    def run():
        for path, new in writes:
            write_exact(path.resolve(), new)

    return Plan(lines, run)


def plan_init(root: Path, args: argparse.Namespace) -> Plan:
    given = {key: getattr(args, key) for key in KEYS if getattr(args, key) is not None}
    path = root / CONFIG
    exists = path.exists()
    old = read_config(root) if exists else {}
    if not exists and "tracker" not in given:
        raise BadUsage("--tracker is required the first time")

    new = {**({} if exists else {"done_policy": "explicit"}), **old, **given}
    tracker = new["tracker"]
    for key in given:
        if OWNER.get(key, tracker) != tracker:
            raise BadUsage(f"--{key.replace('_', '-')} does not apply to tracker {tracker}")
    if exists and tracker != old["tracker"]:
        if not args.change_tracker:
            raise Refused(
                f"this project already uses tracker {old['tracker']}. Its items will not be "
                f"moved. To switch to {tracker} anyway, add --change-tracker.")
        new = {key: value for key, value in new.items() if OWNER.get(key, tracker) == tracker}
    try:
        check_config(new)
    except ValueError as error:
        raise BadUsage(str(error))
    rules = plan_rules(root)
    setup = BACKENDS[tracker](root, new).plan_setup(old)

    lines = [f"{CONFIG}: set {key} to {new[key]}" for key in KEYS
             if key in new and new[key] != old.get(key)]
    lines += [f"{CONFIG}: remove {key}" for key in KEYS if key in old and key not in new]

    def run():
        if setup.lines:
            setup.run()
        if lines:
            text = path.read_text(encoding="utf-8") if exists else ""
            write_atomic(path.resolve(), edit_config(text, old, new))
        rules.run()

    return Plan(setup.lines + lines + rules.lines, run)


# --- files tracker ---------------------------------------------------------

TRACK_NAME = re.compile(r"([0-9]+)(?:-.*)?\.md")
LOG_HEADING = "## Log"
LOG_ENTRY = re.compile(r"^### (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)[ \t]*$", re.M)
LOG_START = re.compile(r"^## Log[ \t]*$", re.M)


class Track(NamedTuple):
    path: Path
    meta: dict
    body: str
    log: str


def format_id(number: int) -> str:
    return f"T-{number:04d}"


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slug(title: str) -> str:
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain)[:50].strip("-") or "item"


def parse_track(path: Path) -> Track:
    """Read one track file. Raises ValueError if it isn't a valid one."""
    text = path.read_text(encoding="utf-8")
    match = re.match(r"---[ \t]*\n(.*?\n)---[ \t]*(?:\n|\Z)", text, re.S)
    if not match:
        raise ValueError("no frontmatter between --- lines")
    meta = {}
    for line in match[1].splitlines():
        if not line.strip():
            continue
        key, colon, value = line.partition(":")
        key = key.strip()
        if not colon or not key:
            raise ValueError(f"frontmatter line is not `key: value`: {line}")
        if key in meta:
            raise ValueError(f"'{key}' is set twice")
        meta[key] = value.strip()
    for key in ("id", "title", "state"):
        if not meta.get(key):
            raise ValueError(f"'{key}' is missing")
    if meta["state"] not in STATES:
        raise ValueError(f"unknown state '{meta['state']}'")
    number = re.fullmatch(r"T-([0-9]+)", meta["id"])
    if not number or meta["id"] != format_id(int(number[1])):
        raise ValueError(f"'{meta['id']}' is not an ID like T-0001")
    rest = text[match.end():]
    log = LOG_START.search(rest)
    if log:
        entries = rest[log.end():].strip("\n")
        if LOG_ENTRY.split(entries)[0].strip():
            raise ValueError(f"text under '{LOG_HEADING}' comes before any dated entry. If that "
                             "heading is part of the spec, rename it")
        return Track(path, meta, rest[:log.start()].strip("\n"), entries)
    return Track(path, meta, rest.strip("\n"), "")


def format_track(track: Track) -> str:
    head = "".join(f"{key}: {value}".rstrip() + "\n" for key, value in track.meta.items())
    text = f"---\n{head}---\n\n{track.body}\n"
    if track.log:
        text += f"\n{LOG_HEADING}\n\n{track.log}\n"
    return text


def run_git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
        errors="replace", env={**os.environ, "LC_ALL": "C"})
    if result.returncode:
        raise Refused(f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout


class FilesTracker:
    """One Markdown file per item, in the project's own repo."""

    def __init__(self, root: Path, config: dict):
        self.root = root
        self.done = []  # each write is a single step, so never part done
        self.name = Path(config.get("tracks_dir", "docs/tracks")).as_posix()
        self.dir = root / self.name
        real_root = root.resolve()
        if real_root not in self.dir.resolve().parents:
            raise Refused(f"{self.name} leads outside the project")

    # reading

    def load(self) -> dict:
        """Every track by ID, in ID order. Refuses if any file is unusable."""
        found: dict = {}
        problems = []
        paths = sorted(self.dir.iterdir()) if self.dir.is_dir() else []
        for path in paths:
            name = TRACK_NAME.fullmatch(path.name)
            if not name or not path.is_file():
                continue
            try:
                track = parse_track(path)
            except (ValueError, OSError) as error:
                raise Refused(f"{self.rel(path)}: {error}")
            found.setdefault(track.meta["id"], []).append(track)
            if name[1] != track.meta["id"][2:]:
                problems.append(f"{self.rel(path)}: the number in the file name does not match "
                                f"its id, {track.meta['id']}")
        for item_id, tracks in found.items():
            if len(tracks) > 1:
                names = " and ".join(self.rel(track.path) for track in tracks)
                raise Refused(f"{item_id} is used by {names}. Give one of them a new number, "
                              "in its file name and its id.")
        if problems:
            raise Refused(problems[0])
        return {item_id: found[item_id][0]
                for item_id in sorted(found, key=lambda item_id: int(item_id[2:]))}

    def rel(self, path: Path) -> str:
        return f"{self.name}/{path.name}"

    def track(self, item_id: str) -> Track:
        try:
            return self.load()[item_id]
        except KeyError:
            raise Refused(f"no item {item_id} in {self.name}")

    def item(self, track: Track, tracks: dict) -> dict:
        item_id = track.meta["id"]
        return {
            "id": item_id,
            "title": track.meta["title"],
            "state": track.meta["state"],
            "parent": track.meta.get("parent") or None,
            "children": [{"id": child.meta["id"], "state": child.meta["state"]}
                         for child in tracks.values() if child.meta.get("parent") == item_id],
            "pr": track.meta.get("pr") or None,
            "url": self.rel(track.path),
            "body": track.body,
        }

    def show(self, item_id: str) -> dict:
        return self.item(self.track(item_id), self.load())

    @staticmethod
    def entries(track: Track) -> list:
        parts = LOG_ENTRY.split(track.log)[1:]
        return [{"created": created, "trusted": True, "body": body.strip("\n")}
                for created, body in zip(parts[::2], parts[1::2])]

    def comments(self, item_id: str) -> list:
        return self.entries(self.track(item_id))

    def check_comments(self) -> list:
        return [self.entries(track) for track in self.load().values()]

    def list(self) -> list:
        tracks = self.load()
        return [self.item(track, tracks) for track in tracks.values()]

    # writing

    def plan_setup(self, old: dict) -> Plan:
        """Check that init can use this folder. Nothing needs creating."""
        self.load()
        if old.get("tracker") == "files":
            before = FilesTracker(self.root, old)
            if before.name != self.name and before.load():
                raise Refused(f"{before.name} has items in it. Move the files to {self.name} "
                              "first, then change tracks_dir.")
        return Plan([], lambda: None)

    def next_number(self) -> int:
        """One more than any number in the working tree or on any known branch."""
        names = [path.name for path in self.dir.iterdir()] if self.dir.is_dir() else []
        if self.in_git():
            # git doesn't follow links, so look in the real folder too.
            real = self.dir.resolve().relative_to(self.root.resolve()).as_posix()
            commits = run_git(self.root, "for-each-ref", "--format=%(objectname)",
                              "refs/heads", "refs/remotes").split()
            for commit in sorted(set(commits)):
                listing = run_git(self.root, "ls-tree", "-z", "--name-only", commit,
                                  "--", f"{self.name}/", f"{real}/")
                names += [entry.rsplit("/", 1)[-1] for entry in listing.split("\0")]
        matches = (TRACK_NAME.fullmatch(name) for name in names)
        return max((int(match[1]) for match in matches if match), default=0) + 1

    def in_git(self) -> bool:
        try:
            run_git(self.root, "rev-parse", "--git-dir")
        except FileNotFoundError:
            return False
        except Refused as error:
            if "not a git repository" in str(error):
                return False
            raise
        return True

    def save(self, track: Track) -> str:
        track.meta["updated"] = now()
        write_atomic(track.path, format_track(track))
        return track.meta["id"]

    def plan_create(self, title: str, body: str, parent: Optional[str]) -> Plan:
        self.check_body(body)
        tracks = self.load()
        if parent and parent not in tracks:
            raise Refused(f"no item {parent} in {self.name}")
        item_id = format_id(self.next_number())
        path = self.dir / f"{item_id[2:]}-{slug(title)}.md"
        meta = {"id": item_id, "title": title, "state": "backlog"}
        if parent:
            meta["parent"] = parent
        meta["created"] = now()

        def run():
            self.dir.mkdir(parents=True, exist_ok=True)
            return self.save(Track(path, meta, body, ""))

        under = f" under {parent}" if parent else ""
        return Plan([f"create {self.rel(path)} as {item_id}{under}, in backlog"], run)

    def plan_update(self, item_id: str, body: str) -> Plan:
        self.check_body(body)
        track = self.track(item_id)
        lines = [] if body == track.body else [f"replace the spec in {self.rel(track.path)}"]
        return Plan(lines, lambda: self.save(track._replace(body=body)))

    def plan_comment(self, item_id: str, body: str) -> Plan:
        track = self.with_entry(self.track(item_id), body)
        return Plan([f"add a log entry to {self.rel(track.path)}"], lambda: self.save(track))

    def plan_move(self, item_id: str, state: str, pr: Optional[str], note: Optional[str]) -> Plan:
        track = self.track(item_id)
        name = self.rel(track.path)
        lines = []
        if state != track.meta["state"]:
            lines.append(f"{name}: change state from {track.meta['state']} to {state}")
        if pr and pr != track.meta.get("pr"):
            lines.append(f"{name}: set pr to {pr}")
        if note:
            lines.append(f"{name}: add a log entry: {note}")

        def run():
            track.meta["state"] = state
            if pr:
                track.meta["pr"] = pr
            return self.save(self.with_entry(track, note) if note else track)

        return Plan(lines, run)

    @staticmethod
    def check_body(body: str) -> None:
        if LOG_START.search(body):
            raise Refused(f"the spec can't have a '{LOG_HEADING}' heading; "
                          "that is where the log starts")

    @staticmethod
    def with_entry(track: Track, text: str) -> Track:
        if LOG_ENTRY.search(text):
            raise Refused("the comment has a line that looks like the start of a log entry")
        entry = f"### {now()}\n\n{text}"
        return track._replace(log=f"{track.log}\n\n{entry}" if track.log else entry)


# --- shared by GitHub and Linear -------------------------------------------

# Labels that stand in for states the tracker doesn't have.
LABELS = {
    "in-progress": "mts:in-progress",
    "in-review": "mts:in-review",
    "blocked": "mts:blocked",
}
LABEL_COLOR = {"in-progress": "1d76db", "in-review": "8250df", "blocked": "d93f0b"}

# What each write does, for saying how far a failed command got.
WRITES = {
    "CreateIssue": "created the issue",
    "UpdateIssue": "updated the issue",
    "AddComment": "added a comment",
    "AddLabels": "added a label",
    "RemoveLabels": "removed labels",
    "CloseIssue": "closed the issue",
    "ReopenIssue": "reopened the issue",
    "CreateLabel": "created a label",
}

# The PR is kept in a comment line. Linear may rewrite a bare URL as a link.
# Linear also swaps a bare GitHub PR link for a reference of its own, which only
# keeps "owner/repo#12", so that form is read too.
PR_LINE = re.compile(
    r"^mts-pr:[ \t]*(?:"
    r"(?:<pull-request [^>\n]*label=\"|\[)([\w.-]+/[\w.-]+)#([0-9]+)[\"\]]"
    r"|(?:\[[^\]\n]*\]\()?[<`]?(https?://[^\s<>()\[\]`]+))", re.M)


def label_state(names: list) -> Optional[str]:
    """The state shown by a set of label names, if any."""
    lowered = {name.lower() for name in names}
    for state in ("blocked", "in-review", "in-progress"):
        if LABELS[state] in lowered:
            return state
    return None


def all_pages(fetch: Callable[[Optional[str]], dict]) -> list:
    """Every node of a connection. fetch(cursor) returns one page of it."""
    nodes, cursor = [], None
    while True:
        page = fetch(cursor)
        nodes += [node for node in page["nodes"] if node]
        if not page["pageInfo"]["hasNextPage"]:
            return nodes
        cursor = page["pageInfo"]["endCursor"]


def latest_pr(comments: list) -> Optional[str]:
    """The PR in the newest comment that names one. Takes oldest first."""
    for comment in reversed(comments):
        found = PR_LINE.findall(comment["body"].replace("\r\n", "\n"))
        if found:
            repo, number, address = found[-1]
            return address or f"https://github.com/{repo}/pull/{number}"
    return None


def tidy(text: Optional[str]) -> str:
    return (text or "").replace("\r\n", "\n").strip("\n")


class RemoteTracker:
    """What is the same for GitHub and Linear, such as how plans are worded.

    Subclasses provide fetch, state_of, pr_of, trusted, add_comment, set_body,
    check_state and set_state.
    """

    pr_format = "mts-pr: {}"

    def comment(self, node: dict) -> dict:
        return {"created": node["createdAt"], "trusted": self.trusted(node),
                "body": tidy(node["body"])}

    def plan_update(self, item_id: str, body: str) -> Plan:
        issue = self.fetch(item_id)
        name = self.id_of(issue)
        same = body == tidy(self.body_of(issue))
        return Plan([] if same else [f"{name}: replace the spec"],
                    lambda: self.set_body(issue, body) or name)

    def plan_comment(self, item_id: str, body: str) -> Plan:
        issue = self.fetch(item_id)
        name = self.id_of(issue)
        return Plan([f"{name}: add a comment"], lambda: self.add_comment(issue, body) or name)

    def plan_move(self, item_id: str, state: str, pr: Optional[str], note: Optional[str]) -> Plan:
        issue = self.fetch(item_id)
        name, before = self.id_of(issue), self.state_of(issue)
        comments, lines = [], []
        if state != before:
            self.check_state(state)
            lines.append(f"{name}: change state from {before} to {state}")
        if pr and pr != self.pr_of(issue):
            lines.append(f"{name}: set pr to {pr}")
            comments.append(self.pr_format.format(pr))
        if note:
            lines.append(f"{name}: add a comment: {note}")
            comments.append(note)

        def run():
            # The state goes last, so a failure part way never leaves an item
            # marked done without its PR or reason.
            for comment in comments:
                self.add_comment(issue, comment)
            if state != before:
                self.set_state(issue, state)
            return name

        return Plan(lines, run)


# --- GitHub tracker --------------------------------------------------------

GITHUB_BRIEF = """
  number state stateReason
  repository { nameWithOwner }
  labels(first: %d) { nodes { id name } }
"""
GITHUB_ISSUE = (
    "id title body url" + GITHUB_BRIEF % 100
    + "parent {" + GITHUB_BRIEF % 1 + "}"
    + "subIssues(first: 100) { nodes {" + GITHUB_BRIEF % 20 + "} }"
    + """
  comments(last: 50) {
    nodes { body createdAt authorAssociation viewerDidAuthor }
    pageInfo { hasPreviousPage }
  }
""")
GITHUB_QUERIES = {
    "Repo": """query Repo($owner: String!, $name: String!, $after: String) {
      repository(owner: $owner, name: $name, followRenames: false) {
        id
        labels(first: 100, after: $after) {
          nodes { id name } pageInfo { hasNextPage endCursor }
        }
      }
    }""",
    "Issue": """query Issue($owner: String!, $name: String!, $number: Int!) {
      repository(owner: $owner, name: $name, followRenames: false) {
        issue(number: $number) {""" + GITHUB_ISSUE + """}
      }
    }""",
    "Issues": """query Issues($owner: String!, $name: String!, $after: String) {
      repository(owner: $owner, name: $name, followRenames: false) {
        issues(first: 40, after: $after, orderBy: {field: CREATED_AT, direction: ASC}) {
          nodes {""" + GITHUB_ISSUE + """} pageInfo { hasNextPage endCursor }
        }
      }
    }""",
    "Comments": """query Comments($id: ID!, $after: String) {
      node(id: $id) { ... on Issue {
        comments(first: 100, after: $after) {
          nodes { body createdAt authorAssociation viewerDidAuthor }
          pageInfo { hasNextPage endCursor }
        }
      } }
    }""",
    "CreateIssue": """mutation CreateIssue($input: CreateIssueInput!) {
      createIssue(input: $input) { issue { number } }
    }""",
    "UpdateIssue": """mutation UpdateIssue($id: ID!, $body: String!) {
      updateIssue(input: {id: $id, body: $body}) { clientMutationId }
    }""",
    "AddComment": """mutation AddComment($id: ID!, $body: String!) {
      addComment(input: {subjectId: $id, body: $body}) { clientMutationId }
    }""",
    "AddLabels": """mutation AddLabels($id: ID!, $labels: [ID!]!) {
      addLabelsToLabelable(input: {labelableId: $id, labelIds: $labels}) { clientMutationId }
    }""",
    "RemoveLabels": """mutation RemoveLabels($id: ID!, $labels: [ID!]!) {
      removeLabelsFromLabelable(input: {labelableId: $id, labelIds: $labels}) { clientMutationId }
    }""",
    "CloseIssue": """mutation CloseIssue($id: ID!, $reason: IssueClosedStateReason!) {
      closeIssue(input: {issueId: $id, stateReason: $reason}) { clientMutationId }
    }""",
    "ReopenIssue": """mutation ReopenIssue($id: ID!) {
      reopenIssue(input: {issueId: $id}) { clientMutationId }
    }""",
    "CreateLabel": """mutation CreateLabel($input: CreateLabelInput!) {
      createLabel(input: $input) { clientMutationId }
    }""",
}
GITHUB_CLOSED = {"done": "COMPLETED", "cancelled": "NOT_PLANNED"}
GITHUB_TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")


class GitHubTracker(RemoteTracker):
    """GitHub Issues, through the gh command."""

    def __init__(self, root: Path, config: dict):
        self.root = root
        self.repo = config["github_repo"]
        self.owner, self.name = self.repo.split("/")
        self.done = []

    def api(self, operation: str, **variables) -> dict:
        request = json.dumps({"query": GITHUB_QUERIES[operation], "variables": variables})
        try:
            result = subprocess.run(["gh", "api", "graphql", "--input", "-"], input=request,
                                    cwd=self.root, capture_output=True, text=True,
                                    encoding="utf-8")
        except FileNotFoundError:
            raise Refused("gh is not installed. See https://cli.github.com")
        try:
            answer = json.loads(result.stdout)
        except ValueError:
            answer = {}
        errors = answer.get("errors")
        if errors and errors[0].get("type") == "NOT_FOUND" and errors[0].get("path") == [
                "repository"]:
            raise Refused(f"can't find the GitHub repo {self.repo}. It may have been renamed, "
                          "or gh may have no access to it")
        if errors and errors[0].get("type") == "NOT_FOUND" and operation == "Issue":
            return {"repository": {"issue": None}}
        if errors or result.returncode or not answer.get("data"):
            detail = errors[0].get("message") if errors else result.stderr.strip()
            unsure = ("" if errors or operation not in WRITES else
                      ". The change may have been made; check before trying again.")
            raise Refused(f"GitHub request failed (gh): {detail or 'unexpected answer'}{unsure}")
        if operation in WRITES:
            self.done.append(WRITES[operation])
        return answer["data"]

    def in_repo(self, operation: str, **variables) -> dict:
        return self.api(operation, owner=self.owner, name=self.name, **variables)["repository"]

    # reading

    def fetch(self, item_id: str) -> dict:
        match = re.fullmatch(r"#?([1-9][0-9]{0,8})", item_id)
        issue = self.in_repo("Issue", number=int(match[1]))["issue"] if match else None
        if not issue:
            raise Refused(f"no item {item_id} in {self.repo}")
        return issue

    def id_of(self, issue: dict) -> str:
        repo = issue["repository"]["nameWithOwner"]
        return f"{'' if repo.lower() == self.repo.lower() else repo}#{issue['number']}"

    @staticmethod
    def body_of(issue: dict) -> str:
        return issue["body"]

    @staticmethod
    def state_of(issue: dict) -> str:
        if issue["state"] == "CLOSED":
            return "done" if issue["stateReason"] == "COMPLETED" else "cancelled"
        return label_state([label["name"] for label in issue["labels"]["nodes"]]) or "backlog"

    def all_comments(self, issue: dict) -> list:
        return all_pages(lambda cursor: self.api(
            "Comments", id=issue["id"], after=cursor)["node"]["comments"])

    @staticmethod
    def trusted(comment: dict) -> bool:
        """Anyone can comment on a public repo, so only believe people with access."""
        return comment["viewerDidAuthor"] or comment["authorAssociation"] in GITHUB_TRUSTED

    def pr_of(self, issue: dict) -> Optional[str]:
        recent = issue["comments"]
        pr = latest_pr([each for each in recent["nodes"] if self.trusted(each)])
        if not pr and recent["pageInfo"]["hasPreviousPage"]:
            pr = latest_pr([each for each in self.all_comments(issue) if self.trusted(each)])
        return pr

    def item(self, issue: dict) -> dict:
        return {
            "id": self.id_of(issue),
            "title": issue["title"],
            "state": self.state_of(issue),
            "parent": self.id_of(issue["parent"]) if issue["parent"] else None,
            "children": [{"id": self.id_of(child), "state": self.state_of(child)}
                         for child in issue["subIssues"]["nodes"] if child],
            "pr": self.pr_of(issue),
            "url": issue["url"],
            "body": tidy(issue["body"]),
        }

    def show(self, item_id: str) -> dict:
        return self.item(self.fetch(item_id))

    def comments(self, item_id: str) -> list:
        return [self.comment(each) for each in self.all_comments(self.fetch(item_id))]

    def check_comments(self) -> list:
        found = []
        for issue in all_pages(lambda cursor: self.in_repo("Issues", after=cursor)["issues"]):
            recent = issue["comments"]
            more = recent["pageInfo"]["hasPreviousPage"]
            found.append([self.comment(each) for each in
                          (self.all_comments(issue) if more else recent["nodes"])])
        return found

    def list(self) -> list:
        return [self.item(issue) for issue in all_pages(
            lambda cursor: self.in_repo("Issues", after=cursor)["issues"])]

    # writing

    def labels(self) -> dict:
        """The repo's labels: lower-case name to ID."""
        nodes = all_pages(lambda cursor: self.in_repo("Repo", after=cursor)["labels"])
        return {label["name"].lower(): label["id"] for label in nodes}

    def repo_id(self) -> str:
        return self.in_repo("Repo")["id"]

    def plan_setup(self, old: dict) -> Plan:
        existing = self.labels()
        missing = [state for state, label in LABELS.items() if label not in existing]

        def run():
            repo_id = self.repo_id()
            for state in missing:
                self.api("CreateLabel", input={
                    "repositoryId": repo_id, "name": LABELS[state], "color": LABEL_COLOR[state],
                    "description": f"Made-to-spec state: {state}"})

        return Plan([f"{self.repo}: create label {LABELS[state]}" for state in missing], run)

    def plan_create(self, title: str, body: str, parent: Optional[str]) -> Plan:
        above = self.fetch(parent) if parent else None
        new = {"repositoryId": self.repo_id(), "title": title, "body": body}
        if above:
            new["parentIssueId"] = above["id"]

        def run():
            return f"#{self.api('CreateIssue', input=new)['createIssue']['issue']['number']}"

        under = f" under {self.id_of(above)}" if above else ""
        return Plan([f"{self.repo}: create an issue{under}, in backlog"], run)

    def set_body(self, issue: dict, body: str) -> None:
        self.api("UpdateIssue", id=issue["id"], body=body)

    def add_comment(self, issue: dict, body: str) -> None:
        self.api("AddComment", id=issue["id"], body=body)

    def check_state(self, state: str) -> None:
        """Refuse early if the state's label doesn't exist. Remembers its ID."""
        if state in LABELS:
            self.label_id = self.labels().get(LABELS[state])
            if not self.label_id:
                raise Refused(f"{self.repo} has no label {LABELS[state]}. "
                              "Run mts.py init --execute to create it.")

    def set_state(self, issue: dict, state: str) -> None:
        wanted = LABELS.get(state)
        present = {label["name"].lower(): label["id"] for label in issue["labels"]["nodes"]}
        if wanted and wanted not in present:
            self.api("AddLabels", id=issue["id"], labels=[self.label_id])
        stale = [present[label] for label in LABELS.values()
                 if label in present and label != wanted]
        closed = issue["state"] == "CLOSED"
        # Labels don't count on a closed issue, so change them while it is closed.
        # Then a failure part way leaves the old state showing.
        if state in GITHUB_CLOSED:
            if closed:  # reopen first, so that its reason can change
                self.api("ReopenIssue", id=issue["id"])
            self.api("CloseIssue", id=issue["id"], reason=GITHUB_CLOSED[state])
        if stale:
            self.api("RemoveLabels", id=issue["id"], labels=stale)
        if closed and state not in GITHUB_CLOSED:
            self.api("ReopenIssue", id=issue["id"])


# --- Linear tracker --------------------------------------------------------

LINEAR_URL = "https://api.linear.app/graphql"
LINEAR_KEY = "LINEAR_API_KEY"
LINEAR_WAITS = (2, 4, 8)  # seconds between tries
LINEAR_ISSUE = """
  id identifier title url trashed
  team { id } state { id name type } parent { identifier }
  labels(first: 50) { nodes { id name } }
"""
LINEAR_QUERIES = {
    "Team": """query Team($name: String!) {
      teams(filter: {name: {eq: $name}}, first: 2) {
        nodes { id states(first: 250) { nodes { id name type position } } }
      }
    }""",
    "Issue": "query Issue($id: String!) { issue(id: $id) { description" + LINEAR_ISSUE + "} }",
    "Issues": """query Issues($filter: IssueFilter!, $after: String) {
      issues(filter: $filter, first: 50, after: $after, includeArchived: true) {
        nodes {""" + LINEAR_ISSUE + """} pageInfo { hasNextPage endCursor }
      }
    }""",
    "Comments": """query Comments($filter: CommentFilter!, $after: String) {
      comments(filter: $filter, first: 100, after: $after, includeArchived: true) {
        nodes { body createdAt externalUser { id } issue { identifier } }
        pageInfo { hasNextPage endCursor }
      }
    }""",
    "Labels": """query Labels($start: String!, $after: String) {
      issueLabels(filter: {name: {startsWithIgnoreCase: $start}}, first: 100, after: $after) {
        nodes { id name team { id } } pageInfo { hasNextPage endCursor }
      }
    }""",
    "CreateIssue": """mutation CreateIssue($input: IssueCreateInput!) {
      issueCreate(input: $input) { success issue { identifier } }
    }""",
    "UpdateIssue": """mutation UpdateIssue($id: String!, $input: IssueUpdateInput!) {
      issueUpdate(id: $id, input: $input) { success }
    }""",
    "AddComment": """mutation AddComment($input: CommentCreateInput!) {
      commentCreate(input: $input) { success }
    }""",
    "CreateLabel": """mutation CreateLabel($input: IssueLabelCreateInput!) {
      issueLabelCreate(input: $input) { success }
    }""",
}
LINEAR_TYPES = {
    "triage": "backlog", "backlog": "backlog", "unstarted": "backlog",
    "started": "in-progress", "completed": "done",
    "canceled": "cancelled", "duplicate": "cancelled",
}
# For each state: the name to prefer, and the types that will do instead.
LINEAR_TARGETS = {
    "backlog": ("Backlog", ("backlog", "unstarted")),
    "in-progress": ("In Progress", ("started",)),
    "done": ("Done", ("completed",)),
    "cancelled": ("Canceled", ("canceled",)),
}


def same_name(one: str, other: str) -> bool:
    return one.strip().lower() == other.strip().lower()


class LinearTracker(RemoteTracker):
    """Linear, through its API and a personal API key."""

    pr_format = "mts-pr: `{}`"  # as code, so that Linear leaves the address alone

    def __init__(self, root: Path, config: dict):
        self.team_name = config["linear_team"]
        self.config = config
        self.names = {"in-review": config.get("state_in_review", "In Review"),
                      "blocked": config.get("state_blocked", "Blocked")}
        self._team = None
        self.done = []

    def api(self, operation: str, **variables) -> dict:
        key = os.environ.get(LINEAR_KEY, "").strip()
        if not key:
            raise Refused(f"{LINEAR_KEY} is not set. Set it, or use the Linear MCP instead.")
        if not re.fullmatch(r"[!-~]+", key):
            raise Refused(f"{LINEAR_KEY} has characters that can't be in a key")
        query = LINEAR_QUERIES[operation]
        writing = query.startswith("mutation")
        request = urllib.request.Request(
            LINEAR_URL, method="POST",
            data=json.dumps({"query": query, "variables": variables}).encode(),
            headers={"Authorization": key, "Content-Type": "application/json"})
        for wait in (*LINEAR_WAITS, None):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    answer = json.loads(response.read())
                break
            except urllib.error.HTTPError as error:
                problem, code = f"HTTP {error.code}", error.code
                try:
                    answer = json.loads(error.read())
                except (ValueError, OSError, http.client.HTTPException):
                    answer = {}
                if code != 429 and code < 500:
                    break
            except (OSError, http.client.HTTPException, ValueError) as error:
                problem, code = str(error) or type(error).__name__, 0
            if writing and code != 429:
                # Trying again could make a duplicate.
                raise Refused(f"Linear request failed: {problem}. The change may have been made; "
                              "check before trying again.")
            if wait is None:
                raise Refused(f"Linear request failed after several tries: {problem}")
            time.sleep(wait)
        errors = answer.get("errors")
        if errors and operation == "Issue" and "not found" in errors[0].get("message", "").lower():
            return {"issue": None}
        if errors or not answer.get("data"):
            detail = errors[0].get("message") if errors else "unexpected answer"
            raise Refused(f"Linear request failed: {detail}")
        if writing:
            if not all(result["success"] for result in answer["data"].values()):
                raise Refused("Linear did not accept the change")
            self.done.append(WRITES[operation])
        return answer["data"]

    # reading

    @property
    def team(self) -> dict:
        if not self._team:
            teams = self.api("Team", name=self.team_name)["teams"]["nodes"]
            if not teams:
                raise Refused(f"no Linear team named {self.team_name}")
            if len(teams) > 1:
                raise Refused(f"more than one Linear team is named {self.team_name}")
            self._team = teams[0]
        return self._team

    def fetch(self, item_id: str) -> dict:
        issue = None
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9]*-[0-9]+", item_id):
            issue = self.api("Issue", id=item_id.upper())["issue"]
        if not issue or issue["trashed"] or issue["team"]["id"] != self.team["id"]:
            raise Refused(f"no item {item_id} in Linear team {self.team_name}")
        return issue

    @staticmethod
    def id_of(issue: dict) -> str:
        return issue["identifier"]

    @staticmethod
    def body_of(issue: dict) -> str:
        return issue["description"]

    def state_of(self, issue: dict) -> str:
        for state, name in self.names.items():
            if same_name(issue["state"]["name"], name):
                return state
        state = LINEAR_TYPES.get(issue["state"]["type"], "backlog")
        if state == "in-progress":
            # A label only counts for a state the team doesn't have.
            shown = label_state([label["name"] for label in issue["labels"]["nodes"]
                                 if any(same_name(label["name"], LABELS[each])
                                        for each in self.names if not self.own_state(each))])
            return shown or state
        return state

    def issues(self, where: dict) -> list:
        found = all_pages(lambda cursor: self.api("Issues", filter=where, after=cursor)["issues"])
        return sorted((issue for issue in found if not issue["trashed"]),
                      key=lambda issue: (issue["identifier"].split("-")[0],
                                         int(issue["identifier"].split("-")[1])))

    def comment_nodes(self, where: dict) -> list:
        """Comments that match, oldest first."""
        found = all_pages(
            lambda cursor: self.api("Comments", filter=where, after=cursor)["comments"])
        return sorted(found, key=lambda comment: comment["createdAt"])

    @staticmethod
    def trusted(comment: dict) -> bool:
        """Comments can be synced in from outside, such as from a public GitHub issue."""
        return not comment["externalUser"]

    def pr_of(self, issue: dict) -> Optional[str]:
        return latest_pr([comment for comment in self.comment_nodes(
            {"issue": {"id": {"eq": issue["id"]}}, "body": {"contains": "mts-pr:"}})
            if self.trusted(comment)])

    def item(self, issue: dict, children: list, pr: Optional[str]) -> dict:
        return {
            "id": issue["identifier"],
            "title": issue["title"],
            "state": self.state_of(issue),
            "parent": issue["parent"]["identifier"] if issue["parent"] else None,
            "children": [{"id": child["identifier"], "state": self.state_of(child)}
                         for child in children],
            "pr": pr,
            "url": issue["url"],
            "body": tidy(issue.get("description")),
        }

    def show(self, item_id: str) -> dict:
        issue = self.fetch(item_id)
        children = self.issues({"parent": {"id": {"eq": issue["id"]}}})
        return self.item(issue, children, self.pr_of(issue))

    def comments(self, item_id: str) -> list:
        return [self.comment(each) for each in self.comment_nodes(
            {"issue": {"id": {"eq": self.fetch(item_id)["id"]}}})]

    def check_comments(self) -> list:
        ours = {"team": {"id": {"eq": self.team["id"]}}}
        found = {issue["identifier"]: [] for issue in self.issues(ours)}
        for each in self.comment_nodes({"issue": ours, "body": {"contains": "mts-checked:"}}):
            if each["issue"]["identifier"] in found:  # not one that was deleted
                found[each["issue"]["identifier"]].append(self.comment(each))
        return list(found.values())

    def list(self) -> list:
        ours = {"team": {"id": {"eq": self.team["id"]}}}
        children, comments = {}, {}
        for child in self.issues({"parent": ours}):
            children.setdefault(child["parent"]["identifier"], []).append(child)
        for comment in self.comment_nodes({"issue": ours, "body": {"contains": "mts-pr:"}}):
            if self.trusted(comment):
                comments.setdefault(comment["issue"]["identifier"], []).append(comment)
        return [self.item(issue, children.get(issue["identifier"], []),
                          latest_pr(comments.get(issue["identifier"], [])))
                for issue in self.issues(ours)]

    # writing

    def own_state(self, state: str) -> Optional[dict]:
        return next((each for each in self.team["states"]["nodes"]
                     if same_name(each["name"], self.names[state])), None)

    def named_state(self, state: str) -> Optional[dict]:
        """The team's own In Review or Blocked state, or None to use a label."""
        found = self.own_state(state)
        if found:
            return found
        key = f"state_{state.replace('-', '_')}"
        if key in self.config:
            raise Refused(f"{CONFIG}: {key} is '{self.config[key]}', but team {self.team_name} "
                          "has no state with that name")
        return None

    def target_state(self, state: str) -> dict:
        """The Linear state to use for one of LINEAR_TARGETS."""
        name, kinds = LINEAR_TARGETS[state]
        ordered = sorted(self.team["states"]["nodes"], key=lambda each: each["position"])
        usable = [each for kind in kinds for each in ordered if each["type"] == kind
                  and not any(same_name(each["name"], taken) for taken in self.names.values())]
        for each in usable:
            if same_name(each["name"], name):
                return each
        if not usable:
            raise Refused(f"Linear team {self.team_name} has no state to use for {state}")
        return usable[0]

    def team_labels(self) -> dict:
        """The mts labels this team can use: state to label ID."""
        names = {label: state for state, label in LABELS.items()}
        found = {}
        nodes = all_pages(lambda cursor: self.api(
            "Labels", start="mts:", after=cursor)["issueLabels"])
        for label in nodes:
            state = names.get(label["name"].lower())
            if state and (not label["team"] or label["team"]["id"] == self.team["id"]):
                found[state] = label["id"]
        return found

    def plan_setup(self, old: dict) -> Plan:
        if not os.environ.get(LINEAR_KEY, "").strip():
            print(f"note: {LINEAR_KEY} is not set, so Linear was not checked and no labels "
                  "were created", file=sys.stderr)
            return Plan([], lambda: None)
        needed = [state for state in self.names if not self.named_state(state)]
        existing = self.team_labels() if needed else {}
        missing = [state for state in needed if state not in existing]

        def run():
            for state in missing:
                self.api("CreateLabel", input={
                    "name": LABELS[state], "teamId": self.team["id"],
                    "color": f"#{LABEL_COLOR[state]}",
                    "description": f"Made-to-spec state: {state}"})

        return Plan([f"{self.team_name}: create label {LABELS[state]}" for state in missing], run)

    def plan_create(self, title: str, body: str, parent: Optional[str]) -> Plan:
        above = self.fetch(parent) if parent else None
        new = {"teamId": self.team["id"], "title": title, "description": body,
               "stateId": self.target_state("backlog")["id"]}
        if above:
            new["parentId"] = above["id"]

        def run():
            return self.api("CreateIssue", input=new)["issueCreate"]["issue"]["identifier"]

        under = f" under {above['identifier']}" if above else ""
        return Plan([f"{self.team_name}: create an issue{under}, in backlog"], run)

    def set_body(self, issue: dict, body: str) -> None:
        self.api("UpdateIssue", id=issue["id"], input={"description": body})

    def add_comment(self, issue: dict, body: str) -> None:
        self.api("AddComment", input={"issueId": issue["id"], "body": body})

    def check_state(self, state: str) -> None:
        """Refuse early if the state can't be set. Remembers how to set it."""
        self.label_id = None
        self.target = self.named_state(state) if state in self.names else self.target_state(state)
        if not self.target:
            self.target = self.target_state("in-progress")
            self.label_id = self.team_labels().get(state)
            if not self.label_id:
                raise Refused(f"team {self.team_name} has no {self.names[state]} state and no "
                              f"label {LABELS[state]}. Run mts.py init --execute to create it.")

    def set_state(self, issue: dict, state: str) -> None:
        present = {label["id"] for label in issue["labels"]["nodes"]
                   if label["name"].lower() in LABELS.values()}
        change = {"stateId": self.target["id"]}
        if self.label_id and self.label_id not in present:
            change["addedLabelIds"] = [self.label_id]
        if present - {self.label_id}:
            change["removedLabelIds"] = sorted(present - {self.label_id})
        self.api("UpdateIssue", id=issue["id"], input=change)


# --- stats -----------------------------------------------------------------

CHECKED_LINE = re.compile(r"^mts-checked:", re.M)
# What can come before a block inside a quote or a list.
INSIDE = r"[ \t>]*(?:(?:[-*+]|[0-9]+[.)])[ \t]+[ \t>]*)*"
FENCE = re.compile(rf"({INSIDE})(`{{3,}}(?![^\n]*`)|~{{3,}})[ \t]*(.*)")
# HTML that runs to a closing mark of its own, and HTML that runs to a blank line.
RAW_HTML = re.compile(rf"^{INSIDE}<(?:[!?]|(?:pre|script|style|textarea)\b)", re.M | re.I)
HTML_START = re.compile(rf"{INSIDE}</?[a-z][a-z0-9-]*(?:[\s/>]|$)", re.I)
HTML_TABLE = re.compile(r"<t(?:able|r|h|d)\b", re.I)
CODE_SPAN = re.compile(r"(?<![`\\])(`+)(?!`).+?(?<!`)\1(?!`)", re.S)
# A line that starts another block, or may be code.
APART = re.compile(r" {4}| {0,3}(?:\t|>|(?:[-*+]|[0-9]+[.)])[ \t])")
TABLE_RULE = re.compile(r"[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*")
RESULT = re.compile(r"[*_`\s]*(met|not\s+met|not\s+verifiable)(?![^\W_])", re.I)


def is_blank(line: str) -> bool:
    """Blank as Markdown sees it. To Python, a no-break space is blank too."""
    return not line.strip(" \t")


def cells(line: str) -> list:
    """The cells of one table row. A bar written as \\| is part of a cell."""
    line = re.sub(r"(?<!\\)\|$", "", line.strip(" \t"))
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", line[line.startswith("|"):])]


def is_rule(line: str) -> bool:
    """Whether this could be the line under a table's header, also in a quote."""
    line = re.sub(r"\s", " ", line).lstrip(" >")
    return bool(TABLE_RULE.fullmatch(line)) and ("|" in line or ":" in line)


def has_html_table(lines: list) -> bool:
    """Whether there is an HTML table that is not inside a code span."""
    # A span can run on to the next line, so take each line alone and then all
    # of a paragraph. It counts if either way shows it.
    blocks = lines + re.split(r"\n[ \t]*\n", "\n".join(lines))
    return any(HTML_TABLE.search(CODE_SPAN.sub("", block)) for block in blocks)


def outside_fences(text: str) -> Optional[list]:
    """The lines of text, with each line of a fenced code block left blank.

    None if a table would be left out and it is not certain that it is code. Where
    a block ends is only certain when its fences start at the margin and are not
    right under HTML, where backticks are plain text.
    """
    lines, hidden = [], []
    fence, certain, html = "", True, False
    for line in text.split("\n"):
        mark = FENCE.fullmatch(line)
        html = not is_blank(line) and (html or not fence and bool(HTML_START.match(line)))
        if html and (is_rule(line) or HTML_TABLE.search(line)):
            return None
        certain = certain and not (mark and (mark[1] or html))
        if fence or mark:
            hidden.append(line)
            lines.append("")
        else:
            lines.append(line)
        if mark and not fence:
            fence = mark[2]
        elif mark and mark[2].startswith(fence) and not mark[3]:
            fence = ""
    if (fence or not certain) and (
            HTML_TABLE.search(text) or any(is_rule(line) for line in hidden)):
        return None
    return lines


def read_results(body: str) -> Optional[list]:
    """The result of each row in a check comment, or None if any is unclear.

    Nothing is guessed: a row that is skipped could be one that was not met. So
    tables in quotes, lists, indented text or raw HTML are not clear.
    """
    lines = outside_fences(CHECKED_LINE.sub(r"\n\g<0>", body))  # that line ends a table
    if lines is None or RAW_HTML.search("\n".join(lines)) or has_html_table(lines):
        return None
    results = []
    place = 0
    while place < len(lines):
        line = lines[place]
        rule = lines[place + 1] if place + 1 < len(lines) else ""
        head = cells(line)
        if not ("|" in line and "|" in rule and TABLE_RULE.fullmatch(rule)
                and len(cells(rule)) == len(head)):
            if is_rule(line) or line.lstrip(" \t>").startswith("|"):
                return None  # part of a table that can't be read for certain
            place += 1
            continue
        start = place + 2
        place = start
        while place < len(lines) and not is_blank(lines[place]):
            place += 1
        if any(APART.match(each) for each in lines[start - 2:place]) or any(
                is_rule(each) for each in lines[start:place]):
            return None  # another block or table starts before this one ends
        names = [re.sub(r"^[\W_]+|[\W_]+$", "", cell).lower() for cell in head]
        if "result" not in names:
            continue
        column = names.index("result")
        if start == place:
            return None
        for line in lines[start:place]:
            row = cells(line)
            # With a cell too many or too few, the result may be in another column.
            found = RESULT.match(row[column]) if len(row) == len(head) else None
            if not found:
                return None
            results.append("_".join(found[1].lower().split()))
    return results or None


def moment(value: str) -> datetime:
    """A time as the trackers write it. Raises ValueError on anything else."""
    time = datetime.fromisoformat(re.sub(r"[Zz]$", "+00:00", value))
    return time if time.tzinfo else time.replace(tzinfo=timezone.utc)


def count_checks(items: list) -> dict:
    """Count the check comments. Takes one list of comments for each item."""
    rows = {"met": 0, "not_met": 0, "not_verifiable": 0}
    total = {"items_checked": 0, "first_check_passed": 0, "checks": 0, "rows": rows,
             "unreadable": 0}
    for comments in items:
        # A carriage return ends a line in Markdown, also without a line feed.
        comments = [{**each, "body": re.sub(r"\r\n?", "\n", each["body"])} for each in comments]
        checks = sorted((each for each in comments
                         if each["trusted"] and CHECKED_LINE.search(each["body"])),
                        key=lambda each: moment(each["created"]))
        if not checks:
            continue
        results = [read_results(each["body"]) for each in checks]
        total["items_checked"] += 1
        total["checks"] += len(results)
        total["unreadable"] += results.count(None)
        if results[0] and "not_met" not in results[0]:
            total["first_check_passed"] += 1
        for result in results[-1] or []:
            rows[result] += 1
    return total


def read_items(name: str) -> list:
    """The comments of each item in a file, in the form show --comments prints."""
    try:
        items = json.loads(read_body(name))
    except ValueError as error:
        raise Refused(f"{name} is not JSON: {error}")
    if not isinstance(items, list):
        raise Refused(f"{name} must hold a JSON list of items")
    found = []
    for number, item in enumerate(items, 1):
        comments = item.get("comments") if isinstance(item, dict) else None
        if not isinstance(comments, list):
            raise Refused(f"{name}: item {number} has no list of comments")
        for each in comments:
            try:
                moment(each["created"])
                usable = isinstance(each["trusted"], bool) and isinstance(each["body"], str)
            except (KeyError, TypeError, ValueError):
                usable = False
            if not usable:
                raise Refused(f"{name}: item {number} has a comment without a usable created, "
                              "trusted and body")
        found.append([{**each, "body": tidy(each["body"])} for each in comments])
    return found


# --- commands --------------------------------------------------------------

BACKENDS = {"files": FilesTracker, "github": GitHubTracker, "linear": LinearTracker}


def open_tracker(root: Path):
    config = read_config(root)
    return BACKENDS[config["tracker"]](root, config)


def read_body(name: str) -> str:
    try:
        text = Path(name).read_text(encoding="utf-8")
    except (OSError, ValueError) as error:
        raise Refused(f"can't read {name}: {error}")
    if not text.strip():
        raise Refused(f"{name} is empty")
    return text.strip("\n")


def check_move(args: argparse.Namespace, item: dict) -> None:
    """The rules for done, the same on every tracker."""
    if args.state != "done":
        return
    still_open = [f"{child['id']} ({child['state']})" for child in item["children"]
                  if child["state"] not in FINISHED]
    if still_open:
        raise Refused(f"{item['id']} has unfinished children: {', '.join(still_open)}")
    if not (args.pr or item["pr"] or args.no_pr):
        raise Refused(f"{item['id']} has no PR. Give --pr URL, or --no-pr REASON.")


def plan_write(tracker, args: argparse.Namespace) -> Plan:
    if args.command == "create":
        return tracker.plan_create(args.title, read_body(args.body_file), args.parent)
    if args.command == "update":
        return tracker.plan_update(args.id, read_body(args.body_file))
    if args.command == "comment":
        return tracker.plan_comment(args.id, read_body(args.body_file))
    check_move(args, tracker.show(args.id))
    note = f"Done without a PR: {args.no_pr}" if args.no_pr else None
    return tracker.plan_move(args.id, args.state, args.pr, note)


def run_command(args: argparse.Namespace, root: Path) -> dict:
    if getattr(args, "execute", False):
        with one_writer(root):
            return dispatch(args, root)
    return dispatch(args, root)


def dispatch(args: argparse.Namespace, root: Path) -> dict:
    if args.command == "init":
        plan = plan_init(root, args)
        if args.execute and plan.lines:
            plan.run()
        return {"executed": args.execute, "plan": plan.lines, "item": None}

    if args.command == "stats" and args.items is not None:
        return count_checks(read_items(args.items))

    tracker = open_tracker(root)
    if args.command == "stats":
        return count_checks(tracker.check_comments())
    if args.command == "show":
        item = tracker.show(args.id)
        if args.comments:
            item["comments"] = tracker.comments(args.id)
        return item
    if args.command == "list":
        items = [item for item in tracker.list() if args.state in (None, item["state"])]
        for item in items:
            del item["body"]
        return {"items": items}

    plan = plan_write(tracker, args)
    item = None
    if args.execute:
        try:
            item_id = plan.run() if plan.lines else args.id
        except Refused as error:
            if tracker.done:
                raise Refused(f"{error}. Already done: {', '.join(tracker.done)}")
            raise
        try:
            item = tracker.show(item_id)
        except Refused as error:
            raise Refused(f"the change to {item_id} was made, but reading it back failed: {error}")
    return {"executed": args.execute, "plan": plan.lines, "item": item}


# --- command line ----------------------------------------------------------

class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise BadUsage(f"{message} (see {self.prog} --help)")


def one_line(value: str) -> str:
    value = value.strip()
    if len(value.splitlines()) != 1:
        raise argparse.ArgumentTypeError("must be one line of text")
    return value


def web_address(value: str) -> str:
    if not re.fullmatch(r"https?://[^\s/<>()\[\]`]+/[^\s<>()\[\]`]+", value):
        raise argparse.ArgumentTypeError("must be a full web address")
    return value


def build_parser() -> Parser:
    parser = Parser(prog="mts.py", description=__doc__,
                    formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name, summary, item=True, writes=True):
        command = commands.add_parser(name, help=summary, description=summary, allow_abbrev=False)
        if item:
            command.add_argument("id", metavar="ID")
        if writes:
            command.add_argument("--execute", action="store_true",
                                 help="make the change; without this, only show the plan")
        return command

    init = add("init", "set up the project: config, labels and rules", item=False)
    for key in KEYS:
        init.add_argument("--" + key.replace("_", "-"), choices=CHOICES.get(key))
    init.add_argument("--change-tracker", action="store_true",
                      help="allow a different tracker; items are not moved")

    show = add("show", "print one item", writes=False)
    show.add_argument("--comments", action="store_true", help="include its comments")

    listing = add("list", "print every item, without bodies", item=False, writes=False)
    listing.add_argument("--state", choices=STATES)

    stats = add("stats", "count the checks that mts-close recorded", item=False, writes=False)
    stats.add_argument("--items", metavar="FILE",
                       help="count from a JSON list of items, each as show --comments prints it, "
                            "in place of the tracker")

    create = add("create", "add an item, in backlog", item=False)
    create.add_argument("--title", required=True, type=one_line)
    create.add_argument("--body-file", required=True, metavar="FILE")
    create.add_argument("--parent", metavar="ID")

    update = add("update", "replace an item's spec, keeping its comments")
    update.add_argument("--body-file", required=True, metavar="FILE")

    comment = add("comment", "add a comment to an item")
    comment.add_argument("--body-file", required=True, metavar="FILE")

    move = add("move", "change an item's state")
    move.add_argument("--state", required=True, choices=STATES)
    link = move.add_mutually_exclusive_group()
    link.add_argument("--pr", type=web_address, metavar="URL", help="store the item's PR")
    link.add_argument("--no-pr", type=one_line, metavar="REASON",
                      help="why it is done without a PR; only with --state done")
    return parser


def main(argv: Optional[list] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        if any("\udc80" <= char <= "\udcff" for arg in argv for char in arg):
            raise BadUsage("arguments must be valid UTF-8 text")
        args = build_parser().parse_args(argv)
        if args.command == "move" and args.no_pr and args.state != "done":
            raise BadUsage("--no-pr only goes with --state done")
        result = run_command(args, Path.cwd())
    except SystemExit as stop:  # --help
        return int(stop.code or 0)
    except BadUsage as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (Refused, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
