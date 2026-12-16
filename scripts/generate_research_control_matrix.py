# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Render the research-control matrix from its register.

Reads docs/research/research_control_matrix_v1.yaml and writes the human view
docs/research/research_control_matrix.generated.md. Every `code` and `tests`
path is verified to exist on disk; a moved or deleted file is a hard error, so
the research grounding cannot silently drift.

Usage:
    python scripts/generate_research_control_matrix.py            # write
    python scripts/generate_research_control_matrix.py --check    # verify only

--check regenerates in memory and exits non-zero if the committed file differs
or if any referenced path is missing (used by CI and the test suite).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs" / "research" / "research_control_matrix_v1.yaml"
OUTPUT = ROOT / "docs" / "research" / "research_control_matrix.generated.md"
# Local-only landscape catalogue (gitignored). compendium_refs are validated
# against it WHEN PRESENT and skipped where it is absent (CI), so the check is
# a local drift-guard, never a hard CI dependency on an unpublished file.
COMPENDIUM = ROOT / "docs" / "researchpapers" / "kompendium_ai_assurance_3utgave.md"
PACKAGE = ROOT / "remora"
RELATED_WORK = ROOT / "docs" / "09-related-work.md"
_REF_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
#: Citation identifiers a module may carry in its docstring or comments. Every
#: hit in remora/**/*.py must be declared under bibliography.code_identifiers,
#: so a source cannot enter the code without entering this register.
_CODE_IDENT_RE = re.compile(r"arXiv:\d{4}\.\d{4,5}|RFC \d{3,5}")
#: Dates the register records about itself. `updated` may not be older than the
#: newest of them; a stale `updated` made the file look unrevised when its own
#: content said otherwise (audit 2026-09-02). Git commit dates are deliberately
#: NOT used: a squash merge rewrites them, which would fail this gate on master
#: for a file nobody touched.
_CONTENT_DATE_RE = re.compile(r"\b(20\d\d-[01]\d-[0-3]\d)\b")

REQUIRED_FIELDS = (
    "id", "title", "source", "concepts", "controls", "code", "tests",
    "evidence", "maturity", "scope_boundary", "related_work_section",
    "in_code_citation",
)


#: The capability register. A line's ``capabilities`` names entries in it; the
#: register, not this matrix, holds their maturity.
CAPABILITY_REGISTER = ROOT / "docs" / "assurance" / "capability_register_v1.yaml"


def _capability_names() -> dict[str, str]:
    with open(CAPABILITY_REGISTER, encoding="utf-8") as f:
        caps = (yaml.safe_load(f) or {}).get("capabilities") or []
    return {str(c["id"]): str(c.get("name", "")) for c in caps}


def _validate_capabilities(data: dict) -> list[str]:
    """``capabilities`` is optional; when present every id must be registered."""
    errors: list[str] = []
    known = _capability_names()
    for e in data.get("entries", []):
        caps = e.get("capabilities")
        if caps is None:
            continue
        if not isinstance(caps, list) or not caps:
            errors.append(f"{e.get('id')}: capabilities must be a non-empty list when present")
            continue
        for cap in caps:
            if cap not in known:
                errors.append(f"{e.get('id')}: capability {cap!r} is not in the capability register")
        if len(set(caps)) != len(caps):
            errors.append(f"{e.get('id')}: capabilities lists an id twice")
    return errors


def _load() -> dict:
    with open(REGISTER, encoding="utf-8") as f:
        return yaml.safe_load(f)


def validate(data: dict) -> list[str]:
    """Return a list of validation errors (empty = valid)."""
    errors: list[str] = []
    levels = set(data.get("maturity_levels", []))
    ids: list[str] = []
    for e in data.get("entries", []):
        eid = e.get("id", "?")
        ids.append(eid)
        for field in REQUIRED_FIELDS:
            if field not in e:
                errors.append(f"{eid}: missing required field {field!r}")
        if e.get("maturity") not in levels:
            errors.append(f"{eid}: maturity {e.get('maturity')!r} not in maturity_levels")
        code_paths = list(e.get("code", []) or [])
        for path in code_paths + list(e.get("tests", []) or []):
            if not (ROOT / path).exists():
                errors.append(f"{eid}: referenced path does not exist: {path}")
        # Citation binding: when the entry claims an in-code citation, the
        # anchor (author surname / arXiv id) must actually appear in one of the
        # cited code files. This makes the research->code citation drift-proof.
        if e.get("in_code_citation"):
            anchor = e.get("citation_anchor")
            if not anchor:
                errors.append(f"{eid}: in_code_citation is true but citation_anchor is missing")
            else:
                found = False
                for path in code_paths:
                    p = ROOT / path
                    if p.exists() and anchor in p.read_text(encoding="utf-8", errors="ignore"):
                        found = True
                        break
                if not found:
                    errors.append(
                        f"{eid}: citation_anchor {anchor!r} not found in any code "
                        f"file; citation and code have drifted apart"
                    )
        elif e.get("citation_anchor"):
            errors.append(f"{eid}: citation_anchor set but in_code_citation is false")
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"duplicate entry id: {dup}")
    errors.extend(_validate_updated_date(data))
    errors.extend(_validate_capabilities(data))
    errors.extend(_validate_traceability(data))
    errors.extend(_validate_landscape(data))
    errors.extend(_validate_bibliography(data, set(ids)))
    return errors


