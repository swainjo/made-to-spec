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
                 "docs/quality.md", "docs/features.md"):
        assert f"| `{name}` |" in setup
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


@pytest.mark.parametrize("words", [
    "ask whether the project has a skill that drives its software, such as one that opens the app "
    "and clicks through it. `mts-close` uses it to do the steps that a check asks for. Take its "
    "name for `--verify`.",
    "If the user names no skill, suggest `none`.",
    "This setting is shared by everyone who works on the project, on every host.",
    "Pass `--verify` only for a skill's name or `manual`, or to change a value that is already "
    "set. Leaving it out means `none`.",
    "Before you write one, say that everyone on the project needs Made-to-spec 0.1.2 or later, "
    "because older versions refuse a config that has it."])
def test_setup_asks_who_drives_the_software(setup, words):
    assert words in part(setup, "## 2.", "## 3.")


@pytest.mark.parametrize("words", [
    "In `docs/quality.md`, write each limit with a number or a yes-or-no condition, and under it "
    "a line that starts with `Measure:` and says what to run to get the result:",
    "- If the user gives no measure for a limit, write `Measure: not measured`.",
    "- If the user gives no number or condition, write \"Not decided\" in its place.",
    "- Never make up a measure, a number or a condition."])
def test_setup_writes_a_measure_for_each_limit(setup, words):
    assert words in part(setup, "## 5.", "## 6.")


def test_setup_shows_the_form_of_a_limit():
    text = (ROOT / "skills/mts-setup/SKILL.md").read_text(encoding="utf-8")
    form = re.search(r"```markdown\n(.*?)```", text, re.S).group(1)
    assert re.fullmatch(r"- [^\n]+\n  - Measure: [^\n]+\n", form)


def test_setup_writes_an_entry_for_each_main_feature(setup):
    offers = part(setup, "## 5.", "## 6.")
    assert ("In `docs/features.md`, write one entry for each main feature, as a user sees it. "
            "Leave out the small ones, so that it stays about a page:") in offers
    assert ("- **The name that users see** - Reach it: how a user gets there. - Works when: what "
            "to look at to know that it works.") in offers
    # The rules for every document come first, so they hold for this one too.
    assert offers.index("about a page at most") < offers.index("In `docs/features.md`")


def test_setup_reports_on_existing_limits_and_leaves_them(setup):
    assert ("If the project already has `docs/quality.md`, or a document that does its job, never "
            "change it. Read it and tell the user which of its limits have no measure, and which "
            "have no number or condition. `Measure: not measured` counts as no measure. Do this "
            "even if the user wants none of the documents.") in part(setup, "## 5.", "## 6.")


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
    assert ("only if the text it read already had these acceptance criteria and limits, with the "
            "same checks, these non-goals, and the same `## States` section, if either has one."
            ) in part(spec, "## 4.", "## 5.")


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


def test_spec_draft_nests_a_check_under_the_criterion():
    text = (ROOT / "skills/mts-spec/SKILL.md").read_text(encoding="utf-8")
    template = re.search(r"```markdown\n(.*?)```", text, re.S).group(1)
    criteria = re.search(r"## Acceptance criteria\n\n(.*?)\n\n## ", template, re.S).group(1)
    assert re.fullmatch(r"- \[ \] [^\n]+\n  - Check: [^\n]+", criteria)


def test_spec_draft_nests_a_check_under_the_limit():
    text = (ROOT / "skills/mts-spec/SKILL.md").read_text(encoding="utf-8")
    template = re.search(r"```markdown\n(.*?)```", text, re.S).group(1)
    limits = re.search(r"## Limits\n\n(.*?)\n\n## ", template, re.S).group(1)
    assert re.fullmatch(r"- [^\n]+\n  - Check: [^\n]+", limits)


