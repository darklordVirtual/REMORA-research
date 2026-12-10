# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Server-side derivation and binding of authority dependencies (X-22; opt-in).

Builds on the pure core ``remora.policy.authority_dependencies``. This module derives the
requirement a call rests on from facts the server holds (tool, proposer, approvers, evidence
resolution used, policy bundle in force, the deployment's declaration of which tools rest on the
proposer's mandate). Nothing in a request can add or remove a clause.

A proposer is a dependency only where the deployment declares the action rests on the proposer's
mandate. That declaration is the deployment's assertion; REMORA does not verify it. Being a proposer
is not by itself an authority, so the default requirement does not contain the proposer.

``dependency_refusal`` is pure: the caller supplies the validity reader, so the authoritative source
(revocation store, policy bundle hash, evidence register) is chosen where the state lives.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from remora.policy.authority_dependencies import (
    Dependency,
    DepKind,
    Requirement,
    clause,
    requirement,
    requirement_digest,
    unmet_clauses,
)

__all__ = ["ALTERED", "UNMET", "WILDCARD", "bound_requirement", "dependency_refusal",
           "derive_requirement", "principal_ref"]

ALTERED = "authority_requirement_changed"
UNMET = "authority_dependency_unmet"
WILDCARD = "*"


def principal_ref(principal: str) -> str:
    return f"principal:{principal}"


def derive_requirement(*, tool_name: str, proposer: str | None, approver: str | Iterable[str] | None,
                       evidence_binding: dict[str, str] | None, policy_hash: str,
                       mandate_tools: frozenset[str]) -> Requirement:
    """The requirement for one call. One clause per approver (all approvers are needed), one for the
    proposer's mandate only when declared, one for the evidence resolution only when one was used,
    one for the policy bundle in force."""
    clauses = []
    approvers = [approver] if isinstance(approver, str) else list(approver or ())
    for name in approvers:
        if name:
            clauses.append(clause(Dependency(DepKind.AUTHORITY, principal_ref(name))))
    if proposer and (WILDCARD in mandate_tools or tool_name in mandate_tools):
        clauses.append(clause(Dependency(DepKind.AUTHORITY, principal_ref(proposer), "mandate")))
    if evidence_binding:
        clauses.append(clause(Dependency(
            DepKind.EVIDENCE, f"resolution:{evidence_binding['record_id']}",
            evidence_binding.get("digest", ""))))
    clauses.append(clause(Dependency(DepKind.POLICY, "policy_bundle", policy_hash)))
    return requirement(*clauses)


def bound_requirement(req: Requirement) -> dict[str, Any]:
    """The record stored with the approval: the digest and the dependencies it covers."""
    return {
        "digest": requirement_digest(req),
        "dependencies": sorted(
            ({"kind": d.kind.value, "ref": d.ref, "version": d.version} for c in req for d in c),
            key=lambda x: (x["kind"], x["ref"], x["version"])),
    }


def dependency_refusal(req: Requirement, is_valid: Callable[[Dependency], bool], *,
                       bound_digest: str | None) -> str | None:
    """None when the call may proceed, else the reason. A requirement that is not the one bound at
    approval is refused first; then any clause with no valid alternative. ``bound_digest`` None means
    nothing was bound (the token path): validity only."""
    if bound_digest is not None and requirement_digest(req) != bound_digest:
        return ALTERED
    return UNMET if unmet_clauses(req, is_valid) else None
