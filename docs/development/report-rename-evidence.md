# Evidence for a path-only report rename

Issue #1341 asks how to distinguish a reviewed rename from an unapproved
loss of report evidence. The existing retirement register binds one departing
path to its last committed SHA-256, disposition and follow-up. It cannot
identify a replacement file or prove that it arrived unchanged.

Use a separate review record for each rename. The offline reference checker
is `scripts.maintenance.report_rename_evidence.verify_rename`. It accepts
the repository root, independently selected base and head commit IDs, an
`Approval` and the reviewed destination structure contract. It raises
`ValueError` if the evidence fails. A successful check has no effect on
the worktree guard, retirement register, hooks or runtime naming.

## Review boundary

A trusted reviewer or CI integration must obtain an approving review directly
from this repository, verify that it is current, undismissed and from an
authorized maintainer, and check that it explicitly covers the following
record. A link alone cannot establish authority. Keep the review outside
the submitted tree so its head ID can identify the exact reviewed commit.

| Field | Required evidence |
| --- | --- |
| base, head | Full Git commit IDs for the reviewed comparison |
| source, destination | Exact distinct paths under reports, with the destination classified |
| sha256 | Lowercase SHA-256 of the original committed bytes |
| reviewer, review | Verified reviewer login and repository PR review permalink |

The checker reads both trees with literal path matching. Only the old path
may exist at base and only the new path at head. Both must be ordinary
non-executable files with identical blob bytes. A change of line endings,
a copy, a deletion, a replacement of an existing file or a stale digest fails.
A new head requires fresh review. No historic path enters a runtime registry.

Any future policy integration must still inspect every other change, match
each approval once, reject overlapping pairs, and run the ordinary destination
and retirement checks. An approval for one pair cannot justify another
deletion. This proposal leaves the current relocation guard in place.