@pytest.mark.parametrize("rule", [
    "Copy each limit that applies with its number or condition, and nest a `Check:` line under "
    "it. Take the check from the limit's `Measure:` line, and write it as one of the five kinds "
    "above.",
    "Before the cold-read, tell the user about each new or changed limit that is not complete, "
    "and settle it with them. Never make up what is missing.",
    "**It has no measure,** or its measure is `not measured`: the user either gives a check for "
    "this item or leaves the limit out. Offer a `person` check as a third choice only if someone "
    "must look and a machine can't. Having no measure yet is not a reason for one.",
    "**It has no number or condition,** for example because it says \"Not decided\": leave the "
    "limit out, unless the user gives one for this item."])
def test_spec_takes_the_check_of_a_limit_from_its_measure(spec, rule):
    assert rule in part(spec, "## 3.", "## 4.")


def test_spec_names_the_five_kinds_of_check(spec):
    assert ("It is one of five kinds: "
            "- a command, and what it must print or return "
            "- a test, described by what it must prove "
            "- steps to do in the running software, and what must be seen "
            "- a file in the repo to read, and what must be found in it, only for a criterion "
            "about what the repo contains "
            "- `person`, with who must look and why a machine can't") in part(spec, "## 3.", "## 4.")


def test_spec_says_what_a_check_holds(spec):
    assert ("A check says what to run and what to see. It may name a command or a test that does "
            "not exist yet.") in part(spec, "## 3.", "## 4.")


def test_spec_shows_no_draft_with_a_criterion_or_limit_that_has_no_check(spec):
    approve = part(spec, "## 5.")
    rule = ("Do not show the draft while a new or changed acceptance criterion or limit has no "
            "`Check:` line.")
    assert approve.index(rule) < approve.index("Show the title and the full draft")


def test_spec_reads_again_when_a_check_changed(spec):
    assert ("If the fixes added, removed or changed an acceptance criterion, a limit, a non-goal "
            "or the `## States` section, do the cold-read again, at most two rounds in all. A `Check:` line counts "
            "as part of its criterion or limit, so a changed check means another cold-read."
            ) in part(
                spec, "## 4.", "## 5.")


def test_spec_offers_checks_for_unchanged_criteria_and_limits(spec):
    # Before the cold-read, so that it reads the checks too.
    assert ("When you change an existing item, offer to add checks to the criteria and limits you "
            "leave unchanged that have none. If the user says no, go on without them: an item can "
            "have checks on only some of its criteria and limits.") in part(spec, "## 3.", "## 4.")


@pytest.mark.parametrize("rule", [
    "`docs/product.md`, `docs/features.md`, `ARCHITECTURE.md`,",
    "If there is a feature map, such as `docs/features.md`, use its names for features in the "
    "spec.",
    "If the request names something that is not in the map, ask whether an existing feature is "
    "meant or the feature is new. Ask this before step 2, even if you then skip that step.",
    "The map lists only the main features, so \"not in the map\" does not mean new."])
def test_spec_uses_the_names_in_the_feature_map(spec, rule):
    assert rule in part(spec, "## 1.", "## 2.")


@pytest.mark.parametrize("rule", [
    "If the work changes what a user can do next from some state, such as a screen, a flow or "
    "the life of a record, offer a `## States` section: a small diagram of the states and the "
    "moves between them. Add it only after a yes, between Goal and Acceptance criteria.",
    "If the draft has no such section, the rules below don't apply.",
    "It is part of the draft, so the cold-read reads it and the user approves it.",
    "Write it as a Mermaid `stateDiagram-v2` block. Name states and moves as a user sees them, "
    "with no names from the code.",
    "A move is an arrow with a label. An arrow from or to `[*]` without a label only marks a "
    "start or an end, and needs no criterion. Give every other arrow a label.",
    "List the moves that this item does not change in one line under the diagram that starts "
    "with `Unchanged:`.",
    "Each move that this item adds or changes must be covered by an acceptance criterion. Before "
    "the cold-read, and again before you ask for approval in step 5, name each move that no "
    "criterion covers. For each one, the user adds a criterion, takes the move out, or says that "
    "this item does not change it."])
def test_spec_offers_a_states_diagram(spec, rule):
    assert rule in part(spec, "## 3.", "## 4.")


