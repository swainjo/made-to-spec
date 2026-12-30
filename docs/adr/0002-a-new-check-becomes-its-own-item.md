# A new check becomes its own item

Date: 2026-12-30
Item: MTS-14

## Decision

When `mts-close` finds that a decision or an earlier miss needs a check, it offers a new item for it. After a yes, `mts-spec` writes that item, with its own approval. `mts-close` never creates the item itself, writes the check, or changes code or configuration.

## Reason

`mts-close` judges the work and never changes it. A new check deserves its own spec and approval.
