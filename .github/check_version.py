"""Fail a pull request that changes what installs run without raising the version.

Usage: check_version.py BASE, where BASE is the target branch, such as
origin/main. Existing installs never pick up a change that keeps the version.
"""

import json
import re
import subprocess
import sys

# A trailing slash means everything under that folder.
RUNTIME = ("skills/", "scripts/mts.py", "docs/linear-mcp.md")


def git(*args):
    return subprocess.run(
        ["git", *args], check=True, stdout=subprocess.PIPE
    ).stdout.decode("utf-8")


def version(ref):
    """The version at ref. test_repo.py checks the other manifests match it."""
    try:
        value = json.loads(git("show", f"{ref}:plugin.json"))["version"]
        if not re.fullmatch(r"\d+\.\d+\.\d+", value):
            raise ValueError(f"not of the form 1.2.3: {value!r}")
    except (subprocess.CalledProcessError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"error: cannot read the version in plugin.json at {ref}: {error}")
    return value


def numbers(value):
    return [int(part) for part in value.split(".")]


def main(base):
    old, new = version(base), version("HEAD")
    # Three dots: only what this branch changed. --no-renames lists both names.
    names = git("diff", "--name-only", "--no-renames", "-z", f"{base}...HEAD").split("\0")
    changed = [
        name for name in names
        if any(name.startswith(p) if p.endswith("/") else name == p for p in RUNTIME)
    ]
    if changed and numbers(new) <= numbers(old):
        files = "".join(f"  {name}\n" for name in changed)
        sys.exit(
            f"error: these files changed but the version is not higher:\n{files}"
            f"The version is {old} on {base} and {new} in this pull request.\n"
            "Raise it in all three manifests: plugin.json, "
            ".claude-plugin/plugin.json and .claude-plugin/marketplace.json."
        )


if __name__ == "__main__":
    main(*sys.argv[1:])