def _validate_traceability(data: dict) -> list[str]:
    """Account for capability gaps and validate explicit evidence references."""
    errors: list[str] = []
    entries = data.get("entries", [])
    ids = {e["id"] for e in entries}
    known = set(_capability_names())
    mapped = {cap for e in entries for cap in e.get("capabilities", [])}
    review = data.get("coverage_review") or {}
    gaps = review.get("unlinked_capabilities") or {}
    expected = known - mapped
    if set(gaps) != expected:
        errors.append(f"coverage_review: capability dispositions differ: missing={sorted(expected - set(gaps))}, stale={sorted(set(gaps) - expected)}")
    for cap, reason in gaps.items():
        if not isinstance(reason, str) or not reason.strip():
            errors.append(f"coverage_review: {cap} missing reason")
    with (ROOT / "docs/assurance/claim_register_v1.yaml").open(encoding="utf-8") as f:
        claims = {row["id"] for row in yaml.safe_load(f)["claims"]}
    prov = {p.stem for p in (ROOT / "provenance/concepts").glob("PROV-*.yaml")}
    seen: set[str] = set()
    for row in review.get("evidence_links", []):
        rid = row.get("res")
        if rid not in ids or rid in seen:
            errors.append(f"coverage_review: unknown or duplicate research line {rid}")
        seen.add(rid)
        for key, allowed in (("claims", claims), ("provenance", prov)):
            for ref in row.get(key, []):
                if ref not in allowed:
                    errors.append(f"coverage_review: {rid} unknown {key} reference {ref}")
        if not row.get("artifacts") or not row.get("note"):
            errors.append(f"coverage_review: {rid} requires evidence paths and scope note")
        for path in row.get("artifacts", []):
            target = ROOT / path
            if not target.is_file() or not target.resolve().is_relative_to(ROOT.resolve()):
                errors.append(f"coverage_review: {rid} invalid evidence path {path}")
    return errors


def _traceability_section(data: dict) -> list[str]:
    review = data["coverage_review"]
    lines = [
        "## Capability coverage review", "",
        "Unlinked capabilities have an explicit disposition, not an inferred implementation claim.", "",
        "| Capability | Disposition |", "|---|---|",
    ]
    for cap, reason in sorted(review["unlinked_capabilities"].items()):
        lines.append(f"| {cap} | {reason} |")
    lines.extend(["", "## Explicit evidence cross-links", "",
                  "Links preserve the source's own evidence level; they do not upgrade it.", "",
                  "| Research | Provenance | Claims | Evidence | Scope |",
                  "|---|---|---|---|---|"])
    for row in review["evidence_links"]:
        provenance = ", ".join(row["provenance"]) or "—"
        claims = ", ".join(row["claims"]) or "—"
        artifacts = ", ".join(_code_link(p) for p in row["artifacts"])
        lines.append(f"| {row['res']} | {provenance} | {claims} | {artifacts} | {row['note']} |")
    lines.append("")
    return lines


def _validate_updated_date(data: dict) -> list[str]:
    """`updated` must not predate the newest date the register itself records."""
    updated = str(data.get("updated", ""))
    if not REGISTER.exists():
        return []
    dates = set(_CONTENT_DATE_RE.findall(REGISTER.read_text(encoding="utf-8")))
    dates.discard(updated)
    if not dates:
        return []
    newest = max(dates)
    if updated < newest:
        return [
            f"updated is {updated!r} but the register records a later date "
            f"({newest}); the file has changed since it claims to have"
        ]
    return []


# ── Bibliography reconciliation ─────────────────────────────────────────────
BIBLIOGRAPHY_ROLES = {
    "implemented_line",
    "grounds_implementation",
    "evaluation_source",
    "positioning_only",
    "standard_or_regulation",
}
#: Roles whose claim is "this source is present in the codebase" and therefore
#: must name a code path. positioning_only asserts the opposite and must not.
ROLES_REQUIRING_CODE = {"implemented_line", "grounds_implementation"}
_PAPER_YEAR_RE = re.compile(r"\((\d{4}[ab]?)\)")


_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)+$")
#: Identifier fields a work may carry. A value here is a factual claim about
#: an external record, so it is only accepted when the paper's own reference
#: line already carries it; an identifier can never be introduced here alone.
IDENTIFIER_FIELDS = ("arxiv", "doi", "isbn", "url")


