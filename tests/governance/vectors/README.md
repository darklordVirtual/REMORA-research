# Mandate statement and action authorization vectors

`mandate-vectors.json` and `mandate-vectors-grant-bound.json` are copied unchanged from
[agentic-datacenter](https://github.com/agentic-datacenter/agentic-datacenter/tree/main/docs/reference),
at tag `benchmark-v1.7` and the commit that added the second file. Their licence, which covers these two files only, is in
`legal/THIRD_PARTY_NOTICES.md`. `tests/governance/test_mandate_statements.py`
holds `remora.governance.mandate_statements` to every query in them.

`action-authorization-vectors.json` is copied unchanged from the same directory of agentic-datacenter at commit `3fa54117e23e` (rule: ADR 0049). Its licence is the same MIT licence, recorded in `legal/THIRD_PARTY_NOTICES.md`. `tests/governance/test_action_authorizations.py` holds `remora.governance.action_authorizations` to every query in it.

All three imported JSON files retain their original MIT terms. When distributing
them separately, include the original copyright and permission notice from
[Third-Party Notices](../../../legal/THIRD_PARTY_NOTICES.md#agentic-datacenter-mandate-statement-and-action-authorization-vectors).
Do not add a REMORA BUSL notice to these payloads or change their bytes.
