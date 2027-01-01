---
name: mts-setup
description: Use when a project needs to be set up for Made-to-spec, when an mts skill or mts.py says there is no .made-to-spec.yml, or when the user wants to change the tracker, done policy, interview tool, cold-read tool or verify skill, or add product, feature, architecture or quality documents.
---

# Set up Made-to-spec

Sets a project up to keep its specs in one tracker: Linear, GitHub Issues, or Markdown files in the repo. Safe to run again: it changes only what is missing or different.

Ask with the host's question tool if it has one, otherwise in plain text. Ask only what you can't find out yourself, and offer your best guess as the default.

`mts.py` below means `python3` with the absolute path of `../../scripts/mts.py`, counted from this file's folder. Run it from the project root. If the script is not there, the plugin was not installed whole: stop and say so.

## 1. Look first

- Find the project root (`git rev-parse --show-toplevel`). If the folder is not a Git repo, ask before going on.
- Run `git status --short` and keep the result, to tell your changes from the user's in step 6.
- Read `.made-to-spec.yml` if it exists. Then this is a change to an existing setup: show the settings, ask what to change, and use only the parts of step 2 that apply. If the tracker is changing, read "Changing the tracker" there first.
- Look for documents that already do the job of those in step 5, under any name or folder.

## 2. Settle the settings

Ask for the tracker, then only what that tracker needs. Suggest the one the project already seems to use; if you can't tell, suggest `files`.

| Tracker | Also needs | How to find it |
|---|---|---|
| `linear` | `--linear-team`, the team's exact name | List the teams if Linear is connected, then the chosen team's states. If it has no "In Review" or "Blocked", but has that state under another name, pass `--state-in-review` or `--state-blocked` with that name. |
| `github` | `--github-repo owner/name` | `git remote -v` |
| `files` | nothing | Items go in `docs/tracks`. Pass `--tracks-dir` only if the user wants another folder. |

Then the done policy:

- `explicit` (default): an item is done when the user says so.
- `on-merge`: an item can be done once its PR is merged.

Then the tools. Look at the skills this host lists, and show the user which of these are installed:

| Setting | Values, in order of preference | Installed if you can see |
|---|---|---|
| `--interview` | `grilling` | the skill `grilling` |
| | `superpowers` | the Superpowers skill `brainstorming` |
| | `agy-grill-me` | the host is Antigravity, where `/grill-me` is built in |
| `--cold-read` | `superpowers` | the Superpowers skill `brainstorming`, with a file `builder-check-prompt.md` in its folder on disk |
| | `egm` | the file `agents/comprehension.md` in an installed `egm` plugin. EGM hides its skills from the agent, so look on disk, where this host keeps its plugins (Claude Code: `~/.claude/plugins/cache`) |
| | `manual` | always available: the user runs a reviewer of their choice |

Suggest the first one that is installed. For the interview, suggest `none` if none is. Both settings also accept `none`. They are shared by everyone who works on the project, on every host, so mention it if the choice only works on this one, as `agy-grill-me` does.

If the user wants a tool that is missing, give the command for the host they are on. For T3 Code, use the row for the provider it runs. The user runs or approves each install. New skills usually appear only in a new session.

| Tool | Claude Code | Antigravity |
|---|---|---|
| `grilling` | `claude plugin install mattpocock-skills@claude-plugins-official` | `npx skills@latest add mattpocock/skills --skill grilling -a antigravity -g` |
| `superpowers` | `claude plugin install superpowers@claude-plugins-official` | `agy plugin install https://github.com/obra/superpowers` |
| `egm` | `claude plugin marketplace add google/elephant-goldfish-model`, then `claude plugin install egm@egm` | `agy plugin install https://github.com/google/elephant-goldfish-model` |

Then ask whether the project has a skill that drives its software, such as one that opens the app and clicks through it. `mts-close` uses it to do the steps that a check asks for. Take its name for `--verify`. If the user wants to do the steps by hand, that is `manual`. If the user names no skill, suggest `none`. This setting is shared by everyone who works on the project, on every host.

