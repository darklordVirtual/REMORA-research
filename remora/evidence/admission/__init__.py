# SPDX-License-Identifier: BUSL-1.1
"""Evidence admission layer (CoSAI §7.4) — public surface.

Clauses C1–C6 come from the unapproved CoSAI WS4 *Agent Containment* draft,
§7.4, revision 84604125 (2026-10-01); they are not REMORA's. Authors and
status: docs/design/evidence-admission-v1.md, "Source and attribution".

Deliberately small: five typed records, the trust configuration, the
admission report, and three operations. No authority.
"""
from remora.evidence.admission.admission import (
    FACT_NAMES,
    EvidenceAdmission,
    TrustConfig,
    admit_evidence,
    process_evidence_payload,
    processing_failure,
)
from remora.evidence.admission.models import (
    CoverageAttestation,
    CoverageState,
    EstablishmentStatus,
    InvocationBindingProof,
    KnownGap,
    ManifestTrust,
    ObservationVantage,
    PriorCommitment,
    ProcessingStatus,
    ProducerCapabilityManifest,
    VantageIndependence,
)
from remora.evidence.admission.reasons import REASON_CODES

__all__ = [
    "FACT_NAMES",
    "REASON_CODES",
    "CoverageAttestation",
    "CoverageState",
    "EstablishmentStatus",
    "EvidenceAdmission",
    "InvocationBindingProof",
    "KnownGap",
    "ManifestTrust",
    "ObservationVantage",
    "PriorCommitment",
    "ProcessingStatus",
    "ProducerCapabilityManifest",
    "TrustConfig",
    "VantageIndependence",
    "admit_evidence",
    "process_evidence_payload",
    "processing_failure",
]
