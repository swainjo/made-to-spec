"""Checks on the plugin itself: skill size (D7) and matching versions."""

import json
import re

import pytest

from conftest import ROOT

LIMIT = 24_000


def body_size(text):
    """Bytes after the frontmatter, which is what Antigravity preloads."""
    match = re.match(r"---\r?\n.*?\r?\n---\r?\n", text, re.S)
    return len(text[match.end() if match else 0:].encode("utf-8"))


def test_body_size():
    assert body_size("---\nname: x\n---\nabc") == 3
    assert body_size("é") == 2


@pytest.mark.parametrize("path", sorted(ROOT.glob("skills/*/SKILL.md")), ids=lambda p: p.parent.name)
def test_skill_fits_the_limit(path):
    size = body_size(path.read_bytes().decode("utf-8"))
    assert size <= LIMIT, f"{path.relative_to(ROOT)} body is {size} bytes, limit {LIMIT}"


def test_versions_match():
    agy = json.loads((ROOT / "plugin.json").read_text())
    claude = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    entry, = market["plugins"]
    assert agy["name"] == claude["name"] == entry["name"] == "made-to-spec"
    assert agy["version"] == claude["version"] == entry["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", agy["version"])
