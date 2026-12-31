#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Check and re-verify PyPI publish attestations behind EXTERNAL_ADOPTION events.

provenance/attestations/external-pypi-v1.json lists, per ledger event, the
wheel whose PyPI publish attestation corroborates that event: digest, Trusted
Publisher, attested source commit and transparency-log entry.

Default mode is offline and runs in CI. It checks that every entry names an
existing ledger event, that the event's note repeats the wheel digest, the
attested source commit and the log index, and that an event pinned to a commit
is pinned to the attested one. It proves nothing about PyPI or Sigstore.

``--online`` re-derives everything from public services: it downloads each
wheel from PyPI, checks its SHA-256, fetches the attestation from PyPI's
integrity API, verifies it with pypi-attestations against the recorded
publisher, and compares the certificate's source commit and ref and the log
entry with the recorded values. By default it refreshes the Sigstore trust
root; ``--offline-trust-root`` uses the root bundled with the library instead.
Nothing is written to the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RECORD = Path("provenance/attestations/external-pypi-v1.json")
LEDGER = Path("provenance/EXTERNAL_ADOPTION.yaml")
SCHEMA_VERSION = "remora-external-pypi-attestations-v1"

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_HEX40 = re.compile(r"^[0-9a-f]{40}$")
# Fulcio certificate extensions (https://github.com/sigstore/fulcio/blob/main/docs/oid-info.md)
OID_SOURCE_DIGEST = "1.3.6.1.4.1.57264.1.13"
OID_SOURCE_REF = "1.3.6.1.4.1.57264.1.14"
OID_RUN_INVOCATION = "1.3.6.1.4.1.57264.1.21"


def offline_errors(record: dict, ledger: dict) -> list[str]:
    """Return deterministic errors for the record versus the ledger."""
    errors: list[str] = []
    if record.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")
    events = {e["id"]: e for e in ledger.get("events", [])}
    seen: set[tuple[str, str]] = set()
    for entry in record.get("entries", []):
        eid = entry.get("ext_id", "?")
        key = (entry.get("package", ""), entry.get("version", ""))
        if key in seen:
            errors.append(f"{eid}: duplicate entry for {key[0]}=={key[1]}")
        seen.add(key)
        if not _HEX64.match(entry.get("sha256", "")):
            errors.append(f"{eid}: sha256 is not 64 lowercase hex")
        if not _HEX40.match(entry.get("source_commit", "")):
            errors.append(f"{eid}: source_commit is not a full commit id")
        if not str(entry.get("filename", "")).startswith(
            entry.get("package", "").replace("-", "_")
            + "-"
            + entry.get("version", "")
            + "-"
        ):
            errors.append(f"{eid}: filename does not match package and version")
        event = events.get(eid)
        if event is None:
            errors.append(f"{eid}: no such EXTERNAL_ADOPTION event")
            continue
        note = event.get("note", "")
        for label, value in (
            ("wheel sha256", entry.get("sha256", "")),
            ("source commit", entry.get("source_commit", "")),
            ("log index", str(entry.get("rekor_log_index", ""))),
        ):
            if not value or value not in note:
                errors.append(
                    f"{eid}: ledger note does not repeat the {label} {value!r}"
                )
        pinned = event.get("source", {}).get("commit")
        if (
            pinned
            and "agent-evidence-vectors/blob/" in event["source"]["url"]
            and pinned != entry.get("source_commit")
        ):
            errors.append(
                f"{eid}: source.commit {pinned} is not the attested commit {entry.get('source_commit')}"
            )
    return sorted(set(errors))


def _der_utf8(raw: bytes) -> str:
    # Fulcio v2 extensions are DER UTF8String: tag 0x0c, short-form length.
    if len(raw) < 2 or raw[0] != 0x0C or raw[1] >= 0x80:
        raise ValueError("unexpected DER encoding in certificate extension")
    return raw[2 : 2 + raw[1]].decode("utf-8")


def _fetch(url: str, accept: str | None = None) -> bytes:
    request = urllib.request.Request(url, headers={"Accept": accept} if accept else {})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (fixed https hosts)
        return response.read()


