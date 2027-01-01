# Made-to-spec

Agent skills that turn a request into a clear spec in your tracker, then check the finished work against it. How the work gets built is up to you and your tools.

**Status:** v0.1 is released. See [what has been tested](docs/host-trials.md).

## What it does

| Skill | What it does |
|---|---|
| `mts-setup` | Sets a project up: which tracker, who decides that work is done, and which tools to use for interviews and reviews. |
| `mts-spec` | Turns a request into an approved spec, saved as an item in your tracker. |
| `mts-start` | Marks the item in progress and hands it to whatever builds it: this session, another tool or a person. |
| `mts-close` | Checks the finished work against each acceptance criterion, records the evidence, and sets the state. |

It works in Antigravity, Claude Code and T3 Code. Each project uses one tracker: Linear, GitHub Issues, or Markdown files in the repo.

## Install

You need Python 3.9 or later, and git.

**Claude Code**

```bash
claude plugin marketplace add swainjo/made-to-spec
```

```bash
claude plugin install made-to-spec@made-to-spec
```

**Antigravity**

```bash
agy plugin install https://github.com/swainjo/made-to-spec
```

**T3 Code** with Claude uses the plugins you installed for Claude Code. With Antigravity it needs one more step, because T3 Code 0.1.13 does not load installed Antigravity plugins ([known bug](https://github.com/pingdotgg/t3code/issues/28116)). Use Antigravity in T3 Code once, install Made-to-spec for Antigravity as above, then link it:

```bash
for d in ~/.t3/userdata/providers/antigravity/*/config; do mkdir -p "$d/plugins" && ln -s ~/.gemini/config/plugins/made-to-spec "$d/plugins/"; done
```

Link `superpowers`, `mattpocock-skills` or `egm` (elephant-goldfish-model) the same way if you use them. This has been tested on macOS only.

Start a new session afterwards, so that the skills load.

### Your tracker

- **GitHub Issues:** install the [`gh`](https://cli.github.com) command and sign in.
- **Linear:** connect Linear's MCP server to your agent, for example with its Linear plugin or connector. You don't need an API key. If you do set one in `LINEAR_API_KEY`, the script talks to Linear directly, but that has only been tested against a stand-in for Linear.
- **Markdown files:** nothing to set up.

### Interview and review tools

Made-to-spec doesn't bring its own. It uses ones you already have, and works without them:

- **Interview:** [`grilling`](https://github.com/mattpocock/skills), [Superpowers](https://github.com/obra/superpowers) brainstorming, or Antigravity's built-in `/grill-me`.
- **Cold-read**, where a reader with no memory of the conversation checks that the spec makes sense alone: Superpowers, Google's [elephant-goldfish-model](https://github.com/google/elephant-goldfish-model), or any reviewer you run yourself.

`mts-setup` shows which ones you have, and how to install the others.

### Running your software

`mts-close` proves what your software does by running it, not by reading the code. It runs commands and tests itself. Some checks need steps in the running software, such as opening a page and clicking a button. The setting `verify` in `.made-to-spec.yml` says who does those:

| `verify` | Who does the steps |
|---|---|
| the name of a skill | The agent, with that skill. Use one that drives your software. |
| `manual` | You. The agent shows you the steps and records what you saw. |
| `none`, or not set | The agent, with whatever it has. |

Everyone on the project needs version 0.1.2 or later before you set it.

## Use

Ask your agent in plain words, or name the skill:

1. "Set up made-to-spec in this project." Once per project.
2. "Use mts-spec: sailors want a weekly view of the tides." Answer the questions, then approve the text.
3. "Start #1 and build it." To have another tool build it, say so: "Start #1, Codex will build it." You get a prompt to paste.
4. "Close #1." The agent runs this itself when it finishes the work. Run it again after you merge.

Nothing reaches `done` just because an agent says so. With the `explicit` policy, you say it is done. With `on-merge`, merging the PR does.

### How often work passes

`scripts/mts.py stats` counts the checks that `mts-close` recorded, and changes nothing. Ask your agent to "run mts.py stats from made-to-spec", which also works for Linear without an API key. It prints:

| Count | What it means |
|---|---|
| `items_checked` | Items that were checked at least once. |
| `first_check_passed` | Items whose first check had no "not met" row. Rows that were "not verifiable" don't stop an item from counting here. |
| `checks` | All recorded checks, including repeats. |
| `rows` | The results in each item's newest check: `met`, `not_met` and `not_verifiable`. |
| `unreadable` | Checks whose table of results is missing or unclear. They count in `items_checked` and `checks`, but never as passed, and add nothing to `rows`. |

Only comments with an `mts-checked:` line count. Before version 0.1.5, a failed check could be recorded without that line. So `first_check_passed` can be too high for items checked before then.

To count from a file instead of the tracker, use `--items FILE`. The file holds a JSON list of items, each as `mts.py show ID --comments` prints it.

## Development

The tracker script is `scripts/mts.py`. It uses only Python's standard library. To run the tests:

```bash
uv run --no-project --with pytest pytest -q
```

## Credits

- [Conductor](https://github.com/gemini-cli-extensions/conductor): this project grew out of [a fork of it](https://github.com/swainjo/conductor).
- Google's [elephant-goldfish-model](https://github.com/google/elephant-goldfish-model): the idea of having a spec read by someone with no memory of how it was written.
- [Matt Pocock's skills](https://github.com/mattpocock/skills): the `grilling` interview.
- [Superpowers](https://github.com/obra/superpowers): the brainstorming interview and the builder check.

## License

Apache-2.0. See [LICENSE](LICENSE).