def _paper_reference_lines(paper: Path) -> dict[tuple[str, str], str]:
    """(surname, year) -> the raw reference line, for identifier corroboration."""
    if not paper.exists():
        return {}
    lines = paper.read_text(encoding="utf-8").split("\n")
    try:
        start = next(i for i, ln in enumerate(lines)
                     if ln.strip() == "## References")
        end = next(i for i in range(start + 1, len(lines))
                   if lines[i].startswith("## "))
    except StopIteration:
        return {}
    out: dict[tuple[str, str], str] = {}
    for ln in lines[start:end]:
        if not ln.startswith("- "):
            continue
        ref = ln[2:].strip()
        m = re.match(r"([\w'À-ſ-]+)[,.]", ref)
        surname = m.group(1) if m else ref.split()[0]
        ym = _PAPER_YEAR_RE.search(ref)
        out[(surname, ym.group(1) if ym else "")] = ref
    return out


def _paper_references(paper: Path) -> list[tuple[str, str]]:
    """(surname, year) for every bullet in the paper's ## References block."""
    if not paper.exists():
        return []
    lines = paper.read_text(encoding="utf-8").split("\n")
    try:
        start = next(i for i, ln in enumerate(lines)
                     if ln.strip() == "## References")
        end = next(i for i in range(start + 1, len(lines))
                   if lines[i].startswith("## "))
    except StopIteration:
        return []
    out: list[tuple[str, str]] = []
    for ln in lines[start:end]:
        if not ln.startswith("- "):
            continue
        ref = ln[2:].strip()
        m = re.match(r"([\w'À-ſ-]+)[,.]", ref)
        surname = m.group(1) if m else ref.split()[0]
        ym = _PAPER_YEAR_RE.search(ref)
        out.append((surname, ym.group(1) if ym else ""))
    return out


def _validate_bibliography(data: dict, entry_ids: set[str]) -> list[str]:
    """Every paper reference must carry exactly one declared role, and any role
    that claims code presence must name a file that exists and mentions the
    source. Without this, "not in the matrix" is an unexplained absence rather
    than a stated decision (review finding, 2026-08-07)."""
    errors: list[str] = []
    bib = data.get("bibliography")
    if not bib:
        return ["bibliography: block is missing"]
    works = bib.get("works") or []

    paper_lines = _paper_reference_lines(
        ROOT / str(bib.get("paper", "paper/remora_paper.md")))

    seen: dict[tuple[str, str], int] = {}
    seen_ids: dict[str, int] = {}
    for w in works:
        surname, year = w.get("surname", "?"), str(w.get("year", ""))
        key = (surname, year)
        seen[key] = seen.get(key, 0) + 1
        where = f"bibliography {surname} {year}"

        # Stable id: surname+year alone cannot separate two works by the same
        # author (Angelopoulos 2021 vs 2022; three different Wangs), which made
        # every surname-based audit ambiguous. The id is the unambiguous key.
        wid = w.get("id")
        if not wid:
            errors.append(f"{where}: missing id")
        else:
            seen_ids[wid] = seen_ids.get(wid, 0) + 1
            if not _ID_RE.match(str(wid)):
                errors.append(
                    f"{where}: id {wid!r} must be lowercase-hyphenated ASCII")

        # Anti-fabrication: an identifier must be corroborated by the paper's
        # own reference line. Without this rule nothing stops a plausible-
        # looking arXiv id from being written here and never checked.
        ref_line = paper_lines.get(key, "")
        for field in IDENTIFIER_FIELDS:
            val = w.get(field)
            if val is None:
                continue
            if not ref_line:
                errors.append(
                    f"{where}: declares {field} {val!r} but has no reference "
                    f"line in the paper to corroborate it")
            elif str(val) not in ref_line:
                errors.append(
                    f"{where}: {field} {val!r} does not appear in the paper's "
                    f"reference line; an identifier may not be introduced "
                    f"here alone")

        role = w.get("role")
        if role not in BIBLIOGRAPHY_ROLES:
            errors.append(f"{where}: unknown role {role!r}")
            continue
        if role == "implemented_line":
            ref = w.get("entry")
            if ref not in entry_ids:
                errors.append(
                    f"{where}: role implemented_line names entry {ref!r}, "
                    f"which is not a research line in this file")
        code = w.get("code") or []
        if role in ROLES_REQUIRING_CODE and not code:
            errors.append(f"{where}: role {role} must name at least one code path")
        if role == "positioning_only" and code:
            errors.append(
                f"{where}: role positioning_only must not name code; a source "
                f"present in the codebase is not positioning-only")
        anchor = w.get("anchor", surname)
        for path in code:
            p = ROOT / path
            if not p.exists():
                errors.append(f"{where}: referenced path does not exist: {path}")
            elif anchor not in p.read_text(encoding="utf-8", errors="ignore"):
                errors.append(
                    f"{where}: anchor {anchor!r} not found in {path}; the "
                    f"declared role and the code have drifted apart")
    for key, n in sorted(seen.items()):
        if n > 1:
            errors.append(f"bibliography: duplicate work {key[0]} {key[1]} ({n}x)")
    for wid, n in sorted(seen_ids.items()):
        if n > 1:
            errors.append(f"bibliography: duplicate id {wid!r} ({n}x)")

    for w in bib.get("code_only") or []:
        surname = w.get("surname", "?")
        where = f"bibliography.code_only {surname} {w.get('year', '')}"
        code = w.get("code") or []
        entry = w.get("entry")
        # A source absent from the paper must still be locatable: either it is
        # cited in a named module, or it is the source of a research line whose
        # attribution lives in the narrative companion (in_code_citation false).
        if not code and not entry:
            errors.append(f"{where}: must name either a code path or an entry")
        if entry and entry not in entry_ids:
            errors.append(f"{where}: entry {entry!r} is not a research line")
        role = w.get("role")
        if role is not None and role not in BIBLIOGRAPHY_ROLES:
            errors.append(f"{where}: unknown role {role!r}")
        anchor = w.get("anchor", surname)
        for path in code:
            p = ROOT / path
            if not p.exists():
                errors.append(f"{where}: referenced path does not exist: {path}")
            elif anchor not in p.read_text(encoding="utf-8", errors="ignore"):
                errors.append(f"{where}: {anchor!r} not found in {path}")

    errors.extend(_validate_related_work_only(bib))
    errors.extend(_validate_code_identifiers(bib))

    paper = ROOT / str(bib.get("paper", "paper/remora_paper.md"))
    refs = _paper_references(paper)
    if refs:
        declared = set(seen)
        for key in refs:
            if key not in declared:
                errors.append(
                    f"bibliography: paper reference {key[0]} {key[1]} has no "
                    f"declared role; every reference must state how REMORA "
                    f"uses it")
        for key in sorted(declared - set(refs)):
            errors.append(
                f"bibliography: declared work {key[0]} {key[1]} is not a "
                f"reference in {bib.get('paper')}; stale entry")
    return errors


