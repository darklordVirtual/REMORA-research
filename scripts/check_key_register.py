#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Public key register gate (docs/assurance/key_register_v1.yaml).

The register lists every signing purpose and the public keys published for
each. This gate keeps it from drifting away from the code and from the
evidence it cites:

* **Schema.** Required fields, closed vocabularies, unique ids and kids.
* **Derived kid.** Every public key is decoded and its kid recomputed with
  ``remora.crypto.domain_signing.derive_kid``. A declared kid that is not the
  digest of the key fails, so the register cannot name a key by a label.
* **Domain tags.** Every tag named must be a ``SignatureDomain`` value, and
  every ``SignatureDomain`` value must be named by exactly one purpose, so a
  new domain cannot be added without an entry.
* **Verifiers.** Every verifier environment variable must be declared in
  ``credential_topology.yaml``.
* **Evidence.** A published key must appear verbatim in the file its
  ``source_evidence`` cites.
* **No private material.** Field names that denote private material
  (``private``, ``seed``, ``secret``, ``password``) are refused anywhere in
  the file, as are PEM private-key blocks and string values that decode to 64
  bytes (the size of an expanded Ed25519 private key). Symmetric purposes may
  not list keys at all.

What it does NOT establish: a 32-byte Ed25519 seed and a 32-byte public key
have the same shape, so a seed pasted into ``public_key`` passes the shape
checks. The evidence-binding check limits this to values already committed
in a cited file. The gate also does not check which keys any deployment
trusts at runtime; REMORA loads trusted keys from the environment.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import datetime as dt
import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTER_REL = Path("docs") / "assurance" / "key_register_v1.yaml"
TOPOLOGY_REL = Path("docs") / "assurance" / "credential_topology.yaml"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from remora.crypto.domain_signing import SignatureDomain, derive_kid  # noqa: E402

SCHEMA_VERSION = "remora-key-register-v1"
ALGORITHMS = {"Ed25519", "HMAC-SHA256"}
KEY_TYPES = {"asymmetric", "symmetric"}
PUBLICATION = {"published", "no_published_key", "symmetric_no_public_material"}
KEY_STATUS = {"active", "retired", "revoked"}
ENCODINGS = {"hex", "base64"}

PURPOSE_FIELDS = {"id", "purpose", "domain_tags", "algorithm", "key_type",
                  "verifiers", "publication", "keys"}
PURPOSE_OPTIONAL = {"note"}
KEY_FIELDS = {"public_key", "encoding", "kid", "owner_role", "environment",
              "valid_from", "valid_until", "status", "status_observed_at",
              "source_evidence"}
KEY_OPTIONAL = {"fingerprint_sha256_prefix", "note"}

#: A field name containing one of these denotes private material.
PRIVATE_FIELD = re.compile(r"private|seed|secret|password|passphrase", re.IGNORECASE)
PEM_PRIVATE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
HEX_RE = re.compile(r"^[0-9a-fA-F]+$")
B64_RE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")


def _decode(value: str, encoding: str) -> bytes:
    text = value.strip()
    if encoding == "hex":
        return bytes.fromhex(text)
    return base64.b64decode(text, validate=True)


def _looks_like_64_bytes(value: str) -> bool:
    text = value.strip()
    if len(text) == 128 and HEX_RE.match(text):
        return True
    if len(text) in (86, 88) and B64_RE.match(text):
        try:
            return len(base64.b64decode(text + "=" * (-len(text) % 4))) == 64
        except (binascii.Error, ValueError):
            return False
    return False


def _walk(node: Any, path: str, out: list[str]) -> None:
    """Refuse private-material field names and values anywhere in the tree."""
    if isinstance(node, dict):
        for key, value in node.items():
            if PRIVATE_FIELD.search(str(key)):
                out.append(f"{path}.{key}: field name denotes private key material")
            _walk(value, f"{path}.{key}", out)
    elif isinstance(node, list):
        for i, item in enumerate(node):
            _walk(item, f"{path}[{i}]", out)
    elif isinstance(node, str):
        if PEM_PRIVATE.search(node):
            out.append(f"{path}: contains a PEM private key block")
        if _looks_like_64_bytes(node):
            out.append(f"{path}: value decodes to 64 bytes, the size of an "
                       "expanded Ed25519 private key")


