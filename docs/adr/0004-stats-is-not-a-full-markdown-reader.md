# `stats` is not a full Markdown reader

Date: 2027-01-01
Item: MTS-16

## Decision

The counts of `mts.py stats` must be right for a comment in the form that `mts-close` writes: one plain Markdown table with a plain `Result` header. For any other table `stats` does its best, and a miss there is not a fault.

## Reason

Four checks of MTS-16 found ever rarer tables that `stats` lost, for example a table in raw HTML between two backticks. The last ones don't occur in comments that `mts-close` writes.
