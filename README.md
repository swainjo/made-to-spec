# Made-to-spec

Agent skills that turn a request into a clear spec in your tracker, then check the finished work against it. How the work gets built is up to you and your tools.

**Status:** in development. Nothing to install yet.

## Planned for v0.1

- **Hosts:** Antigravity, Claude Code and T3 Code.
- **Trackers:** Linear, GitHub Issues, or Markdown track files in your repo. One per project.
- **Skills:** `mts-setup`, `mts-spec`, `mts-start` and `mts-close`.

## Development

The tracker script is `scripts/mts.py`. It needs Python 3.9 or later. GitHub Issues also needs the [`gh`](https://cli.github.com) command, signed in, and Linear needs `LINEAR_API_KEY`. To run the tests:

```bash
uv run --no-project --with pytest pytest -q
```

## License

Apache-2.0. See [LICENSE](LICENSE).
