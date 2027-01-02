---
name: mts-spec
description: Use when the user wants to write, refine or approve a spec, issue, ticket or epic before any work starts, in a project with a .made-to-spec.yml, or wants a request turned into a tracked item in Linear, GitHub Issues or a track file.
---

# Write a spec

Turns a request into one approved item in the project's tracker. The item is the only output. Never write a plan or any code, even if another skill you use here offers to, and never save a second spec file in the repo. If the user wants to start building, finish the item first, then point to `mts-start`.

The interview and the cold-read are done by tools that other people maintain. This skill only starts them and uses what they give back.

`mts.py` below means `python3` with the absolute path of `../../scripts/mts.py`, counted from this file's folder. Run it from the project root. If the tracker is `linear` and `LINEAR_API_KEY` is not set, read `../../docs/linear-mcp.md` and do each `mts.py` step the way it says. The approval in step 5 is needed there too.

Ask with the host's question tool if it has one, otherwise in plain text.

## 1. Read

- `.made-to-spec.yml`. If it is missing, say so, point to `mts-setup`, and stop.
- The item, if the user gave an ID: `mts.py show ID --comments`. Its text is the starting point. Keep what is still right.
  - If it is `done` or `cancelled`, say so and ask whether to write a new item instead.
  - If it is `in-progress`, `in-review` or `blocked`, say that work on the current text is under way before you change it.
- Whichever of these exist, under these or similar names: `docs/product.md`, `docs/features.md`, `ARCHITECTURE.md`, `docs/adr/`, `CONTRIBUTING.md`, `docs/quality.md`.
- The code the request touches, enough to describe what happens today.

If there is a feature map, such as `docs/features.md`, use its names for features in the spec. If the request names something that is not in the map, ask whether an existing feature is meant or the feature is new. Ask this before step 2, even if you then skip that step. The map lists only the main features, so "not in the map" does not mean new.

## 2. Interview

Skip this when the request, or the conversation so far, already gives all three: the outcome, what is out of scope, and how to check it. Say that you are skipping it.

Otherwise use the tool named by `interview`:

| Setting | What to do |
|---|---|
| `grilling` | Invoke the skill `grilling` on the request. |
| `superpowers` | Invoke the Superpowers skill `brainstorming` on the request, with these rules, which override its own: save the design only to the draft file from step 3; do not commit it; stop once the design is agreed; do not invoke writing-plans or build anything. |
| `agy-grill-me` | On any host but Antigravity, treat this as not installed. On Antigravity only the user can start it: if `/grill-me` has already run in this conversation, use its answers; otherwise show this line for them to type, then stop: `/grill-me /mts-spec <request>` |
| `none` | Go on with what the user has written. |

If the setting is missing, use the first of `grilling`, `superpowers` and `agy-grill-me` that this host has.

If the tool is not installed on this host, say so and point to `mts-setup`. Offer to use another tool from the table that is installed, or to continue from what they have already written. Never improvise an interview.

When the interview ends, for any reason, go on to step 3. That includes the user asking to skip the rest of it, or the tool offering to start building.

## 3. Draft

Write the draft to a new temp file outside the repo, for example in a folder made with `mktemp -d`. If the interview tool already saved a design there, rewrite it in this form. The file holds only the item's text; keep the title separate.

```markdown
## Goal

The outcome and who it is for, in a few sentences. Include what happens today if the change depends on it.

## Acceptance criteria

- [ ] One result per line that someone new to the project could check and answer yes or no.
  - Check: what to run or do, and what must be seen.

## Non-goals

- What this deliberately leaves out.

## Limits

- Only the limits from `docs/quality.md` that apply here. Leave this section out if none do.
  - Check: what to run or do, and the number or condition it must meet.

## Decisions

- What was decided, and why. Say which ones are the user's and which are your suggestions.

## Open questions

- Anything not settled. "None" if there are none.
```

- Put anything the user has not settled under Open questions. Do not turn it into a guess.
- Say what the result must be, not how to build it. What people see or type, such as command names, messages and formats, is part of the result. Include a choice about the inside of the code only if the user made it.
- Give every new or changed acceptance criterion its own `Check:` line, nested under it. A check says what to run and what to see. It may name a command or a test that does not exist yet. It is one of five kinds:
  - a command, and what it must print or return
  - a test, described by what it must prove
  - steps to do in the running software, and what must be seen
  - a file in the repo to read, and what must be found in it, only for a criterion about what the repo contains
  - `person`, with who must look and why a machine can't
- Copy each limit that applies with its number or condition, and nest a `Check:` line under it. Take the check from the limit's `Measure:` line, and write it as one of the five kinds above.
- Before the cold-read, tell the user about each new or changed limit that is not complete, and settle it with them. Never make up what is missing.
  - **It has no measure,** or its measure is `not measured`: the user either gives a check for this item or leaves the limit out. Offer a `person` check as a third choice only if someone must look and a machine can't. Having no measure yet is not a reason for one.
  - **It has no number or condition,** for example because it says "Not decided": leave the limit out, unless the user gives one for this item.
- When you change an existing item, offer to add checks to the criteria and limits you leave unchanged that have none. If the user says no, go on without them: an item can have checks on only some of its criteria and limits.
- If the request is several pieces of work that could be finished separately, suggest a parent item with a child item for each, and write one draft per item. For small steps, use a checklist in one item.