def _validate_related_work_only(bib: dict) -> list[str]:
    """Works that live only in the narrative companion. Each must name a section
    that exists there, and any identifier it declares must appear in that
    document - the counterpart of the paper-corroboration rule for `works`."""
    errors: list[str] = []
    rows = bib.get("related_work_only") or []
    if not rows:
        return errors
    if not RELATED_WORK.exists():
        return [f"related_work_only: {RELATED_WORK} does not exist"]
    text = RELATED_WORK.read_text(encoding="utf-8")
    headings = set(_related_work_sections(text))
    for w in rows:
        where = f"related_work_only {w.get('id', '?')}"
        wid = w.get("id")
        if not wid or not _ID_RE.match(str(wid)):
            errors.append(f"{where}: id must be lowercase-hyphenated ASCII")
        section = str(w.get("section", ""))
        m = re.search(r"§([0-9]+[a-z]?)", section)
        if not m:
            errors.append(f"{where}: section must name a §N heading")
        elif m.group(1) not in headings:
            errors.append(
                f"{where}: section §{m.group(1)} is not a heading in "
                f"docs/09-related-work.md")
        if w.get("code"):
            errors.append(
                f"{where}: related_work_only must not name code; a source "
                f"present in the codebase is not narrative-only")
        for field in IDENTIFIER_FIELDS:
            val = w.get(field)
            if val is not None and str(val) not in text:
                errors.append(
                    f"{where}: {field} {val!r} does not appear in "
                    f"docs/09-related-work.md; an identifier may not be "
                    f"introduced here alone")
    return errors


def _related_work_sections(text: str) -> list[str]:
    """Section numbers of the related-work document, including `### 4a`-style
    subsections. Matching only `## N.` hid the subsections from every check."""
    return re.findall(r"^#{2,3} (\d+[a-z]?)\.", text, flags=re.MULTILINE)


def _scan_code_identifiers() -> dict[str, set[str]]:
    """identifier -> the remora/**/*.py files that carry it."""
    found: dict[str, set[str]] = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for ident in set(_CODE_IDENT_RE.findall(text)):
            found.setdefault(ident, set()).add(
                path.relative_to(ROOT).as_posix())
    return found


