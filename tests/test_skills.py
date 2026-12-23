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


# --- mts-spec --------------------------------------------------------------
# These check whole sentences, so that turning a rule around fails a test.

@pytest.fixture(scope="module")
def spec():
    return flat("skills/mts-spec/SKILL.md")


def part(text, start, end=None):
    return text[text.index(start):text.index(end) if end else None]


def test_spec_has_no_questions_or_prompts_of_its_own(spec):
    assert "?" not in spec
    assert not re.search(r"\byou are (a|an|the)\b", spec, re.I)  # how reviewer prompts start
    assert "Never improvise an interview. When the interview ends" in spec
    assert "Never improvise a cold-read. - For a large" in spec


@pytest.mark.parametrize("words", [
    "Invoke the skill `grilling` on the request.",
    "save the design only to the draft file from step 3; do not commit it; stop once the "
    "design is agreed; do not invoke writing-plans or build anything.",
    "`/grill-me /mts-spec <request>`",
    "`builder-check-prompt.md`", "`agents/comprehension.md`",
    "`agents/implementation_readiness.md`", "`/egm:egm-review <path>`",
    "do the cold-read again, at most two rounds in all."])
def test_spec_uses_the_supported_tools(spec, words):
    assert words in spec


def test_spec_falls_back_when_a_tool_is_missing(spec):
    assert ("If the tool is not installed on this host, say so and point to `mts-setup`. Offer to "
            "use another tool from the table that is installed, or to continue from what they "
            "have already written. Never improvise") in part(spec, "## 2.", "## 3.")
    reading = part(spec, "## 4.", "## 5.")
    assert ("If the tool is missing, its files are not found, or the host has no subagents, say "
            "so and use `manual`. Never improvise") in reading
    assert "never the conversation or your own summary." in reading


def test_spec_accepts_an_earlier_check_only_for_the_same_criteria(spec):
    assert ("only if the text it read already had these acceptance criteria and non-goals"
            in part(spec, "## 4.", "## 5."))


@pytest.mark.parametrize("skill", ["mts-setup", "mts-spec"])
def test_egm_is_looked_for_on_disk(skill):
    assert "EGM hides its skills from the agent" in flat(f"skills/{skill}/SKILL.md")


def test_spec_never_plans_or_codes(spec):
    assert "The item is the only output. Never write a plan or any code, even if" in spec
    assert "never save a second spec file in the repo." in spec
    assert ("If the user wants to start building, finish the item first, then point to "
            "`mts-start`.") in spec
    assert "Write the draft to a new temp file outside the repo," in spec


def test_spec_writes_only_after_approval(spec):
    approve = part(spec, "## 5.")
    assert "Ask for approval. Wait for a clear yes. It covers saving" in approve
    assert "An approval given during the interview does not count, because" in approve
    assert "or approve with changes, make them and show the draft again." in approve
    assert approve.index("Wait for a clear yes.") < approve.index("--execute")
    assert "--execute" not in part(spec, "# Write a spec", "## 5.")
    # Questions are settled first, so the user approves the text they saw.
    assert "ask them before step 5, not along with it," in spec


def test_spec_commits_only_the_track_file(spec):
    approve = part(spec, "## 5.")
    assert "commit only the track file and leave every other change alone, including staged" in approve
    assert re.findall(r"`(git [^`]*)`", spec) == [
        "git add -- FILE", "git commit -m 'Add spec T-0001: TITLE' -- FILE"]
    assert "If the current branch is the default branch, ask before committing;" in approve
    assert "Do not push." in approve
    assert "If git refuses" in approve and "Do not force it." in approve


def test_spec_keeps_titles_away_from_the_shell(spec):
    assert "--title 'TITLE'" in spec and '"TITLE"' not in spec
    assert "always in single quotes" in spec


def test_spec_handles_items_that_are_not_new(spec):
    assert "`done` or `cancelled`" in spec
    assert "`in-progress`, `in-review` or `blocked`" in spec


def test_spec_covers_linear_without_a_key(spec):
    assert ("If the tracker is `linear` and `LINEAR_API_KEY` is not set, read "
            "`../../docs/linear-mcp.md` and do each `mts.py` step the way it says. The approval "
            "in step 5 is needed there too.") in spec


def test_spec_draft_has_every_section():
    text = (ROOT / "skills/mts-spec/SKILL.md").read_text(encoding="utf-8")
    template = re.search(r"```markdown\n(.*?)```", text, re.S).group(1)
    assert re.findall(r"^## (.*)$", template, re.M) == [
        "Goal", "Acceptance criteria", "Non-goals", "Limits", "Decisions", "Open questions"]
