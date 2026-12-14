#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Verify a research-key signature over a release or provenance manifest, offline.

    python scripts/verify_release_manifest.py MANIFEST SIGNATURE.json --public-key <hex|base64>
    python scripts/verify_release_manifest.py MANIFEST SIGNATURE.json --public-key-file key.pub

No public key register for maintainer research keys exists in this
repository yet, so the trusted key is always given explicitly. The check
needs no network and no signing material.

Order: domain, algorithm, key id, signature over the signed fields, then the
manifest digest against the file on disk. Exit codes:

    0  verified
    2  usage error or unreadable / malformed input
    3  bad signature (the signed fields were altered or another key signed)
    4  digest mismatch (signature valid, but the manifest file is not the one signed)
    5  wrong domain or unsupported algorithm
    6  unknown kid (the signature names a key other than the one supplied)

A valid signature shows that the holder of the supplied key signed these
manifest bytes. It does not show the build reproduces, that the listed
results regenerate, or that any result is correct.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_BAD_SIGNATURE = 3
EXIT_DIGEST_MISMATCH = 4
EXIT_WRONG_DOMAIN = 5
EXIT_UNKNOWN_KID = 6

NOT_VERIFIED = (
    "NOT verified: that the build or the manifest regenerates from source "
    "(reproduction), that any listed result is correct, that the key belongs "
    "to a published maintainer identity (no maintainer key is published in "
    "this repository yet), or anything about files the manifest does not list."
)


def verify_files(manifest: Path, record: dict[str, Any], public_key: str) -> tuple[int, str]:
    """Return (exit code, message) for ``record`` over ``manifest``."""
    from remora.crypto import ALGORITHM, Signature, SignatureDomain, VerificationKey, verify
    from sign_release_manifest import SIGNED_FIELDS, sha256_file, statement_bytes

    missing = [f for f in (*SIGNED_FIELDS, "signature") if not isinstance(record.get(f), str)]
    if missing:
        return EXIT_USAGE, f"signature file lacks string fields: {', '.join(missing)}"
    domain = SignatureDomain.PROVENANCE_MANIFEST
    if record["domain"] != domain.value:
        return EXIT_WRONG_DOMAIN, f"wrong domain {record['domain']!r}; expected {domain.value!r}"
    if record["alg"] != ALGORITHM:
        return EXIT_WRONG_DOMAIN, f"unsupported algorithm {record['alg']!r}; only {ALGORITHM}"
    key = VerificationKey.from_text(public_key, {domain})
    if record["kid"] != key.kid:
        return EXIT_UNKNOWN_KID, (f"unknown kid {record['kid']}; the supplied public key "
                                  f"has kid {key.kid}")
    sig = Signature(algorithm=record["alg"], domain=record["domain"], kid=record["kid"],
                    value=record["signature"])
    result = verify(domain, statement_bytes(record), sig, [key])
    if not result.ok:
        return EXIT_BAD_SIGNATURE, f"bad signature ({result.reason})"
    actual = sha256_file(manifest)
    if actual != record["manifest_sha256"]:
        return EXIT_DIGEST_MISMATCH, (f"digest mismatch: {manifest} has sha256 {actual}, "
                                      f"signature covers {record['manifest_sha256']}")
    return EXIT_OK, (
        f"verified: {manifest} (sha256 {actual}) was signed in {domain.value} by kid "
        f"{key.kid} at {record['signed_at']} (recorded path {record['manifest_path']})"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("manifest")
    parser.add_argument("signature")
    keysrc = parser.add_mutually_exclusive_group(required=True)
    keysrc.add_argument("--public-key", help="Ed25519 public key, 64 hex characters or base64")
    keysrc.add_argument("--public-key-file", help="file holding the public key text")
    args = parser.parse_args(argv)

    from remora.crypto import SigningUnavailable

    manifest = Path(args.manifest)
    if not manifest.is_file():
        print(f"error: manifest not found: {manifest}", file=sys.stderr)
        return EXIT_USAGE
    try:
        record = json.loads(Path(args.signature).read_text(encoding="utf-8"))
        public_key = (args.public_key if args.public_key is not None
                      else Path(args.public_key_file).read_text(encoding="utf-8").strip())
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if not isinstance(record, dict):
        print("error: signature file is not a JSON object", file=sys.stderr)
        return EXIT_USAGE
    try:
        code, message = verify_files(manifest, record, public_key)
    except SigningUnavailable as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    print(message if code == EXIT_OK else f"FAIL: {message}")
    print(NOT_VERIFIED)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