def test_spec_shows_no_draft_with_a_move_that_is_not_covered(spec):
    approve = part(spec, "## 5.")
    rule = ("Do not show it while a move that this item adds or changes is not covered by a criterion "
            "either.")
    assert approve.index(rule) < approve.index("Ask for approval.")


def test_spec_states_example_follows_its_own_rules():
    text = (ROOT / "skills/mts-spec/SKILL.md").read_text(encoding="utf-8")
    example = re.search(r"````markdown\n(## States\n.*?)````", text, re.S).group(1)
    diagram, below = re.fullmatch(
        r"## States\n\n```mermaid\nstateDiagram-v2\n(.*?)```\n\n(.*)\n", example, re.S).groups()
    moves = []
    for line in diagram.splitlines():
        start, end, label = re.fullmatch(r" +(\S+) --> ([^\s:]+)(?:: (.+))?", line).groups()
        assert label or "[*]" in (start, end), line
        if label:
            moves.append(f"{start} to {end} ({label})")
    assert below.startswith("Unchanged: ") and "\n" not in below
    unchanged = below[len("Unchanged: "):].split(", ")
    # Some moves are unchanged and some are not, so that the example shows both.
    assert set(unchanged) < set(moves)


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


def test_close_records_checks_that_stats_can_count(close):
    check = part(close, "## 3.", "## 4.")
    assert ("- Begin each Result cell with exactly `met`, `not met` or `not verifiable`. Other text "
            "may follow. `mts.py stats` counts these.") in check
    assert ("Recording is `mts.py comment ID --body-file FILE --execute`, as in step 5. That "
            "comment also ends with the `mts-checked:` line.") in part(
                check, "If anything is **not met**")


