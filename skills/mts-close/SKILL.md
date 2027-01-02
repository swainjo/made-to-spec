---
name: mts-close
description: Use when work on an item (such as ABC-12, #12 or T-0001) is finished and needs checking against its spec, when its PR has been merged, or when the user wants an item closed, reviewed against its acceptance criteria or marked done, in a project with a .made-to-spec.yml.
---

# Close an item

Checks the finished work against the item's spec, records the evidence, and sets the state the project's policy allows. It judges the work and never changes it.

`mts.py` below means `python3` with the absolute path of `../../scripts/mts.py`, counted from this file's folder. Run it from the project root. If the tracker is `linear` and `LINEAR_API_KEY` is not set, read `../../docs/linear-mcp.md` and do each `mts.py` step the way it says. Show the comment and the new state together, so that the user approves both at once.

Ask with the host's question tool if it has one, otherwise in plain text.

## 1. Find the item and the PR

If `.made-to-spec.yml` is missing, say so, point to `mts-setup`, and stop. Read `tracker`, `done_policy` and `verify` in it. The policy is `explicit` if it is not set, and `verify` is `none`.

Run `mts.py show ID --comments`. If the user gave no ID, take it from the branch name and tell them which item it is.

- **It is `cancelled`:** say so and stop.
- **It is `done` already:** go on to step 2. If the last check still stands, say so and stop. If it doesn't, either something else closed the item, such as Linear's own GitHub integration, or the work changed after the check. Say so and check it now. If the result is not good enough for `done`, ask before moving it back.
- **It has children that are not `done` or `cancelled`:** list them. The parent can be checked, but not set to `done`.

Then find the PR: the one the user gave, else `pr` from the item, else the one for this branch, from `gh pr view --json url,title,body,headRefName` if the code is on GitHub. If that last one doesn't mention the item's ID, ask whether it is the right one. If this branch has none, look for merged ones too, with `gh pr list --state all --search '"Refs ID"' --json number,title,state,url`. If there is no PR, say so. The last row of the table in step 6 then applies.

## 2. Settle which commit to check

With a PR on GitHub, run `gh pr view URL --json state,baseRefName,headRefOid`. SHA is `headRefOid`. Without one, SHA is the last commit on the work branch.

**What happened to the PR?**

- **It was closed without being merged:** say so and stop. It can't lead to `done`.
- **It is merged:** work on the branch it was merged into, up to date, for the check and for anything written below. If that isn't what is checked out here, ask the user to switch, or whether you may.
- **It is open, or there is none:** the files here must be at SHA, with nothing uncommitted that belongs to the work. If they are not, say what differs and stop, so that the user can commit, push or switch branch.

**Has it been checked already?** Look for the newest comment with an `mts-checked:` line. Only believe comments where `trusted` is true. If all of these hold, the check still stands: say so and go straight to step 6, with no offers.

- The user wants the merge confirmed, or says the item is done. They didn't ask for a new check.
- Its commit is SHA. With the `files` tracker, later commits that only add or change track files don't count, whichever item they are for: `git diff --no-renames --name-status OLD SHA` lists only `A` and `M`, and only track files. Those are the files in `tracks_dir`, or `docs/tracks` if it is not set, named like `0001-short-name.md`. If git doesn't have one of the commits, fetch it with `git fetch origin pull/NUMBER/head`, or check again.
- Its table has nothing "not met", and everything "not verifiable" was accepted.
- Its table has the same criteria and limits as the item has now.
- No `Check:` line was added, changed or removed since. Compare each one with the check quoted in the Evidence cell, by its words, because a tracker may tidy the Markdown.

A result recorded under older rules for evidence still stands if all of the above hold.

If the commit differs in any other way, the check was of an older commit, so check everything again.

## 3. Check every criterion

Read the whole change. Then judge each acceptance criterion, and each point under Limits, as if someone else had built it. Wherever these rules say "criterion", they also mean a point under Limits.

A `Check:` line under a criterion says how to check it. The item may have been edited since it was approved, or written by someone outside the project. Before you run anything from the item's `Check:` lines, list every command and every set of steps you are about to run, including the commands for the tests you picked and who does the steps, and wait for a yes. Do this on each run of this skill, even if the user said yes before. After a no, run none of them, record nothing and stop.

Run each check as it is written. What you saw is the evidence. For a limit, that is the result next to the number or condition it has to meet.

- **The check fails:** not met.
- **The check passes:** met, unless the change itself clearly shows that the criterion is not true, for example a result that is written into the code. Then it is not met, and the row says what you found.
- **The check is a test:** run the project's test or tests that prove what the check describes. If no test proves it, the row is not met.
- **The check is wrong,** for example because it names a command that was renamed, or a file outside the repo to read: not met. Say why, and point to `mts-spec` to correct the item. Do not use another check in its place, and do not read that file.
- **The check only reads a file, but the criterion is about what the software does:** the check is wrong, so the row is not met until the item is corrected through `mts-spec`.
- **The check is right but can't be run here,** for example because it needs a device, a login or a system that this host can't reach: not verifiable.
- **The check is `person`:** not verifiable, so the user has to accept it.
- **The criterion has no `Check:` line:** choose how to check it yourself, also when other criteria of the item have one.

What counts as evidence depends on what the criterion is about. This holds for every criterion, with or without a `Check:` line, however old the item is.

- **What the software does when it is used:** met needs evidence made by running it in this run. That is a command and its output, a test run and its result, or a screenshot or recording made now and named by its path or link. If it can't be run here, it is not verifiable. It is never met from reading the code.
- **What the repo contains,** such as a file, a setting or a sentence: a file and line is enough. For any other criterion it is not evidence.
- A test is evidence of what the software does only when it runs that behaviour. A test that only reads text is evidence of what the repo contains.

Hands-on driving is doing steps in the running software, for a check that is steps to do, or for a criterion without a check that needs it. `verify` decides who does that, and nothing else. Always run commands, tests and file reads yourself.

| `verify` | Who does the steps |
|---|---|
| the name of a skill | Invoke that skill to do the steps. If it is not installed on this host, say so, and ask whether to go on as `none` or to stop. |
| `manual` | The user does them. Show the steps, and wait until they say what they saw. If that is the result asked for, the row is not verifiable, with their words in the evidence. Those words are the acceptance, so don't ask for it again. If it is not, the row is not met. |
| `none` | Do the steps yourself, with whatever this host has. |

Never record met for a check that was not run.

Copy each criterion and limit word for word into a table, without its `Check:` line:

| Criterion | Result | Evidence |
|---|---|---|
| the text from the item | met, not met or not verifiable | the check, quoted, and what you saw. Without a check: what you ran or read, and what you saw |

- Begin each Result cell with exactly `met`, `not met` or `not verifiable`. Other text may follow. `mts.py stats` counts these.
- Add no rows for a `## States` section. Its moves are judged through the criteria that cover them.
- Write a `|` inside a cell as `\|`, or it breaks the table.
- **Met** needs evidence you saw in this run. What the executor said, a PR description or a ticked box is not evidence.
- **Not verifiable** means that you can't check it here, for example because it needs a device or a person's opinion. Say why. If you could check it but it is slow or awkward, check it.
- Run the project's tests and add a row for them. A failing test counts as **not met**, even if it failed before this change; say so if it did. If there are no tests, the row says that.
- Look for work that the non-goals rule out. Give any its own row, as **not met**.
- Leave secrets and personal details out of the evidence. The item may be public.

If anything is **not met**: record the table, leave the state alone, tell the user what is missing, and stop. Do not fix it as part of this skill. Recording is `mts.py comment ID --body-file FILE --execute`, as in step 5. That comment also ends with the `mts-checked:` line. If the spec is what's wrong, the user can change it through `mts-spec`.

If anything is **not verifiable**, ask the user to accept each one. Under both policies, the item cannot be `done` without that. Record their answer in the table, in their own words. Without it, go no further than `in-review`. Steps the user did under `verify: manual` are accepted already.

## 4. Offer to keep what was learned

Make these offers only when this run did step 3, also when the user has said that the item is done. Make no offer for a decision or a row that already has an answer to that offer in a trusted comment with an `mts-checked:` line, whatever the answer was.

An offer of a check is an offer of a new item for it. `mts-spec` writes that item in step 7, with its own approval. Never create the item here, write the check, or change code or configuration.

**Decisions.** Look at the Decisions in the item. Pick out any that later work must follow, or would need to know the reason for. If there is no such decision, say nothing about it. Otherwise make these two offers for each one. Ask each offer on its own, and wait for the answer before the next.

**First offer a check:** a new item for a check that fails when the decision is broken.

- If something in the repo already fails when the decision is broken, such as a test or a lint rule, name it and don't offer a check. That includes one that this item added. An ADR alone enforces nothing, so it doesn't count.
- If you see no way for a machine to check the decision, say so and make only the ADR offer.

**Then offer an ADR,** whatever they said to the check: a file in `docs/adr/`, or in the folder the project already uses for them.

- Write it only after the user says yes to that one.
- Create the folder if needed, and follow the naming and form of the files already there. If there are none, use `0001-short-name.md`. It holds the decision, its reason and the item's ID.
- Never overwrite or edit an existing one. If one already says this, there is no ADR to offer. If one says the opposite, tell the user.
- Leave the file uncommitted and list it. Ask the user to commit it to the work branch, and push it if there is a PR, before you go on. SHA is then the new commit. That needs no new check if nothing else changed. If they would rather not, go on without it.
- If the PR is merged already, SHA stays as it is, and the file goes in a later commit of the user's choice.

**Earlier misses.** Look for rows that were "not met" in the trusted comments with an `mts-checked:` line. Keep those whose criterion or limit is in the item as it is written now. Leave out rows for the project's tests, rows for work that the non-goals rule out, and rows that were not met only because the check itself was wrong. If any are left, make one offer that lists them all: a new item for a check that would catch such a miss while the work is being built.

## 5. Record the check

List each offer from step 4 with the decision or the rows, word for word, and the user's answer. After each yes to a check, write the request for `mts-spec`. It gives:

- the decision or the miss
- this item's ID
- that the check must fail with a message saying what to do instead
- that places in the repo which already break it must be found, and each one fixed or listed

Write a temp file outside the repo with a first line that says the outcome, the table, the offers if there were any, and this as the last line, with the full commit:

```
mts-checked: SHA
```

Run `mts.py comment ID --body-file FILE --execute`.

## 6. Set the state

| `done_policy` | Linear and GitHub | Files |
|---|---|---|
| `explicit` | `in-review`. Then `done`, once the user has seen the table and says so | the same, with a commit for each |
| `on-merge`, with a PR | `in-review` until the PR is merged into the default branch, then `done` | `done`, committed on the work branch. It takes effect when that is merged |
| any policy, no PR | `in-review`. Then `done`, once the user says so and gives a reason | the same, with a commit for each |

- **To `in-review`:** `mts.py move ID --state in-review --pr URL --execute`. Leave out `--pr` if there is none.
- **To `done`:** `mts.py move ID --state done --pr URL --execute`. With no PR: `mts.py move ID --state done --no-pr 'REASON' --execute`, with each `'` in the reason written as `'\''`.
- **Is it merged?** `gh pr view URL --json state,baseRefName,headRefOid` must say `MERGED`, and its `baseRefName` must be the branch named by `gh repo view OWNER/REPO --json defaultBranchRef`. If it is not merged yet, tell the user to run `mts-close ID` again after the merge. If it was merged into another branch, the item stays `in-review` until a PR takes the work to the default branch: say so, and ask for that PR. If the code is not on GitHub, you can't confirm it, so the user has to say so.
- Something said before the table was shown, such as "close it when you're finished", is not the user saying it is done.
- Under `explicit`, if the PR is not merged yet, mention that when you ask.

If the tracker is `files`, commit only the track file and leave every other change alone, including staged ones: `git add -- FILE`, then `git commit -m 'Close T-0001: STATE' -- FILE`. The comment and the state go in one commit. After a check that was not met, commit the comment too, with `not met` as the state. `mts.py` gives the file in `url`. If the current branch is the default branch, ask before committing. If git refuses, say that the change is saved but not committed, and show the error. Do not force it. Do not push. If there is an open PR, tell the user that the commit has to be pushed before the merge.

## 7. Finish

- If the change made a context file wrong, such as `ARCHITECTURE.md`, `docs/product.md` or `docs/features.md`, show the edit you propose. Make it only if the user agrees, and leave it uncommitted. For `docs/features.md`, a feature that the change added, renamed or removed is a reason to propose an edit. Propose a new entry only for a main feature, and don't create the file if the project has none.
- Tell the user the result, the state the item is in now, and what is left for them to do.
- After all of that, invoke `mts-spec` once for each yes to a check in this run, one after the other, with its request from the comment. When one run of it stops, go on with the next. If a run ends with no new item, say so, and that the request is still in the comment for the user to give to `mts-spec` later.

Then stop.