def online_errors(record: dict, offline_trust_root: bool) -> list[str]:
    """Re-verify each entry against PyPI and Sigstore; return errors."""
    import base64
    import datetime as dt

    from cryptography import x509
    from pypi_attestations import Attestation, Distribution, GitHubPublisher

    errors: list[str] = []
    for entry in record["entries"]:
        eid, pkg, ver, fname = (
            entry["ext_id"],
            entry["package"],
            entry["version"],
            entry["filename"],
        )
        before = len(errors)
        meta = json.loads(_fetch(f"https://pypi.org/pypi/{pkg}/{ver}/json"))
        files = {f["filename"]: f for f in meta["urls"]}
        if fname not in files:
            errors.append(f"{eid}: {fname} not listed on PyPI")
            continue
        if files[fname]["digests"]["sha256"] != entry["sha256"]:
            errors.append(f"{eid}: PyPI lists a different sha256 for {fname}")
        with tempfile.TemporaryDirectory() as tmp:
            wheel = Path(tmp) / fname
            wheel.write_bytes(_fetch(files[fname]["url"]))
            if hashlib.sha256(wheel.read_bytes()).hexdigest() != entry["sha256"]:
                errors.append(
                    f"{eid}: downloaded {fname} does not match the recorded sha256"
                )
                continue
            prov = json.loads(
                _fetch(
                    f"https://pypi.org/integrity/{pkg}/{ver}/{fname}/provenance",
                    accept="application/vnd.pypi.integrity.v1+json",
                )
            )
            bundles = prov.get("attestation_bundles", [])
            if not bundles or not bundles[0].get("attestations"):
                errors.append(f"{eid}: PyPI returned no attestation for {fname}")
                continue
            pub = entry["publisher"]
            publisher = GitHubPublisher(
                repository=pub["repository"], workflow=pub["workflow"]
            )
            attestation = Attestation.model_validate(bundles[0]["attestations"][0])
            try:
                attestation.verify(
                    publisher, Distribution.from_file(wheel), offline=offline_trust_root
                )
            except Exception as exc:  # report every failure kind verbatim
                errors.append(
                    f"{eid}: attestation verification failed: {type(exc).__name__}: {exc}"
                )
                continue
        material = bundles[0]["attestations"][0]["verification_material"]
        cert = x509.load_der_x509_certificate(base64.b64decode(material["certificate"]))
        ext = {
            e.oid.dotted_string: e.value.value
            for e in cert.extensions
            if e.oid.dotted_string.startswith("1.3.6.1.4.1.57264.1.")
        }
        if _der_utf8(ext[OID_SOURCE_DIGEST]) != entry["source_commit"]:
            errors.append(f"{eid}: certificate source commit differs from the record")
        if _der_utf8(ext[OID_SOURCE_REF]) != entry["source_ref"]:
            errors.append(f"{eid}: certificate source ref differs from the record")
        if _der_utf8(ext[OID_RUN_INVOCATION]) != entry["run_invocation"]:
            errors.append(f"{eid}: certificate run invocation differs from the record")
        tlog = material["transparency_entries"][0]
        if int(tlog["logIndex"]) != entry["rekor_log_index"]:
            errors.append(f"{eid}: transparency log index differs from the record")
        integrated = dt.datetime.fromtimestamp(
            int(tlog["integratedTime"]), dt.UTC
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        if integrated != entry["rekor_integrated_time"]:
            errors.append(f"{eid}: transparency log time differs from the record")
        if len(errors) == before:
            print(
                f"[OK] {eid} {pkg}=={ver}: digest, attestation, commit {entry['source_commit'][:12]}, log {tlog['logIndex']}"
            )
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument(
        "--online", action="store_true", help="re-verify against PyPI and Sigstore"
    )
    parser.add_argument(
        "--offline-trust-root",
        action="store_true",
        help="with --online, use the Sigstore trust root bundled with the library",
    )
    args = parser.parse_args(argv)
    record = json.loads((args.root / RECORD).read_text(encoding="utf-8"))
    ledger = yaml.safe_load((args.root / LEDGER).read_text(encoding="utf-8"))
    errors = offline_errors(record, ledger)
    if not errors and args.online:
        errors = online_errors(record, args.offline_trust_root)
    for error in errors:
        print(f"[FAIL] {error}")
    if errors:
        return 1
    mode = (
        "online" + (" (bundled trust root)" if args.offline_trust_root else "")
        if args.online
        else "offline"
    )
    print(
        f"[PASS] external PyPI attestations ({mode}): {len(record['entries'])} entries"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