def _validate_code_identifiers(bib: dict) -> list[str]:
    """Reverse scan. Every arXiv/RFC identifier in the package must be declared,
    and every declared identifier must still be in the files it names."""
    errors: list[str] = []
    rows = bib.get("code_identifiers")
    if rows is None:
        return ["bibliography: code_identifiers block is missing"]
    declared = {str(r.get("identifier")): r for r in rows}
    found = _scan_code_identifiers()
    for ident in sorted(set(found) - set(declared)):
        errors.append(
            f"code_identifiers: {ident} is cited in "
            f"{', '.join(sorted(found[ident]))} but is not declared; a source "
            f"may not enter the code without entering this register")
    for ident in sorted(set(declared) - set(found)):
        errors.append(
            f"code_identifiers: {ident} is declared but appears in no "
            f"remora/**/*.py file; stale entry")
    known_ids = {w.get("id") for w in (bib.get("works") or [])}
    known_ids |= {w.get("id") for w in (bib.get("code_only") or [])}
    known_ids |= {w.get("id") for w in (bib.get("related_work_only") or [])}
    for ident, row in sorted(declared.items()):
        where = f"code_identifiers {ident}"
        if not row.get("work"):
            errors.append(f"{where}: missing work")
        for path in row.get("code") or []:
            if path not in found.get(ident, set()):
                errors.append(
                    f"{where}: declared in {path}, which does not contain it")
        rec = row.get("recorded_as")
        if rec is not None and rec not in known_ids:
            errors.append(f"{where}: recorded_as {rec!r} is not a declared work")
    return errors


def _validate_landscape(data: dict) -> list[str]:
    """Check the compendium crosswalk. Ref ids must be well-formed, and every id
    (per-line compendium_refs + landscape representative_refs) must actually
    appear in the local compendium; but ONLY when that gitignored file is
    present. In CI, where it is absent, this validation is skipped so the matrix
    never hard-depends on an unpublished document."""
    errors: list[str] = []

    def _check_ids(refs, where: str) -> None:
        for r in refs or []:
            if not isinstance(r, str) or not _REF_RE.fullmatch(r):
                errors.append(f"{where}: malformed compendium ref {r!r}")

    all_refs: set[str] = set()
    for e in data.get("entries", []):
        refs = e.get("compendium_refs")
        if refs is not None and not isinstance(refs, list):
            errors.append(f"{e.get('id')}: compendium_refs must be a list")
            continue
        _check_ids(refs, f"{e.get('id')} compendium_refs")
        all_refs.update(refs or [])

    landscape = data.get("landscape") or {}
    for i, area in enumerate(landscape.get("not_implemented", []) or []):
        for field in ("theme", "compendium_chapter", "reason"):
            if not area.get(field):
                errors.append(f"landscape.not_implemented[{i}]: missing {field!r}")
        _check_ids(area.get("representative_refs"), f"landscape.not_implemented[{i}]")
        all_refs.update(area.get("representative_refs") or [])

    if COMPENDIUM.exists():
        text = COMPENDIUM.read_text(encoding="utf-8", errors="ignore")
        for r in sorted(all_refs):
            if r not in text:
                errors.append(
                    f"compendium ref {r!r} not found in {COMPENDIUM.name}; the "
                    f"crosswalk has drifted from the local landscape"
                )
    return errors


def _rel(path: str) -> str:
    """Link target for a repo-root-relative path, from the generated file's
    location (docs/research/). Paths are validated to exist, so the link always
    resolves."""
    return "../../" + path


def _code_link(path: str) -> str:
    return f"[`{path}`]({_rel(path)})"


def _lit_link(section: str) -> str:
    """Render 'docs/09-related-work.md §9' with the doc path linked."""
    parts = section.split(" ", 1)
    path, rest = parts[0], (parts[1] if len(parts) > 1 else "")
    if path.startswith("docs/") and (ROOT / path).exists():
        linked = f"[{path}]({_rel(path)})"
        return f"{linked} {rest}".rstrip()
    return section