def _date(value: Any, where: str, out: list[str]) -> dt.date | None:
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        out.append(f"{where}: {value!r} is not an ISO date")
        return None


def topology_names(root: Path) -> set[str]:
    data = yaml.safe_load((root / TOPOLOGY_REL).read_text(encoding="utf-8"))
    return {str(c["name"]) for c in data.get("credentials", [])}


def check(register: Any, root: Path = ROOT, topology: set[str] | None = None) -> list[str]:
    out: list[str] = []
    if not isinstance(register, dict):
        return ["register is not a mapping"]
    _walk(register, "register", out)
    if register.get("schema_version") != SCHEMA_VERSION:
        out.append(f"schema_version must be {SCHEMA_VERSION!r}")
    purposes = register.get("purposes")
    if not isinstance(purposes, list) or not purposes:
        out.append("purposes must be a non-empty list")
        return out
    if topology is None:
        topology = topology_names(root)

    known_tags = {d.value for d in SignatureDomain}
    tag_owner: dict[str, str] = {}
    ids: set[str] = set()
    kids: set[str] = set()

    for i, entry in enumerate(purposes):
        where = f"purposes[{i}]"
        if not isinstance(entry, dict):
            out.append(f"{where}: not a mapping")
            continue
        pid = str(entry.get("id", where))
        where = pid
        missing = PURPOSE_FIELDS - entry.keys()
        extra = entry.keys() - PURPOSE_FIELDS - PURPOSE_OPTIONAL
        if missing:
            out.append(f"{where}: missing {sorted(missing)}")
            continue
        if extra:
            out.append(f"{where}: unknown field(s) {sorted(extra)}")
        if pid in ids:
            out.append(f"{where}: duplicate id")
        ids.add(pid)
        if entry["algorithm"] not in ALGORITHMS:
            out.append(f"{where}: algorithm {entry['algorithm']!r} not in {sorted(ALGORITHMS)}")
        if entry["key_type"] not in KEY_TYPES:
            out.append(f"{where}: key_type {entry['key_type']!r} not in {sorted(KEY_TYPES)}")
        if entry["publication"] not in PUBLICATION:
            out.append(f"{where}: publication {entry['publication']!r} not in {sorted(PUBLICATION)}")
        symmetric = entry["key_type"] == "symmetric"
        if symmetric != (entry["algorithm"] == "HMAC-SHA256"):
            out.append(f"{where}: key_type {entry['key_type']} does not match "
                       f"algorithm {entry['algorithm']}")
        if symmetric != (entry["publication"] == "symmetric_no_public_material"):
            out.append(f"{where}: symmetric purposes, and only they, use "
                       "publication symmetric_no_public_material")

        tags = entry["domain_tags"]
        if not isinstance(tags, list):
            out.append(f"{where}: domain_tags must be a list")
            tags = []
        for tag in tags:
            if tag not in known_tags:
                out.append(f"{where}: domain tag {tag!r} is not a SignatureDomain value")
            elif tag in tag_owner:
                out.append(f"{where}: domain tag {tag!r} already registered by {tag_owner[tag]}")
            else:
                tag_owner[tag] = pid

        verifiers = entry["verifiers"]
        if not isinstance(verifiers, list):
            out.append(f"{where}: verifiers must be a list")
            verifiers = []
        for v in verifiers:
            if not isinstance(v, dict) or set(v) != {"env", "component"}:
                out.append(f"{where}: each verifier needs exactly env and component")
                continue
            if not v["component"]:
                out.append(f"{where}: verifier component is empty")
            if v["env"] is not None and v["env"] not in topology:
                out.append(f"{where}: verifier env {v['env']} is not declared in "
                           f"{TOPOLOGY_REL.as_posix()}")

        keys = entry["keys"]
        if not isinstance(keys, list):
            out.append(f"{where}: keys must be a list")
            keys = []
        if symmetric and keys:
            out.append(f"{where}: a symmetric purpose has no public material; keys must be empty")
            continue
        if (entry["publication"] == "published") != bool(keys):
            out.append(f"{where}: publication 'published' requires keys, and only it allows them")
        for j, key in enumerate(keys):
            out.extend(_check_key(key, f"{where}.keys[{j}]", root, kids))

    unregistered = known_tags - tag_owner.keys()
    for tag in sorted(unregistered):
        out.append(f"SignatureDomain {tag!r} is not registered by any purpose")
    return out


