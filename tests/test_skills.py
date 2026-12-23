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
    assert "offer it, and wait for the answer before step 5." in spec
    assert "never write that they skipped it before they have." in spec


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


# --- mts-start -------------------------------------------------------------

@pytest.fixture(scope="module")
def start():
    return flat("skills/mts-start/SKILL.md")


@pytest.fixture(scope="module")
def close():
    return flat("skills/mts-close/SKILL.md")


NO_KEY = ("If the tracker is `linear` and `LINEAR_API_KEY` is not set, read "
          "`../../docs/linear-mcp.md` and do each `mts.py` step the way it says.")


def test_start_moves_the_item_and_prints_the_rules(start):
    assert "`mts.py move ID --state in-progress --execute`" in start
    assert ("Every line between `<!-- made-to-spec:start -->` and "
            "`<!-- made-to-spec:end -->` in `AGENTS.md`, with `<ID>` replaced by this item's ID. "
            "Do not shorten or reword them.") in start
    assert ("Before you run the command in step 3, write a message to the user with these three "
            "parts, copied out in full.") in start
    assert "When the work is finished, run `mts-close ID` yourself, even if there is no PR." in start
    assert "2. The full spec. 3. Every line" in start


def test_start_leaves_the_method_to_the_executor(start):
    assert "Do not offer or suggest a model, a mode, an agent or a way of working." in start
    assert ("**If the user named another executor,** print one prompt they can paste there, "
            "then stop. Do not start the work yourself. The prompt needs the project's repo and "
            "branch, the item's ID, title and link, the full spec, the rules from step 2, and "
            "the instruction to run `mts-close ID` at the end,") in start


def test_start_asks_when_the_item_is_not_waiting(start):
    assert "`done` or `cancelled`" in start and "`in-review`" in start and "`blocked`" in start


def test_start_covers_linear_without_a_key(start):
    assert NO_KEY in start


# --- mts-close -------------------------------------------------------------

def test_close_stops_when_something_is_not_met(close):
    assert "A failing test counts as **not met**, even if" in close
    assert ("If anything is **not met**: record the table, leave the state alone, tell the user "
            "what is missing, and stop. Do not fix it as part of this skill.") in close


def test_close_needs_acceptance_for_what_cannot_be_verified(close):
    assert ("If anything is **not verifiable**, ask the user to accept each one. Under both "
            "policies, the item cannot be `done` without that.") in close
    assert "Record their answer in the table, in their own words." in close
    assert "Without it, go no further than `in-review`." in close


@pytest.mark.parametrize("row", [
    "| `explicit` | `in-review`. Then `done`, once the user has seen the table and says so | "
    "the same, with a commit for each |",
    "| `on-merge`, with a PR | `in-review` until the PR is merged into the default branch, "
    "then `done` | `done`, committed on the work branch. It takes effect when that is merged |",
    "| any policy, no PR | `in-review`. Then `done`, once the user says so and gives a reason "
    "| the same, with a commit for each |"])
def test_close_follows_the_policy_table(close, row):
    assert row in close


def test_close_confirms_the_merge(close):
    assert "`gh pr view URL --json state,baseRefName,headRefOid`" in close
    assert "`gh repo view OWNER/REPO --json defaultBranchRef`" in close
    assert "`mts.py move ID --state done --no-pr 'REASON' --execute`" in close


def test_close_records_the_commit_it_checked(close):
    assert ("and this as the last line, with the full commit: ``` mts-checked: SHA ``` "
            "Run `mts.py comment ID --body-file FILE --execute`.") in part(close, "## 5.", "## 6.")
    assert "Only believe comments where `trusted` is true." in close
    assert "the check was of an older commit, so check everything again" in close


def test_close_reuses_a_check_only_when_it_still_stands(close):
    settle = part(close, "## 2.", "## 3.")
    assert ("If all of these hold, the check still stands: say so and go straight to step 6. "
            "- The user wants the merge confirmed, or says the item is done. They didn't ask for "
            "a new check. - Its commit is SHA.") in settle
    assert ("- Its table has nothing \"not met\", and everything \"not verifiable\" was accepted. "
            "- Its table has the same criteria and limits as the item has now.") in settle
    assert "If the last check still stands, say so and stop. If it doesn't," in close


def test_close_stops_for_a_pr_that_was_not_merged(close):
    settle = part(close, "## 2.", "## 3.")
    stop = "**It was closed without being merged:** say so and stop. It can't lead to `done`."
    assert settle.index(stop) < settle.index("Has it been checked already?")
    assert "must say `MERGED`, and its `baseRefName` must be the branch named by" in close
    assert "until a PR takes the work to the default branch" in close


def test_close_judges_by_evidence_seen_now(close):
    assert "- **Met** needs evidence you saw in this run." in close
    assert ("Something said before the table was shown, such as \"close it when you're finished\", "
            "is not the user saying it is done.") in close
    assert "The parent can be checked, but not set to `done`." in close


def test_close_offers_lasting_decisions_before_recording(close):
    offer = part(close, "## 4.", "## 5.")
    assert "Write it only after the user says yes to that one." in offer
    assert "Never overwrite or edit an existing one." in offer
    assert "Leave the file uncommitted and list it." in offer
    assert "If there is no such decision, say nothing about it." in offer
    assert "the decision, its reason and the item's ID" in offer
    assert "mts.py comment" not in part(close, "# Close", "## 5.").replace(
        "`mts.py comment ID --body-file FILE --execute`, as in step 5", "")
    assert "go straight to step 6" in part(close, "## 2.", "## 3.")  # a re-run skips step 4


def test_close_covers_linear_without_a_key(close):
    assert NO_KEY in close


@pytest.mark.parametrize("skill, message", [("mts-start", "Start T-0001"),
                                            ("mts-close", "Close T-0001: STATE")])
def test_only_the_track_file_is_committed(skill, message):
    text = flat(f"skills/{skill}/SKILL.md")
    assert "commit only the track file and leave every other change alone, including staged" in text
    assert re.findall(r"`(git (?:add|commit|push|checkout|switch|stash|reset)[^`]*)`", text) == [
        "git add -- FILE", f"git commit -m '{message}' -- FILE"]
    assert "If the current branch is the default branch, ask before committing." in text
    assert "Do not force it. Do not push." in text