def _reverse_indexes(entries: list[dict]) -> list[str]:
    """Bidirectional lookups: start from a code file, a control, or a claim and
    find the research line(s) that justify it. Derived entirely from the
    register, so these tables cannot drift from the forward mapping above."""
    lines: list[str] = []

    # Code file -> research lines
    code_to_res: dict[str, list[str]] = {}
    for e in entries:
        for p in e.get("code", []) or []:
            code_to_res.setdefault(p, []).append(e["id"])
    lines.append("## Reverse index: code → research")
    lines.append("")
    lines.append("| Code file | Research line(s) |")
    lines.append("|-----------|------------------|")
    for p in sorted(code_to_res):
        res = ", ".join(sorted(set(code_to_res[p])))
        lines.append(f"| {_code_link(p)} | {res} |")
    lines.append("")

    # Control -> research lines (+ code)
    control_to: dict[str, tuple[set[str], set[str]]] = {}
    for e in entries:
        for c in e.get("controls", []) or []:
            res, code = control_to.setdefault(c, (set(), set()))
            res.add(e["id"])
            code.update(e.get("code", []) or [])
    lines.append("## Reverse index: control → research → code")
    lines.append("")
    lines.append("| Control | Research line(s) | Code |")
    lines.append("|---------|------------------|------|")
    for c in sorted(control_to):
        res, code = control_to[c]
        res_s = ", ".join(sorted(res))
        code_s = ", ".join(_code_link(p) for p in sorted(code))
        lines.append(f"| `{c}` | {res_s} | {code_s} |")
    lines.append("")

    # Capability -> research lines
    cap_to_res: dict[str, list[str]] = {}
    for e in entries:
        for c in e.get("capabilities") or []:
            cap_to_res.setdefault(c, []).append(e["id"])
    if cap_to_res:
        names = _capability_names()
        lines.append("## Reverse index: capability → research")
        lines.append("")
        lines.append(
            "Capability register entries that a research line grounds. A "
            "capability absent here has no research line of its own; its status "
            "is in the register, not here."
        )
        lines.append("")
        lines.append("| Capability | Name | Research line(s) |")
        lines.append("|------------|------|------------------|")
        for c in sorted(cap_to_res, key=lambda x: (x == "CAP-META", x)):
            res = ", ".join(sorted(set(cap_to_res[c])))
            lines.append(f"| {c} | {names.get(c, '?')} | {res} |")
        lines.append("")

    # Claim -> research lines (claims referenced in the evidence text)
    claim_to_res: dict[str, list[str]] = {}
    for e in entries:
        for cid in sorted(set(re.findall(r"CLAIM-\d+", e.get("evidence", "") or ""))):
            claim_to_res.setdefault(cid, []).append(e["id"])
    if claim_to_res:
        lines.append("## Reverse index: claim → research")
        lines.append("")
        lines.append(
            "Claims named in a research line's evidence. Not every line cites a "
            "claim id in prose; absence here does not mean absence of evidence "
            "(see each line's **Evidence** field above)."
        )
        lines.append("")
        lines.append("| Claim | Research line(s) |")
        lines.append("|-------|------------------|")
        for cid in sorted(claim_to_res):
            res = ", ".join(sorted(set(claim_to_res[cid])))
            lines.append(f"| {cid} | {res} |")
        lines.append("")

    return lines


def _landscape_line(e: dict) -> str:
    """One-line landscape anchor for an entry: its compendium refs, else the
    honest note about why the line has no anchor in the local landscape."""
    refs = e.get("compendium_refs") or []
    if refs:
        rendered = ", ".join(f"`{r}`" for r in refs)
        note = e.get("compendium_note")
        return f"{rendered}" + (f"; {note}" if note else "")
    note = e.get("compendium_note")
    return note or "- (not anchored in the local landscape)"


def _landscape_coverage(data: dict) -> list[str]:
    """Appendix: compendium work -> research line (reverse crosswalk) and the
    areas of the landscape REMORA deliberately does not implement."""
    landscape = data.get("landscape") or {}
    lines: list[str] = []
    lines.append("## Research landscape coverage")
    lines.append("")
    lines.append(
        "Crosswalk to the broader AI-assurance landscape "
        f"(`{landscape.get('source', 'none')}`). "
        f"{landscape.get('source_status', '')} These are reference pointers, "
        "**not** implementation claims; a work appearing here means it informs a "
        "line, not that REMORA implements it."
    )
    lines.append("")

    ref_to_res: dict[str, list[str]] = {}
    for e in data["entries"]:
        for r in e.get("compendium_refs") or []:
            ref_to_res.setdefault(r, []).append(e["id"])
    if ref_to_res:
        lines.append("### Compendium work → REMORA research line")
        lines.append("")
        lines.append("| Compendium id | Research line(s) |")
        lines.append("|---------------|------------------|")
        for r in sorted(ref_to_res):
            lines.append(f"| `{r}` | {', '.join(sorted(set(ref_to_res[r])))} |")
        lines.append("")

    not_impl = landscape.get("not_implemented") or []
    if not_impl:
        lines.append("### Deliberately not implemented (scope boundaries)")
        lines.append("")
        lines.append(
            "Whole areas of the landscape REMORA does not implement as controls, "
            "recorded so the boundary is explicit and auditable rather than an "
            "unstated gap. These are boundaries, not roadmap promises."
        )
        lines.append("")
        lines.append("| Area | Compendium chapter | Representative works | Why REMORA does not implement it |")
        lines.append("|------|--------------------|----------------------|----------------------------------|")
        for a in not_impl:
            reps = ", ".join(f"`{r}`" for r in a.get("representative_refs", []) or []) or "none"
            lines.append(
                f"| {a.get('theme', 'none')} | {a.get('compendium_chapter', 'none')} | "
                f"{reps} | {a.get('reason', 'none')} |"
            )
        lines.append("")
    return lines


_ROLE_TITLES = [
    ("implemented_line",
     "Implemented research line",
     "Covered by a research line above, with code and tests. The `Line` column "
     "points at it."),
    ("grounds_implementation",
     "Grounds a module (no dedicated line)",
     "Cited in a code docstring as the basis for a module, but not large enough "
     "to be its own research line. CI verifies the surname appears in the named "
     "file."),
    ("evaluation_source",
     "Evaluation source",
     "A dataset or benchmark REMORA is evaluated **on**. Not a method REMORA "
     "implements."),
    ("standard_or_regulation",
     "Standard, regulation or tool",
     "Aligned with or integrated, not a research result. Alignment is a mapping "
     "claim, never a conformity claim."),
    ("positioning_only",
     "Related-work positioning only",
     "Compared against or used as framing in the paper. No code, no evaluation "
     "- and that is the honest status, not an oversight."),
]