Pass `--verify` only for a skill's name or `manual`, or to change a value that is already set. Leaving it out means `none`. Before you write one, say that everyone on the project needs Made-to-spec 0.1.2 or later, because older versions refuse a config that has it.

## 3. Write the setup

1. Run `mts.py init` with the new or changed settings as flags. This only prints the plan. Show it to the user.
2. When they approve, run the same command with `--execute`.

It writes `.made-to-spec.yml`, puts five rules in `AGENTS.md` between markers, adds `@AGENTS.md` to `CLAUDE.md`, and creates any missing labels on the tracker (on Linear, only when `LINEAR_API_KEY` is set). It keeps all other text in those files. Don't make these edits by hand; if it refuses, tell the user why.

**Changing the tracker:** items are not moved, and the mts skills stop seeing the old ones. Before step 1, list the old tracker's items (`mts.py list`, or `../../docs/linear-mcp.md` for Linear with no `LINEAR_API_KEY`), show the items that are not `done` or `cancelled`, and ask whether to switch anyway. Pass `--change-tracker` only after the user confirms; without it, `init` refuses.

## 4. Check access

**GitHub, files, or Linear with `LINEAR_API_KEY` set:** run `mts.py list`. If it fails, show the error and help fix it before going on.

**Linear with no `LINEAR_API_KEY`:** this is fine, and `init` prints a note about it. Don't run `mts.py list`, which needs the key. Read `../../docs/linear-mcp.md` and list the team's issues through the Linear MCP server instead. If the team has no In Review or no Blocked state, and no setting names one, look for the label that stands in for it, and offer to create it if it is missing.

**Linear with done policy `explicit`:** tell the user that Linear's own GitHub integration can move an issue to Done when a PR merges. To stop that, they set "On PR or commit merge" to no action in the team's workflow settings in Linear.

## 5. Offer the optional documents

These give later specs something to check against. None is required. Offer them one at a time, leaving out any whose job is already done by a file you found in step 1; tell the user which file that is. If the user names the ones they want, or declines them all, follow that and stop offering.

| File | What it says |
|---|---|
| `docs/product.md` | who it is for, what it does, what it will not do |
| `docs/features.md` | the main features as a user sees them, and how to reach each one |
| `ARCHITECTURE.md` | the main parts, how they connect, where things live |
| `docs/adr/` | one short file per decision: the choice, the reason, the date |
| `CONTRIBUTING.md` | how to set up, test, and submit a change |
| `docs/quality.md` | limits that can be measured: security, performance, accessibility and others |

For each one the user wants:

1. Never overwrite an existing document. If the file is there after all, leave it alone and create nothing.
2. Write a short outline, about a page at most, from what the repo shows and what the user tells you. Ask one round of questions about what matters most and you can't find. Write "Not decided" for anything still open; do not make up a goal, limit or decision.
3. Show it, and save it once the user approves.

In `docs/quality.md`, write each limit with a number or a yes-or-no condition, and under it a line that starts with `Measure:` and says what to run to get the result:

```markdown
- What is limited, and the number or condition it has to meet.
  - Measure: what to run to get the result.
```

- If the user gives no measure for a limit, write `Measure: not measured`.
- If the user gives no number or condition, write "Not decided" in its place.
- Never make up a measure, a number or a condition.

If the project already has `docs/quality.md`, or a document that does its job, never change it. Read it and tell the user which of its limits have no measure, and which have no number or condition. `Measure: not measured` counts as no measure. Do this even if the user wants none of the documents.

In `docs/features.md`, write one entry for each main feature, as a user sees it. Leave out the small ones, so that it stays about a page:

```markdown
- **The name that users see**
  - Reach it: how a user gets there.
  - Works when: what to look at to know that it works.
```

## 6. Finish

Do not commit. List every file you created or changed, compared with step 1, and tell the user to review and commit them. Say what is still open: tools to install, access to fix, the Linear setting, items left on an old tracker. For a new setup, say that `mts-spec` writes the first spec.
