#!/usr/bin/env python3
"""Read and change Made-to-spec items, whichever tracker the project uses.

Run from the project root. Reads print one JSON object. Writes print their
plan and change nothing unless --execute is given.

Exit codes: 0 success, 1 refused or failed, 2 bad usage.

Needs Python 3.9 or later and nothing outside the standard library.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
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


def write_atomic(path: Path, text: str) -> None:
    """Replace path in one step, keeping its permissions and line endings."""
    newline = "\n"
    if path.exists() and path.read_bytes().partition(b"\n")[0].endswith(b"\r"):
        newline = "\r\n"
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".mts-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline=newline) as out:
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
        "interview", "cold_read", "state_in_review", "state_blocked")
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
    if tracker == "files":
        FilesTracker(root, new).load()
        if old.get("tracker") == "files":
            before = FilesTracker(root, old)
            if before.name != FilesTracker(root, new).name and before.load():
                raise Refused(f"{before.name} has items in it. Move the files to "
                              f"{new['tracks_dir']} first, then change tracks_dir.")

    lines = [f"{CONFIG}: set {key} to {new[key]}" for key in KEYS
             if key in new and new[key] != old.get(key)]
    lines += [f"{CONFIG}: remove {key}" for key in KEYS if key in old and key not in new]

    def run():
        text = path.read_text(encoding="utf-8") if exists else ""
        write_atomic(path.resolve(), edit_config(text, old, new))

    return Plan(lines, run)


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

    def comments(self, item_id: str) -> list:
        parts = LOG_ENTRY.split(self.track(item_id).log)[1:]
        return [{"created": created, "body": body.strip("\n")}
                for created, body in zip(parts[::2], parts[1::2])]

    def list(self) -> list:
        tracks = self.load()
        return [self.item(track, tracks) for track in tracks.values()]

    # writing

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


# --- commands --------------------------------------------------------------

BACKENDS = {"files": FilesTracker}


def open_tracker(root: Path):
    config = read_config(root)
    backend = BACKENDS.get(config["tracker"])
    if not backend:
        raise Refused(f"tracker {config['tracker']} is not supported yet")
    return backend(root, config)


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

    tracker = open_tracker(root)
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
        item_id = plan.run() if plan.lines else args.id
        item = tracker.show(item_id)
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
    if not re.fullmatch(r"https?://[^\s/]+/\S+", value):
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

    init = add("init", f"write {CONFIG}", item=False)
    for key in KEYS:
        init.add_argument("--" + key.replace("_", "-"), choices=CHOICES.get(key))
    init.add_argument("--change-tracker", action="store_true",
                      help="allow a different tracker; items are not moved")

    show = add("show", "print one item", writes=False)
    show.add_argument("--comments", action="store_true", help="include its comments")

    listing = add("list", "print every item, without bodies", item=False, writes=False)
    listing.add_argument("--state", choices=STATES)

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
