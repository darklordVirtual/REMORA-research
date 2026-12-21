#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Every result in the README's findings table must name a registered claim or finding.

The README's "Evidence" table is bound to the claim register through claim
anchors, which check_claim_provenance.py verifies. The table above it, "What we
have found so far", had no such binding: its Agentic Datacenter row and its WS1
Study C numbers were published for weeks with no claim register entry behind
them (external research review, 2026-12-14). This gate closes that gap and
nothing more.

A row *shows a result* when its text, with link targets and inline code
removed, contains a percentage, a ratio ``k/n`` or a count ``k of n``. Each
such row must cite at least one of

``CLAIM-NNN``           an id in docs/assurance/claim_register_v1.yaml whose
                        status is ``active``, or
``§NN``                 a numbered section that exists in NEGATIVE_RESULTS.md.

A cited claim that is missing or superseded fails the row, whatever else it
cites, because a dead reference is worse than none. Rows without a number are
not checked: prose is not a result.

    python scripts/check_readme_findings_registered.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
REGISTER = ROOT / "docs" / "assurance" / "claim_register_v1.yaml"
NEGATIVE_RESULTS = ROOT / "NEGATIVE_RESULTS.md"

SECTION = "## What we have found so far"

_LINK_TARGET = re.compile(r"\]\([^)]*\)")
_INLINE_CODE = re.compile(r"`[^`]*`")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_RESULT = re.compile(
    r"\d+(?:\.\d+)?\s*%"          # 29.9%, 0 %
    r"|\b\d+\s*/\s*\d+\b"         # 32/33
    r"|\b\d+\s+of\s+\d+\b"        # 0 of 705
)
_CLAIM = re.compile(r"\bCLAIM-\d{3}\b")
_SECTION_GROUP = re.compile(r"§\s*\d+(?:\s*,\s*§?\s*\d+)*")
_NUMBER = re.compile(r"\d+")
_CLAIM_ITEM = re.compile(r"^  - id: (CLAIM-\d{3})\s*$")
_STATUS = re.compile(r"^    status: (\S+)\s*$")
_NR_HEADING = re.compile(r"^## §(\d+)\b")


def claim_statuses(register_text: str) -> dict[str, str]:
    """``{claim id: status}`` from the register, stdlib only."""

    statuses: dict[str, str] = {}
    current: str | None = None
    for line in register_text.splitlines():
        item = _CLAIM_ITEM.match(line)
        if item:
            current = item.group(1)
            statuses[current] = ""
            continue
        status = _STATUS.match(line)
        if status and current and not statuses[current]:
            statuses[current] = status.group(1)
    return statuses


def negative_sections(text: str) -> set[int]:
    return {int(m.group(1)) for line in text.splitlines() if (m := _NR_HEADING.match(line))}


def findings_rows(readme_text: str) -> list[tuple[int, str]]:
    """Body rows of the first table under SECTION, with 1-based line numbers."""

    lines = readme_text.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == SECTION)
    except StopIteration as exc:
        raise ValueError(f"README.md has no '{SECTION}' section") from exc
    rows: list[tuple[int, str]] = []
    in_table = False
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if line.startswith("## "):
            break
        if line.startswith("|"):
            in_table = True
            rows.append((index + 1, line))
        elif in_table:
            break
    # Drop the header and the |---| separator.
    return [row for row in rows[2:]] if len(rows) >= 2 else []


def cited_sections(text: str) -> set[int]:
    found: set[int] = set()
    for group in _SECTION_GROUP.finditer(text):
        found |= {int(n) for n in _NUMBER.findall(group.group(0))}
    return found


def check(readme_text: str, register_text: str, negative_text: str) -> list[str]:
    statuses = claim_statuses(register_text)
    sections = negative_sections(negative_text)
    errors: list[str] = []
    visible_text = _HTML_COMMENT.sub(lambda m: "\n" * m[0].count("\n"), readme_text)
    for lineno, row in findings_rows(visible_text):
        visible = row
        visible = _INLINE_CODE.sub("", _LINK_TARGET.sub("]", visible))
        cells = [c.strip() for c in visible.strip().strip("|").split("|")]
        label = cells[0][:60] if cells else row[:60]
        if not _RESULT.search(visible):
            continue
        claims = set(_CLAIM.findall(row))
        cited = cited_sections(row)
        bad = []
        for claim in sorted(claims):
            status = statuses.get(claim)
            if status is None:
                bad.append(f"{claim} is not in the claim register")
            elif status != "active":
                bad.append(f"{claim} is {status}, not active")
        for number in sorted(cited - sections):
            bad.append(f"§{number} is not a section of NEGATIVE_RESULTS.md")
        if bad:
            errors.append(f"README.md:{lineno} ({label}): " + "; ".join(bad))
        elif not claims and not (cited & sections):
            errors.append(
                f"README.md:{lineno} ({label}): shows a result but cites no "
                f"registered claim (CLAIM-NNN) and no NEGATIVE_RESULTS section (§NN)"
            )
    return errors


def main() -> int:
    errors = check(
        README.read_text(encoding="utf-8"),
        REGISTER.read_text(encoding="utf-8"),
        NEGATIVE_RESULTS.read_text(encoding="utf-8"),
    )
    if errors:
        print("[FAIL] README findings table has results without a registered claim:")
        for line in errors:
            print(f"  - {line}")
        return 1
    print("[PASS] every result in the README findings table cites an active claim "
          "or a NEGATIVE_RESULTS section.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
