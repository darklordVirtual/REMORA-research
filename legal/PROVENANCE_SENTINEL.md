# Provenance Sentinel

Use only public or explicitly authorized source material. Never execute inspected third-party code. Record both source revisions and license terms at those revisions. Similarity is a review signal, not a finding of infringement.

## Reproducible operation

From a trusted REMORA checkout with dependencies installed:

```sh
python scripts/provenance_register.py --write --snapshot HEAD --out /tmp/remora-snapshot.json
python scripts/provenance_register.py --compare /tmp/authorized-source --register /tmp/remora-snapshot.json --json
```

Preserve the generated snapshot and report in an access-controlled append-only evidence store. Record target repository URL, full commit, retrieval time, tool revision, coverage, exclusions, and reviewer disposition. Exit 1 indicates a similarity flag, not a failed license check. Other errors or unavailable sources are incomplete coverage. Do not publish private source or fingerprints.

## Coverage

The existing structural method is Python token winnowing, not AST or cross-language equivalence. Exact hashes and identifier matches can supplement it. JSON/YAML canonical comparisons and language-specific AST methods require independent calibration before alert thresholds are adopted. Preserve historical registers and use the same review standard for incoming third-party material.

## Release gate

Before declaring the sentinel operational, verify regression tests, snapshot reproduction, report persistence, scheduled execution and notification delivery. Regenerate the existing code register using the documented repository procedure. Do not mark untested capabilities complete.