def _bibliography_section(data: dict) -> list[str]:
    """Reconcile every paper reference against the matrix, so a source that is
    not an implemented line still has a stated role."""
    bib = data.get("bibliography") or {}
    works = bib.get("works") or []
    if not works:
        return []
    lines: list[str] = []
    lines.append("## Bibliography reconciliation")
    lines.append("")
    lines.append(
        f"Every reference in [`{bib.get('paper')}`](../../{bib.get('paper')}) "
        f"with the role it plays in REMORA. The research lines above are "
        f"deliberately few (a line requires code **and** tests); this table "
        f"accounts for the rest, so \"absent from the matrix\" is a stated "
        f"decision rather than an unexplained gap. "
        f"{bib.get('note', '')}"
    )
    lines.append("")
    counts = {r: sum(1 for w in works if w.get("role") == r)
              for r, _, _ in _ROLE_TITLES}
    lines.append("| Role | Works | Asserts |")
    lines.append("|------|-------|---------|")
    for role, title, _ in _ROLE_TITLES:
        asserts = ("present in the codebase"
                   if role in ("implemented_line", "grounds_implementation",
                               "evaluation_source")
                   else "no code claim")
        lines.append(f"| {title} | {counts.get(role, 0)} | {asserts} |")
    lines.append("")
    for role, title, blurb in _ROLE_TITLES:
        rows = [w for w in works if w.get("role") == role]
        if not rows:
            continue
        lines.append(f"### {title} ({len(rows)})")
        lines.append("")
        lines.append(blurb)
        lines.append("")
        lines.append("| Source id | Identifier | Line | Code | Note |")
        lines.append("|-----------|------------|------|------|------|")
        for w in sorted(rows, key=lambda x: str(x.get("id", ""))):
            code = ", ".join(_code_link(p) for p in (w.get("code") or [])) or "none"
            entry = w.get("entry", "none")
            note = (w.get("note", "") or "none").strip().replace("\n", " ")
            ident = next(
                (f"{f}:{w[f]}" for f in IDENTIFIER_FIELDS if w.get(f)), "none")
            lines.append(
                f"| `{w.get('id', '?')}` | {ident} | {entry} | {code} | {note} |")
        lines.append("")

    code_only = bib.get("code_only") or []
    if code_only:
        lines.append(f"### Cited in code but not in the paper ({len(code_only)})")
        lines.append("")
        lines.append(
            "The reconciliation runs both ways. These sources ground code or a "
            "research line while the paper carries no reference to them; "
            "recorded so the asymmetry is visible instead of hidden."
        )
        lines.append("")
        lines.append("| Source id | Work | Code | Note |")
        lines.append("|-----------|------|------|------|")
        for w in sorted(code_only, key=lambda x: str(x.get("id", ""))):
            code = ", ".join(_code_link(p) for p in (w.get("code") or [])) \
                or (f"{w['entry']} (narrative attribution)" if w.get("entry")
                    else "none")
            note = (w.get("note", "") or "none").strip().replace("\n", " ")
            lines.append(
                f"| `{w.get('id', '?')}` | {w.get('work', 'none')} | "
                f"{code} | {note} |")
        lines.append("")

    narrative = bib.get("related_work_only") or []
    if narrative:
        lines.append(f"### Discussed in related work only ({len(narrative)})")
        lines.append("")
        lines.append(
            "Works that appear only in "
            "[docs/09-related-work.md](../09-related-work.md): no code, no "
            "evaluation and no reference in the paper. They were invisible to "
            "every check until 2026-09-03, which is what made the "
            "reconciliation paper-to-matrix rather than bidirectional. A "
            "declared identifier must appear in that document."
        )
        lines.append("")
        lines.append("| Source id | Identifier | Section | Work | Note |")
        lines.append("|-----------|------------|---------|------|------|")
        for w in sorted(narrative, key=lambda x: str(x.get("id", ""))):
            ident = next(
                (f"{f}:{w[f]}" for f in IDENTIFIER_FIELDS if w.get(f)), "none")
            note = (w.get("note", "") or "none").strip().replace("\n", " ")
            lines.append(
                f"| `{w.get('id', '?')}` | {ident} | "
                f"{_lit_link(str(w.get('section', 'none')))} | "
                f"{w.get('work', 'none')} | {note} |")
        lines.append("")

    idents = bib.get("code_identifiers") or []
    if idents:
        lines.append(f"### Citation identifiers found in the package ({len(idents)})")
        lines.append("")
        lines.append(
            "Reverse scan: every `arXiv:` and `RFC` identifier appearing in "
            "`remora/**/*.py`, with the files that carry it. The generator "
            "fails on an identifier that is in the code but not here, and on "
            "one that is here but no longer in the code. Presence is a "
            "citation, never an implementation claim - several of these are "
            "cited precisely to record what REMORA does **not** do."
        )
        lines.append("")
        lines.append("| Identifier | Work | Code | Recorded as | Note |")
        lines.append("|------------|------|------|-------------|------|")
        for w in sorted(idents, key=lambda x: str(x.get("identifier", ""))):
            code = ", ".join(_code_link(c) for c in (w.get("code") or [])) or "none"
            note = (w.get("note", "") or "none").strip().replace("\n", " ")
            rec = w.get("recorded_as")
            rec_s = f"`{rec}`" if rec else "none"
            lines.append(
                f"| {w.get('identifier', '?')} | {w.get('work', 'none')} | "
                f"{code} | {rec_s} | {note} |")
        lines.append("")
    return lines


