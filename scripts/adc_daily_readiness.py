# Author: REMORA Research maintainers
# SPDX-License-Identifier: BUSL-1.1
"""Readiness filter; the official ADC verifier independently verifies accepted manifests."""

import json
import re
import sys
from pathlib import Path


def ready_source(day: str, manifest: object) -> str | None:
    if not isinstance(manifest, dict) or manifest.get("status") != "PASS":
        return None
    if manifest.get("verification_level") not in ("recount", "recount+attestation"):
        return None
    pack = manifest.get("pack")
    if (
        not isinstance(pack, dict)
        or pack.get("date_utc") != day
        or pack.get("lane") != "public"
    ):
        return None
    source = manifest.get("source_commit")
    return (
        source
        if isinstance(source, str) and re.fullmatch(r"[0-9a-f]{40}", source)
        else None
    )


if __name__ == "__main__":
    source = ready_source(
        sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    )
    if source:
        print(source)
