#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Sign a release or provenance manifest file with a research Ed25519 key.

Produces a detached signature JSON next to (not inside) the manifest:

    {domain, alg, kid, manifest_path, manifest_sha256, signed_at, signature}

The signature is made in the ``REMORA/PROVENANCE-MANIFEST/v1`` domain over the
sorted compact JSON of every field except ``signature``, so the digest, the
path label and the time are all bound. Any manifest file can be signed: the
provenance manifest, the release manifest or ``SHA256SUMS.txt``. The digest is
over the exact file bytes.

The private key (32-byte Ed25519 seed, 64 hex characters or base64) is read
only from a path or an environment variable named on the command line. A key
file inside this repository's work tree, or inside any git work tree, is
refused, so a key cannot be read from (or later committed to) a checkout.

    python scripts/sign_release_manifest.py MANIFEST --key-file ~/keys/research.seed
    python scripts/sign_release_manifest.py MANIFEST --key-env REMORA_RESEARCH_SIGNING_SEED
    python scripts/sign_release_manifest.py --new-key ~/keys/research.seed
    python scripts/sign_release_manifest.py --print-public-key --key-file ~/keys/research.seed

Verify with scripts/verify_release_manifest.py. A valid signature shows who
vouched for these manifest bytes. It does not show the results reproduce or
are correct.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

#: Fields covered by the signature, in the order they are written.
SIGNED_FIELDS = ("domain", "alg", "kid", "manifest_path", "manifest_sha256", "signed_at")


class KeyLocationRefused(Exception):
    """The key file sits where a key must never be kept."""


def statement_bytes(record: dict[str, Any]) -> bytes:
    """The payload signed: sorted compact JSON of the signed fields only."""
    body = {name: record[name] for name in SIGNED_FIELDS}
    return json.dumps(body, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _git_toplevel(directory: Path) -> Path | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, check=False,
        )
    except OSError:
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    return Path(out.stdout.strip()).resolve()


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def check_key_location(key_path: Path, *, repo_root: Path = ROOT) -> Path:
    """Resolve ``key_path`` and refuse it if it lies in a git work tree."""
    resolved = key_path.expanduser().resolve()
    roots = [repo_root.resolve()]
    top = _git_toplevel(repo_root)
    if top is not None:
        roots.append(top)
    probe = resolved.parent
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    other = _git_toplevel(probe)
    if other is not None:
        roots.append(other)
    for root in roots:
        if _is_within(resolved, root):
            raise KeyLocationRefused(
                f"refusing key path {resolved}: it is inside the git work tree {root}. "
                "Keep research keys outside every checkout."
            )
    return resolved


def load_seed(key_file: str | None, key_env: str | None) -> str:
    if key_file:
        path = check_key_location(Path(key_file))
        return path.read_text(encoding="utf-8").strip()
    assert key_env is not None
    value = os.environ.get(key_env, "").strip()
    if not value:
        raise KeyLocationRefused(f"environment variable {key_env} is not set or empty")
    return value


def sign_manifest(manifest: Path, seed: str, *, signed_at: str | None = None,
                  manifest_label: str | None = None) -> dict[str, Any]:
    from remora.crypto import ALGORITHM, SignatureDomain, SigningKey, sign

    domain = SignatureDomain.PROVENANCE_MANIFEST
    key = SigningKey.from_text(seed, {domain})
    when = signed_at or datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    record: dict[str, Any] = {
        "domain": domain.value,
        "alg": ALGORITHM,
        "kid": key.kid,
        "manifest_path": manifest_label or manifest.as_posix(),
        "manifest_sha256": sha256_file(manifest),
        "signed_at": when,
    }
    sig = sign(domain, statement_bytes(record), key)
    record["signature"] = sig.value
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("manifest", nargs="?", help="manifest file to sign")
    parser.add_argument("--out", help="signature JSON path (default: MANIFEST.research-sig.json)")
    parser.add_argument("--label", help="manifest_path value to record (default: the path as given)")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--key-file", help="file holding the Ed25519 seed (outside any git work tree)")
    source.add_argument("--key-env", help="name of the environment variable holding the seed")
    parser.add_argument("--new-key", metavar="PATH",
                        help="generate a seed into PATH (mode 0600, outside any git work tree)")
    parser.add_argument("--print-public-key", action="store_true",
                        help="print the public key (hex) and kid of the given key, then exit")
    args = parser.parse_args(argv)

    from remora.crypto import SignatureDomain, SigningKey

    domains = {SignatureDomain.PROVENANCE_MANIFEST}
    try:
        if args.new_key:
            target = check_key_location(Path(args.new_key))
            if target.exists():
                parser.error(f"{target} exists; refusing to overwrite a key")
            key = SigningKey.generate(domains)
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(key.seed.hex() + "\n")
            vk = key.verification_key()
            print(json.dumps({"public_key": vk.public_bytes.hex(), "kid": vk.kid}))
            return 0
        if not (args.key_file or args.key_env):
            parser.error("one of --key-file or --key-env is required")
        seed = load_seed(args.key_file, args.key_env)
        if args.print_public_key:
            vk = SigningKey.from_text(seed, domains).verification_key()
            print(json.dumps({"public_key": vk.public_bytes.hex(), "kid": vk.kid}))
            return 0
        if not args.manifest:
            parser.error("manifest is required")
        manifest = Path(args.manifest)
        if not manifest.is_file():
            parser.error(f"manifest not found: {manifest}")
        record = sign_manifest(manifest, seed, manifest_label=args.label)
    except KeyLocationRefused as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else manifest.with_name(manifest.name + ".research-sig.json")
    out.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"signed {record['manifest_path']} sha256={record['manifest_sha256']} "
          f"kid={record['kid']} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