def render(data: dict) -> str:
    lines: list[str] = []
    lines.append("<!-- GENERATED FILE. DO NOT EDIT.")
    lines.append("     Source: docs/research/research_control_matrix_v1.yaml")
    lines.append("     Regenerate: python scripts/generate_research_control_matrix.py -->")
    lines.append("")
    lines.append("# REMORA Research Control Matrix")
    lines.append("")
    lines.append(
        "The machine-checked chain from research source to tested code, one row "
        "per research line. Every code and test path below is verified to exist "
        "on disk by CI; the literature narrative lives in "
        "[docs/09-related-work.md](../09-related-work.md)."
    )
    lines.append("")
    lines.append(
        f"Source of truth: `docs/research/research_control_matrix_v1.yaml` "
        f"(schema {data.get('schema_version')}, updated {data.get('updated')})."
    )
    lines.append("")
    lines.append(
        "Three maturity notions are kept apart. A line's **maturity** here says "
        "how far the research idea is implemented and tested. The capability "
        "register (`docs/assurance/capability_register_v1.yaml`) says how far a "
        "mechanism is wired: library, reference path, API path. The activation "
        "manifest (ADR-UE-03) says what a deployment runs it as; "
        "`GET /v1/system/capabilities` reports that effective mode. A line "
        "naming a capability inherits none of its status, and neither raises "
        "the other."
    )
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| ID | Research line | Controls | Maturity |")
    lines.append("|----|---------------|----------|----------|")
    for e in data["entries"]:
        controls = ", ".join(f"`{c}`" for c in e["controls"])
        lines.append(
            f"| {e['id']} | {e['title']} | {controls} | `{e['maturity']}` |"
        )
    lines.append("")
    for e in data["entries"]:
        lines.append(f"## {e['id']}; {e['title']}")
        lines.append("")
        if e.get("in_code_citation"):
            cite_note = f" (cited in code; anchor `{e['citation_anchor']}`; CI-verified)"
        else:
            cite_note = " (idea family / generic construct; attributed via docs/09-related-work.md, not cited in code)"
        lines.append(f"- Source: {e['source']['citation']}{cite_note}")
        for s in e["source"].get("sections", []) or []:
            lines.append(f"  - {s}")
        for b in e["source"].get("builds_on", []) or []:
            lines.append(f"  - builds on: {b}")
        lines.append(f"- Concepts: {', '.join(e['concepts'])}")
        lines.append(f"- REMORA controls: {', '.join(e['controls'])}")
        if e.get("capabilities"):
            names = _capability_names()
            lines.append("- Capability register: " + "; ".join(
                f"{c} ({names.get(c, '?')})" for c in e["capabilities"]))
        lines.append("- Code: " + ", ".join(_code_link(p) for p in e["code"]))
        tests = e.get("tests") or []
        lines.append(
            "- Tests: "
            + (", ".join(_code_link(p) for p in tests) if tests else "none")
        )
        lines.append(f"- Evidence: {e['evidence']}")
        lines.append(f"- Maturity: `{e['maturity']}`")
        lines.append(f"- Scope boundary: {e['scope_boundary']}")
        lines.append(f"- Literature: {_lit_link(e['related_work_section'])}")
        lines.append(f"- Landscape (local compendium): {_landscape_line(e)}")
        lines.append("")
    lines.extend(_reverse_indexes(data["entries"]))
    lines.extend(_traceability_section(data))
    lines.extend(_bibliography_section(data))
    lines.extend(_landscape_coverage(data))
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str]) -> int:
    check = "--check" in argv
    data = _load()
    errors = validate(data)
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1
    rendered = render(data)
    if check:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current != rendered:
            print(
                "ERROR: docs/research/research_control_matrix.generated.md is "
                "stale; run: python scripts/generate_research_control_matrix.py",
                file=sys.stderr,
            )
            return 1
        print("research control matrix: up to date")
        return 0
    OUTPUT.write_text(rendered, encoding="utf-8", newline="\n")
    print(f"wrote {OUTPUT.relative_to(ROOT)} ({len(data['entries'])} entries)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
