"""What the skill text must say."""

import re

import pytest

from conftest import ROOT

SKILLS = sorted(ROOT.glob("skills/*/SKILL.md"))


def flat(path):
    return re.sub(r"\s+", " ", (ROOT / path).read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_every_skill(path):
    text = path.read_text(encoding="utf-8")
    name, description = re.match(r"---\nname: (\S+)\ndescription: (.+)\n---\n", text).groups()
    assert name == path.parent.name and name.startswith("mts-")
    assert description.startswith("Use when") and len(description) < 500
    # Paths are given from the skill's own folder, and must exist.
    paths = re.findall(r"`(\.\./\.\./[^`\s]+)`", text)
    assert "../../scripts/mts.py" in paths
    for link in paths:
        assert (path.parent / link).exists(), link


@pytest.fixture(scope="module")
def setup():
    return flat("skills/mts-setup/SKILL.md")


def test_setup_offers_the_documents_one_at_a_time(setup):
    for name in ("docs/product.md", "ARCHITECTURE.md", "docs/adr/", "CONTRIBUTING.md",
                 "docs/quality.md"):
        assert f"`{name}`" in setup
    assert "one at a time" in setup
    assert "Never overwrite" in setup
    # Look for existing ones before offering, not after.
    assert setup.index("Look for documents that already do the job") < setup.index("Offer them")


def test_setup_leaves_its_files_uncommitted_and_listed(setup):
    assert "Do not commit." in setup and "then commit" not in setup
    assert "List every file" in setup


@pytest.mark.parametrize("command", [
    "claude plugin install mattpocock-skills@claude-plugins-official",
    "npx skills@latest add mattpocock/skills --skill grilling -a antigravity -g",
    "claude plugin install superpowers@claude-plugins-official",
    "agy plugin install https://github.com/obra/superpowers",
    "claude plugin marketplace add google/elephant-goldfish-model",
    "claude plugin install egm@egm",
    "agy plugin install https://github.com/google/elephant-goldfish-model",
])
def test_setup_gives_the_install_commands(setup, command):
    assert command in setup


def test_setup_asks_before_it_changes_or_installs(setup):
    assert "only after the user confirms" in setup  # --change-tracker
    assert "When they approve, run the same command with `--execute`" in setup
    assert "save it once the user approves" in setup
    assert "The user runs or approves each install" in setup
    assert "On PR or commit merge" in setup


def test_the_linear_guide_covers_what_the_script_does():
    guide = flat("docs/linear-mcp.md")
    for words in ("mts-pr: `https://", "in backticks", "Linear's stored copy", "`mts:in-review`",
                  "`mts:blocked`", "waits for approval", "not `done` or `cancelled`",
                  "archived", "comment first", "Never use the In Review or Blocked state",
                  "completed is `done`", "started is `in-progress`", "blocked wins"):
        assert words in guide, words