def test_close_reuses_a_check_only_when_it_still_stands(close):
    settle = part(close, "## 2.", "## 3.")
    assert ("If all of these hold, the check still stands: say so and go straight to step 6, "
            "with no offers. - The user wants the merge confirmed, or says the item is done. They didn't ask for "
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


@pytest.mark.parametrize("rule", [
    "Ask each offer on its own, and wait for the answer before the next.",
    "**First offer a check:** a new item for a check that fails when the decision is broken.",
    "If something in the repo already fails when the decision is broken, such as a test or a "
    "lint rule, name it and don't offer a check. That includes one that this item added. An ADR "
    "alone enforces nothing, so it doesn't count.",
    "If you see no way for a machine to check the decision, say so and make only the ADR offer.",
    "**Then offer an ADR,** whatever they said to the check:"])
def test_close_offers_a_check_before_an_adr(close, rule):
    assert rule in part(close, "**Decisions.**", "**Earlier misses.**")


def test_close_makes_the_check_offer_first(close):
    offer = part(close, "**Decisions.**", "**Earlier misses.**")
    assert offer.index("**First offer a check:**") < offer.index("**Then offer an ADR,**")
    # An ADR that is there already stops only the ADR offer.
    assert "If one already says this, there is no ADR to offer." in offer


@pytest.mark.parametrize("rule", [
    "Look for rows that were \"not met\" in the trusted comments with an `mts-checked:` line.",
    "Keep those whose criterion or limit is in the item as it is written now.",
    "Leave out rows for the project's tests, rows for work that the non-goals rule out, and rows "
    "that were not met only because the check itself was wrong.",
    "If any are left, make one offer that lists them all: a new item for a check that would "
    "catch such a miss while the work is being built."])
def test_close_offers_a_check_for_earlier_misses(close, rule):
    # Reached only when nothing is "not met" now: step 3 stops otherwise.
    assert rule in part(close, "**Earlier misses.**", "## 5.")


def test_close_makes_offers_only_after_a_full_check(close):
    offers = part(close, "## 4.", "**Decisions.**")
    assert ("Make these offers only when this run did step 3, also when the user has said that "
            "the item is done.") in offers
    assert "go straight to step 6, with no offers" in part(close, "## 2.", "## 3.")


def test_close_does_not_offer_twice(close):
    assert ("Make no offer for a decision or a row that already has an answer to that offer in a "
            "trusted comment with an `mts-checked:` line, whatever the answer was."
            ) in part(close, "## 4.", "**Decisions.**")


def test_close_leaves_the_check_to_a_new_item(close):
    assert ("`mts-spec` writes that item in step 7, with its own approval. Never create the item "
            "here, write the check, or change code or configuration."
            ) in part(close, "## 4.", "**Decisions.**")


def test_close_records_the_offers_and_requests(close):
    record = part(close, "## 5.", "## 6.")
    assert ("List each offer from step 4 with the decision or the rows, word for word, and the "
            "user's answer. After each yes to a check, write the request for `mts-spec`. "
            "It gives: - the decision or the miss - this item's ID "
            "- that the check must fail with a message saying what to do instead "
            "- that places in the repo which already break it must be found, and each one fixed "
            "or listed") in record
    assert "the table, the offers if there were any, and this as the last line" in record
    assert record.index("List each offer") < record.index("Run `mts.py comment")


def test_close_starts_mts_spec_after_its_own_steps(close):
    finish = close[close.index("## 7."):]
    spec = ("After all of that, invoke `mts-spec` once for each yes to a check in this run, one "
            "after the other, with its request from the comment.")
    assert finish.index("Tell the user the result") < finish.index(spec)
    assert "When one run of it stops, go on with the next." in finish
    assert ("If a run ends with no new item, say so, and that the request is still in the comment "
            "for the user to give to `mts-spec` later.") in finish


def test_close_adds_no_rows_for_the_diagram(close):
    assert ("Add no rows for a `## States` section. Its moves are judged through the criteria that "
            "cover them.") in part(close, "## 3.", "## 4.")


@pytest.mark.parametrize("rule", [
    "If the change made a context file wrong, such as `ARCHITECTURE.md`, `docs/product.md` or "
    "`docs/features.md`, show the edit you propose. Make it only if the user agrees,",
    "For `docs/features.md`, a feature that the change added, renamed or removed is a reason to "
    "propose an edit. Propose a new entry only for a main feature, and don't create the file if "
    "the project has none."])
def test_close_keeps_the_feature_map_right(close, rule):
    assert rule in part(close, "## 7.")


def test_close_ignores_later_commits_to_track_files(close):
    settle = part(close, "## 2.", "## 3.")
    assert ("With the `files` tracker, later commits that only add or change track files don't "
            "count, whichever item they are for: `git diff --no-renames --name-status OLD SHA` "
            "lists only `A` and `M`, and only track files.") in settle
    assert ("Those are the files in `tracks_dir`, or `docs/tracks` if it is not set, named like "
            "`0001-short-name.md`.") in settle


def test_close_asks_before_it_runs_the_checks(close):
    check = part(close, "## 3.", "## 4.")
    ask = ("Before you run anything from the item's `Check:` lines, list every command and every "
           "set of steps you are about to run, including the commands for the tests you picked "
           "and who does the steps, and wait for a yes. Do this on each run of this skill, even if the user said yes "
           "before. After a no, run none of them, record nothing and stop.")
    assert "Read the whole change." in check
    assert check.index(ask) < check.index("Run each check as it is written.")


@pytest.mark.parametrize("rule", [
    "Run each check as it is written. What you saw is the evidence.",
    "**The check fails:** not met.",
    "**The check passes:** met, unless the change itself clearly shows that the criterion is not "
    "true, for example a result that is written into the code. Then it is not met, and the row "
    "says what you found.",
    "**The check is a test:** run the project's test or tests that prove what the check "
    "describes. If no test proves it, the row is not met.",
    "**The check is wrong,** for example because it names a command that was renamed, or a file "
    "outside the repo to read: not met. Say why, and point to `mts-spec` to correct the item. Do "
    "not use another check in its place, and do not read that file.",
    "**The check is right but can't be run here,** for example because it needs a device, a login "
    "or a system that this host can't reach: not verifiable.",
    "**The check is `person`:** not verifiable, so the user has to accept it.",
    "**The criterion has no `Check:` line:** choose how to check it yourself, also when other "
    "criteria of the item have one."])
def test_close_follows_the_check(close, rule):
    assert rule in part(close, "## 3.", "## 4.")


def test_close_records_the_check_in_the_evidence(close):
    check = part(close, "## 3.", "## 4.")
    assert "Copy each criterion and limit word for word into a table, without its `Check:` line:" in check
    assert ("| the text from the item | met, not met or not verifiable | the check, quoted, and "
            "what you saw. Without a check: what you ran or read, and what you saw |"
            ) in check
    assert "Write a `|` inside a cell as `\\|`" in check


def test_close_checks_again_when_a_check_changed(close):
    assert ("- No `Check:` line was added, changed or removed since. Compare each one with the "
            "check quoted in the Evidence cell, by its words, because a tracker may tidy the "
            "Markdown.") in part(close, "## 2.", "## 3.")


def test_close_treats_limits_as_criteria(close):
    check = part(close, "## 3.", "## 4.")
    rule = "Wherever these rules say \"criterion\", they also mean a point under Limits."
    # Said first, so that it covers a wrong check, one that can't run here, and no check at all.
    for later in ("**The check is wrong,**", "**The check is right but can't be run here,**",
                  "**The criterion has no `Check:` line:**"):
        assert check.index(rule) < check.index(later)


def test_close_compares_a_limit_with_its_number(close):
    assert ("Run each check as it is written. What you saw is the evidence. For a limit, that is "
            "the result next to the number or condition it has to meet."
            ) in part(close, "## 3.", "## 4.")


@pytest.mark.parametrize("rule", [
    "This holds for every criterion, with or without a `Check:` line, however old the item is.",
    "**What the software does when it is used:** met needs evidence made by running it in this "
    "run. That is a command and its output, a test run and its result, or a screenshot or "
    "recording made now and named by its path or link. If it can't be run here, it is not "
    "verifiable. It is never met from reading the code.",
    "**What the repo contains,** such as a file, a setting or a sentence: a file and line is "
    "enough. For any other criterion it is not evidence.",
    "A test is evidence of what the software does only when it runs that behaviour. A test that "
    "only reads text is evidence of what the repo contains.",
    "**The check only reads a file, but the criterion is about what the software does:** the "
    "check is wrong, so the row is not met until the item is corrected through `mts-spec`."])
def test_close_wants_behaviour_to_be_run(close, rule):
    assert rule in part(close, "## 3.", "## 4.")


def test_close_keeps_results_from_before_the_evidence_rule(close):
    assert ("A result recorded under older rules for evidence still stands if all of the above hold."
            in part(close, "## 2.", "## 3."))


def test_close_reads_the_verify_setting(close):
    assert ("Read `tracker`, `done_policy` and `verify` in it. The policy is `explicit` if it is "
            "not set, and `verify` is `none`.") in part(close, "## 1.", "## 2.")


@pytest.mark.parametrize("rule", [
    "Hands-on driving is doing steps in the running software, for a check that is steps to do, "
    "or for a criterion without a check that needs it. `verify` decides who does that, and "
    "nothing else. Always run commands, tests and file reads yourself.",
    "| the name of a skill | Invoke that skill to do the steps. If it is not installed on this "
    "host, say so, and ask whether to go on as `none` or to stop. |",
    "| `manual` | The user does them. Show the steps, and wait until they say what they saw. If "
    "that is the result asked for, the row is not verifiable, with their words in the evidence. "
    "Those words are the acceptance, so don't ask for it again. If it is not, the row is not "
    "met. |",
    "| `none` | Do the steps yourself, with whatever this host has. |",
    "Never record met for a check that was not run."])
def test_close_lets_verify_decide_who_drives(close, rule):
    assert rule in part(close, "## 3.", "## 4.")


def test_close_does_not_ask_twice_after_manual_steps(close):
    accept = part(close, "If anything is **not verifiable**", "## 4.")
    assert "Steps the user did under `verify: manual` are accepted already." in accept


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