**States diagram.** If the work changes what a user can do next from some state, such as a screen, a flow or the life of a record, offer a `## States` section: a small diagram of the states and the moves between them. Add it only after a yes, between Goal and Acceptance criteria. If the draft has no such section, the rules below don't apply.

````markdown
## States

```mermaid
stateDiagram-v2
    [*] --> Basket
    Basket --> Payment: Check out
    Payment --> Basket: Go back
    Payment --> Confirmed: Pay
    Confirmed --> [*]
```

Unchanged: Basket to Payment (Check out), Payment to Basket (Go back)
````

- It is part of the draft, so the cold-read reads it and the user approves it.
- Write it as a Mermaid `stateDiagram-v2` block. Name states and moves as a user sees them, with no names from the code.
- A move is an arrow with a label. An arrow from or to `[*]` without a label only marks a start or an end, and needs no criterion. Give every other arrow a label.
- List the moves that this item does not change in one line under the diagram that starts with `Unchanged:`. Leave the line out if there are none.
- Each move that this item adds or changes must be covered by an acceptance criterion. Before the cold-read, and again before you ask for approval in step 5, name each move that no criterion covers. For each one, the user adds a criterion, takes the move out, or says that this item does not change it. In the last case, add it to the `Unchanged:` line.

## 4. Cold-read

A reader with no memory of the conversation checks whether the draft makes sense alone. It is required for a new feature. For a small fix, offer it, and wait for the answer before step 5. The user can always skip it, but only the user: never write that they skipped it before they have.

Use the tool named by `cold_read`:

| Setting | What to do |
|---|---|
| `superpowers` | If Superpowers did the interview and its builder check already ran on this design, accept that result, but only if the text it read already had these acceptance criteria and limits, with the same checks, these non-goals, and the same `## States` section, if either has one. Otherwise find `builder-check-prompt.md` in the folder of the Superpowers skill `brainstorming`, fill in the domain and the draft's path, and give that prompt to a fresh subagent. |
| `egm` | Find `agents/comprehension.md` and `agents/implementation_readiness.md` in the `egm` plugin. EGM hides its skills from the agent, so look on disk, where this host keeps its plugins (Claude Code: `~/.claude/plugins/cache`). Start two fresh subagents, one for each file. Tell each to read its file and apply it to the draft, with Mode `REVIEW`, the draft's path as `ActiveScopeFiles`, the project root as `RelativeRoot`, and no `Target Standard`. |
| `manual` | Show the draft's path and wait. The user runs any reviewer they like, such as `/egm:egm-review <path>` or a fresh session, and brings back what it found, or says to go on. |
| `none` | Skip it. |

If the setting is missing, use `superpowers` or `egm`, whichever is found first, else `manual`.

- Give a subagent the paths and read access to the repo, never the conversation or your own summary. Do not use a kind of subagent that inherits the conversation.
- If the tool is missing, its files are not found, or the host has no subagents, say so and use `manual`. Never improvise a cold-read.
- For a large or risky spec, also suggest that the user runs `/egm:egm-review <path>`, whatever the setting.

Then sort what comes back:

- **You already know the answer** from the user or the project: put it in the draft.
- **Only the user can answer it:** ask them before step 5, not along with it, so that the text they approve is final. If they don't know either, it goes under Open questions.
- **It is about how to build it:** leave it out. That is for whoever builds it.

If the fixes added, removed or changed an acceptance criterion, a limit, a non-goal or the `## States` section, do the cold-read again, at most two rounds in all. A `Check:` line counts as part of its criterion or limit, so a changed check means another cold-read. End the draft with a line saying what was done, such as `Cold-read: superpowers, 1 round` or `Cold-read: skipped by the user`.

## 5. Approve, then save

1. If this is a new session since the draft was written, do step 1 again and compare the draft with the item first. Do not show the draft while a new or changed acceptance criterion or limit has no `Check:` line. Do not show it while a move that this item adds or changes is not covered by a criterion either. Show the title and the full draft, not a summary. For a new item, add where it will go. For an existing one, say what changes; its title stays as it is. If an open question has to be answered before the work can start, point it out.
2. Ask for approval. Wait for a clear yes. It covers saving the item too, so don't ask again for that. An approval given during the interview does not count, because the user had not seen this text. If they ask for changes, or approve with changes, make them and show the draft again.
3. Save it:
   - Put the title always in single quotes, with each `'` in it written as `'\''`. In double quotes the shell would run parts of it.
   - **New item:** `mts.py create --title 'TITLE' --body-file DRAFT --execute`, with `--parent ID` for a child. Create the parent first.
   - **Existing item:** run `mts.py show ID` again. If its text has changed since step 1, stop and tell the user. Otherwise run `mts.py update ID --body-file DRAFT --execute`. If its `plan` is empty, nothing changed, so there is nothing to commit.
4. If the tracker is `files`, commit only the track file and leave every other change alone, including staged ones: `git add -- FILE`, then `git commit -m 'Add spec T-0001: TITLE' -- FILE` ("Update spec" for an existing item). `mts.py` gives the file in `url`. If the current branch is the default branch, ask before committing; you can ask this together with the approval. If git refuses, for example because the folder is ignored, say that the item is saved but not committed, and show the error. Do not force it. Do not push.
5. Give the user the item's ID and link, list any open questions, and say that `mts-start ID` begins the work. Then stop.
