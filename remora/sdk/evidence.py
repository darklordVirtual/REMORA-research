# SPDX-License-Identifier: BUSL-1.1
"""Read-only evidence admission and offline verification for integrators.

The admission names come from ``remora.evidence.admission`` and load on first
use, so importing this module (or ``remora.sdk``) stays small
(``tests/test_import_cost.py``). ``verify_grant_signature`` rebuilds the
signed bytes with the key-free ``remora.crypto.grant_payload`` and never
imports ``remora.enforcement``: the agent zone must not reach the modules
that read PDP or lease signing material (RMR-CR-002,
``scripts/check_credential_topology.py``).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from remora.evidence.admission import (
        CoverageAttestation, CoverageState, EstablishmentStatus, EvidenceAdmission,
        InvocationBindingProof, KnownGap, ManifestTrust, ObservationVantage,
        PriorCommitment, ProcessingStatus, ProducerCapabilityManifest, TrustConfig,
        VantageIndependence, admit_evidence, process_evidence_payload,
    )

__all__ = [
    "CoverageAttestation", "CoverageState", "EstablishmentStatus", "EvidenceAdmission",
    "InvocationBindingProof", "KnownGap", "ManifestTrust", "ObservationVantage",
    "PriorCommitment", "ProcessingStatus", "ProducerCapabilityManifest", "TrustConfig",
    "VantageIndependence", "admit_evidence", "process_evidence_payload",
    "verify_grant_signature",
]
_ADMISSION_NAMES = frozenset(__all__) - {"verify_grant_signature"}


def __getattr__(name: str) -> object:
    if name in _ADMISSION_NAMES:
        from remora.evidence import admission

        return getattr(admission, name)
    raise AttributeError(f"module 'remora.sdk.evidence' has no attribute {name!r}")


def verify_grant_signature(
    grant: Mapping[str, Any], *, public_key: str, revoked: Iterable[str] = (),
) -> bool:
    """Check a v3 grant's signature against an independently supplied key.

    ``True`` means authorship is verified: ``public_key`` signed exactly
    these fields in REMORA/POLICY-GRANT/v3, and the grant's kid is not in
    ``revoked``. It does not mean the grant is usable: expiry, invocation
    binding, audience and single use belong to the live redeemer and are
    not checked here. No process signing configuration is consulted.
    Anything malformed, unsigned, not v3, revoked or signed by another key
    returns ``False``.
    """
    from remora.crypto import ALGORITHM, Signature, SignatureDomain, VerificationKey, verify
    from remora.crypto.grant_payload import FORMAT_V3, grant_payload_from_mapping

    try:
        if grant.get("format") != FORMAT_V3 or grant.get("is_signed") is not True:
            return False
        kid, value = grant.get("kid"), grant.get("signature")
        if not isinstance(kid, str) or not isinstance(value, str) or not value:
            return False
        payload = grant_payload_from_mapping(grant)
        domain = SignatureDomain.POLICY_GRANT_ASYMMETRIC
        key = VerificationKey.from_text(public_key, {domain})
        signature = Signature(ALGORITHM, domain.value, kid, value)
        return verify(domain, payload, signature, [key], revoked=tuple(revoked)).ok
    except (TypeError, ValueError, AttributeError):
        return False
