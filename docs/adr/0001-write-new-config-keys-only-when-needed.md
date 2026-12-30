# Write new config keys only when they are needed

Date: 2026-12-30
Item: MTS-13

## Decision

When a version of Made-to-spec adds a key to `.made-to-spec.yml`, the key is optional, and leaving it out means its default. `mts-setup` writes the key only when the user picks something other than the default, or changes a value that is already set. Before it writes one, it says which version everyone on the project needs.

## Reason

`.made-to-spec.yml` is shared by everyone on the project, but each person updates Made-to-spec in their own time. `mts.py` refuses a config with a key it does not know, so one new key stops it for everyone on an older version. Writing the default would cause that and gain nothing.

The first key under this rule is `verify`, added in 0.1.2. Leaving it out means `none`.
