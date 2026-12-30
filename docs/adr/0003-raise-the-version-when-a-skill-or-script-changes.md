# Raise the version when a skill or script changes

Date: 2026-12-30
Item: MTS-14

## Decision

A change to a skill or a script is released under a new version number. The version is the same in `plugin.json`, `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`.

## Reason

Installs never pick up a changed skill or script that keeps the same version.

`test_versions_match` in `tests/test_repo.py` checks that the three numbers match. It does not check that they went up.
