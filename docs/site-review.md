# Site review and evidence diagnostics

This additional review runs at the shared lease dispatch boundary. By default
REMORA_SITE_REVIEW is off. Existing approval, grant and budget checks continue
to apply. Use required for a deployment with an authoritative provider. An
unknown mode or unavailable provider refuses dispatch. The check can occur
after a grant has been consumed. A refusal does not restore a grant.

At startup set servers.execution_api.site_review_provider in every serving
and dispatch process to a trusted callable taking (ReviewSubject, now) and
returning SiteReview from remora.governance.site_review. Load the exact
tenant, principal, proposal, tool and call hash from the deployment record.
Source current votes, expiry, rules, target, amount and approval caps from
that record. Never accept a review snapshot from the caller. Use one
consistent snapshot. Re-evaluate at each dispatch. Required sites must
supply SiteMandate for delegated tools. None means no local mandate requirement.
A site mandate needs an explicit boolean for each signed statement ID.
New or missing decisions require a fresh snapshot. No implicit delegation
decision is inferred from the caller. Deny overrides, quorum and amount
coverage must all agree before ordinary execution continues. This is an
additional veto. It does not atomically reserve a cap, replace the existing
single-use authorization, or attest the provider. The site owns the data
source and its freshness. The subject's principal is the proposer of the call,
also on the review, worker and lease routes, where someone else dispatches.
The call hash covers the arguments as proposed, before flow handles are
resolved. The local tests drive the accepted-token route and the dispatch
boundary with a reviewer dispatching another agent's call.

The evidence_metrics module accepts a trusted single-scope snapshot for
partial log analysis, half-open version coverage, fault-trimmed readings,
completion ratios and retention comparisons. UNKNOWN is inconclusive.
No result authorizes execution. The live idempotency store retains completed
keys permanently. A finite horizon is an explicit offline comparison only.

Run python -m pytest tests/test_governance_evidence_metrics.py
tests/test_site_review_dispatch.py as one command from the repository root.
