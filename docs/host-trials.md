# Host trials

Before v0.1 is released, one full run of `mts-spec`, `mts-start` and `mts-close` has to pass on each host.

A run passes if:

- the skills loaded from the installed plugin;
- no second spec or plan file appeared in the repo;
- the item's ID is in the branch name, the commits and the PR;
- the item ended in the state its done policy allows.

## Results

| Host | Tracker | Done policy | Interview | Cold-read | Result |
|---|---|---|---|---|---|
| Claude Code 2.1.335 | GitHub Issues | `on-merge` | `grilling` | `superpowers` | Passed, 23 December 2026 |
| T3 Code 0.1.13 with Claude | Linear, through its MCP server with no API key | `explicit` | `superpowers` | `egm` | Passed, 23 December 2026 |
| Antigravity CLI 1.6 | Markdown files | `explicit` | `agy-grill-me` | `manual` | Passed, 24 December 2026 |
| T3 Code 0.1.13 with Antigravity | GitHub Issues | `on-merge` | `grilling` | `superpowers` | Not passed, 24 December 2026: the steps worked, but T3 Code did not load the plugin |

The first two runs used Made-to-spec at commit `ab2f78a` with Claude Opus 5.6. The two Antigravity runs used commit `8ede502` with Gemini models. All installs came from GitHub. The projects were small throwaway ones with a private GitHub repo each. Claude ran the trials and also played the user, so they show that the steps work, not how a person finds them.

## What happened

**Claude Code with GitHub Issues.** The request was one line: "sailors want a weekly view of the tides". The interview asked seven questions. After approval the spec became an issue, and the same session built it, opened a PR, checked it and moved the issue to `in-review`. It moved to `done` only after GitHub confirmed the merge.

**T3 Code with Linear.** The request was a clear error for a mistyped port. The cold-read took two rounds and led to clearer criteria, such as how to list several ports. `mts-close` showed each change to Linear and waited for approval before making it. It also offered to save one lasting decision, and saved it to `docs/adr/` after a yes. Merging the PR left the issue in review. It moved to Done only when the user said so.

**Antigravity with Markdown files.** The request was "a sailor wants to ask for just the next high tide". Only the user can start `/grill-me`, so the skill gave the line to type and waited. The cold-read was a separate reviewer of the user's choice. It found two gaps, and the draft was changed. The approved spec became `T-0001`, a track file. The item stayed in review after the merge, and moved to `done` only when the user said so.

**T3 Code with Antigravity and GitHub Issues.** The request was "a mistyped port name should give a clear error instead of a crash". It went through the interview, a cold-read by a subagent, approval, build, PR, check and merge, and the issue ended `done`. It still doesn't count as a pass. T3 Code did not offer the skills to the agent, which searched the disk and read their files there. Another session might not do that.

## Found along the way

- **T3 Code with Antigravity:** T3 Code runs Antigravity with settings of its own, and ignores plugins installed with `agy plugin install`. This is a [known T3 Code bug](https://github.com/pingdotgg/t3code/issues/28116).
- **Antigravity:** a run with no window (`agy -p`) can't ask for permission, so it stopped when it had to edit the draft in the temporary folder, and again when it had to push. The trial allowed those actions, and opening the PR, for that run only. A normal session should ask instead.
- **T3 Code:** the first draft said that the user had skipped the cold-read, before they had answered. The wording in `mts-spec` now rules that out. In the later T3 Code run with Antigravity, the agent asked and waited for the answer.
- **Claude Code:** `mts-close` did not offer to save lasting decisions, because the user had asked for no extra documents during setup.
- **T3 Code:** when the agent asks a question with buttons, it has to be answered in the app. T3's command line can't do it.