def _check_key(key: Any, where: str, root: Path, kids: set[str]) -> list[str]:
    out: list[str] = []
    if not isinstance(key, dict):
        return [f"{where}: not a mapping"]
    missing = KEY_FIELDS - key.keys()
    extra = key.keys() - KEY_FIELDS - KEY_OPTIONAL
    if missing:
        return [f"{where}: missing {sorted(missing)}"]
    if extra:
        out.append(f"{where}: unknown field(s) {sorted(extra)}")
    if key["encoding"] not in ENCODINGS:
        return out + [f"{where}: encoding {key['encoding']!r} not in {sorted(ENCODINGS)}"]
    try:
        raw = _decode(str(key["public_key"]), key["encoding"])
    except (binascii.Error, ValueError):
        return out + [f"{where}: public_key is not valid {key['encoding']}"]
    if len(raw) != 32:
        return out + [f"{where}: public_key is {len(raw)} bytes; Ed25519 public keys are 32"]
    derived = derive_kid(raw)
    if key["kid"] != derived:
        out.append(f"{where}: kid {key['kid']!r} is not derive_kid(public_key) = {derived!r}")
    if derived in kids:
        out.append(f"{where}: duplicate key {derived}")
    kids.add(derived)
    prefix = key.get("fingerprint_sha256_prefix")
    if prefix is not None and not derived.removeprefix("ed25519-").startswith(str(prefix).lower()):
        out.append(f"{where}: fingerprint_sha256_prefix {prefix!r} does not match the key")
    if key["status"] not in KEY_STATUS:
        out.append(f"{where}: status {key['status']!r} not in {sorted(KEY_STATUS)}")
    observed = _date(key["status_observed_at"], f"{where}.status_observed_at", out)
    if observed is None and key["status_observed_at"] is None:
        out.append(f"{where}: status_observed_at is required")
    start = _date(key["valid_from"], f"{where}.valid_from", out)
    end = _date(key["valid_until"], f"{where}.valid_until", out)
    if start and end and not start < end:
        out.append(f"{where}: valid_from must be before valid_until")
    for field in ("owner_role", "environment"):
        if not key[field]:
            out.append(f"{where}: {field} is empty")
    evidence = str(key["source_evidence"] or "").split("#", 1)[0]
    path = root / evidence
    if not evidence or not path.is_file():
        out.append(f"{where}: source_evidence {evidence!r} is not a file in the repository")
    elif str(key["public_key"]).strip() not in path.read_text(encoding="utf-8"):
        out.append(f"{where}: public_key does not appear in {evidence}")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT,
                        help="check the register under this tree")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    path = root / REGISTER_REL
    if not path.exists():
        print(f"[FAIL] key register: missing {REGISTER_REL.as_posix()}", file=sys.stderr)
        return 1
    text = path.read_text(encoding="utf-8")
    failures: list[str] = []
    if PEM_PRIVATE.search(text):
        failures.append("file contains a PEM private key block")
    register = yaml.safe_load(text)
    failures += check(register, root)
    if failures:
        print(f"[FAIL] key register: {len(failures)} finding(s):", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1
    purposes = register["purposes"]
    published = sum(len(p["keys"]) for p in purposes)
    print(f"[PASS] key register: {len(purposes)} purpose(s), {published} published "
          f"public key(s); every SignatureDomain registered; derived kids match. "
          "Scope: published public material; not what any deployment trusts at runtime.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
