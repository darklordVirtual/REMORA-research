# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Strict raw-JSON admission for the execution surface.

Security-relevant execution requests reach the authority logic as values a
general JSON parser has already produced. That parser is permissive where
RFC 8259 leaves room and RFC 7493 (I-JSON) does not: when a member name is
repeated the last value silently wins, ``NaN`` and ``Infinity`` are accepted
as numbers, and a lone ``\\uD800`` escape becomes an unpaired surrogate code
point inside a Python string. ``canonical_tool_call_hash`` is computed from
the parsed value, so two wire bodies that differ in a way the parser
collapses hash the same and only one of them is what the signer saw.

This module admits or refuses the *bytes* before the framework decodes them.
It never changes a value: a body that passes is handed to the framework
unchanged, so every request that was valid before this guard existed parses
to the same object and hashes the same. The guard can only refuse.

Refused, with a stable ``code``:

``json_too_large``          body above ``REMORA_MAX_EXECUTION_JSON_BYTES``
``json_invalid_utf8``       bytes that are not strict UTF-8 (including
                            encoded surrogates and a leading BOM)
``json_too_deep``           nesting beyond ``REMORA_MAX_EXECUTION_JSON_DEPTH``
``json_duplicate_member``   a repeated object member name, compared after
                            escape decoding (``"a"`` and ``"\\u0061"`` are the
                            same name)
``json_non_finite_number``  ``NaN``, ``Infinity``, ``-Infinity`` or a
                            finite-looking literal overflowing to infinity
``json_unsafe_integer``     an integer literal beyond 2^53 - 1 in magnitude
                            (I-JSON, RFC 7493 section 2.2)
``json_unsafe_number``      a literal with a fraction or an exponent, of
                            magnitude 2^53 or more, that a double does not
                            read back as written (``9007199254740993.0``
                            is read as ``9007199254740992.0``)
``json_unpaired_surrogate`` a string containing a lone surrogate code point
``json_nul_character``      a string containing U+0000, which Postgres JSONB
                            cannot store, so the audit chain could not either
``json_noncharacter``       a string containing a Unicode noncharacter
                            (I-JSON, RFC 7493 section 2.1)
``json_malformed``          anything else the strict decoder refuses

Not done here, deliberately: no Unicode normalisation, no re-serialisation,
no number conversion (integers stay integers; the framework's own parser
decides exactly as before), no refusal of a fraction or an exponent as such (a tool
argument such as a setpoint is legitimately fractional; below 2^53 a literal with
more digits than a double holds is still rounded, by less than one), no change to ``remora/json-sorted-v1`` or to any
stored signature. The guard is scoped by path prefix to the surfaces that
compute a tool-call hash; everything else passes through untouched.
"""
from __future__ import annotations

import json
import math
import os
from collections.abc import Callable, Iterable
from decimal import Decimal, InvalidOperation
from typing import Any

STRICT_PATH_PREFIXES: tuple[str, ...] = ("/v1/execution/", "/v1/assess")
#: Bodies on these paths are recorded, not hashed as a tool call, so they are
#: held to :func:`refuse_unstorable_values` only.
STORED_TEXT_PATH_PREFIXES: tuple[str, ...] = (
    "/v1/review", "/v1/follow-up", "/v1/evidence", "/v1/rerun")
STRICT_METHODS: frozenset[bytes | str] = frozenset({"POST", "PUT", "PATCH"})

DEFAULT_MAX_BYTES = 1_048_576  # matches REMORA_MAX_REQUEST_BYTES' default
DEFAULT_MAX_DEPTH = 32

REFUSAL_CODES: tuple[str, ...] = (
    "json_too_large",
    "json_invalid_utf8",
    "json_too_deep",
    "json_duplicate_member",
    "json_non_finite_number",
    "json_unsafe_integer",
    "json_unsafe_number",
    "json_unpaired_surrogate",
    "json_nul_character",
    "json_noncharacter",
    "json_null_character",
    "json_malformed",
)


class StrictJsonRefusal(ValueError):
    """The body was refused before parsing. ``code`` is one of REFUSAL_CODES."""

    def __init__(self, code: str, detail: str) -> None:
        if code not in REFUSAL_CODES:  # pragma: no cover - programming error
            raise ValueError(f"unknown refusal code {code!r}")
        super().__init__(detail)
        self.code = code
        self.detail = detail


def _positive_int(raw: str, default: int) -> int:
    raw = raw.strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        return default
    return value if value > 0 else default


# The two reads name their keys literally so the credential-topology gate
# (scripts/check_credential_topology.py) can resolve them statically.
def max_execution_json_bytes() -> int:
    return _positive_int(os.getenv("REMORA_MAX_EXECUTION_JSON_BYTES", ""), DEFAULT_MAX_BYTES)


def max_execution_json_depth() -> int:
    return _positive_int(os.getenv("REMORA_MAX_EXECUTION_JSON_DEPTH", ""), DEFAULT_MAX_DEPTH)


# ── scanning helpers (linear, no recursion) ─────────────────────────────────

def _check_depth(text: str, max_depth: int) -> None:
    """Refuse nesting deeper than ``max_depth`` without recursing.

    A string-aware scan: brackets inside string literals do not count. The
    scan does not validate the JSON; the decoder does that afterwards. It
    only guarantees the decoder is never asked to recurse past the cap.
    """
    depth = 0
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "{[":
            depth += 1
            if depth > max_depth:
                raise StrictJsonRefusal(
                    "json_too_deep", f"nesting exceeds {max_depth} levels"
                )
        elif ch in "}]":
            depth -= 1


def _is_noncharacter(code_point: int) -> bool:
    return 0xFDD0 <= code_point <= 0xFDEF or (code_point & 0xFFFE) == 0xFFFE


def _check_text(value: str) -> None:
    for ch in value:
        cp = ord(ch)
        if cp == 0:
            raise StrictJsonRefusal(
                "json_nul_character", "string contains U+0000"
            )
        if 0xD800 <= cp <= 0xDFFF:
            raise StrictJsonRefusal(
                "json_unpaired_surrogate", "string contains an unpaired surrogate"
            )
        if _is_noncharacter(cp):
            raise StrictJsonRefusal(
                "json_noncharacter", "string contains a Unicode noncharacter"
            )


def _check_strings(value: Any) -> None:
    """Walk the decoded value iteratively; refuse bad code points anywhere."""
    stack: list[Any] = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            _check_text(item)
        elif isinstance(item, dict):
            for key, child in item.items():
                _check_text(key)
                stack.append(child)
        elif isinstance(item, list):
            stack.extend(item)


def _unique_members(pairs: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise StrictJsonRefusal(
                "json_duplicate_member", f"duplicate object member {key!r}"
            )
        out[key] = value
    return out


def _refuse_constant(name: str) -> Any:
    raise StrictJsonRefusal("json_non_finite_number", f"{name} is not a JSON number")


def _finite_float(literal: str) -> float:
    # json.loads normally converts 1e9999 to inf without invoking
    # parse_constant. Deny that overflow before the framework reparses it.
    value = float(literal)
    if not math.isfinite(value):
        raise StrictJsonRefusal(
            "json_non_finite_number",
            f"{literal} does not represent a finite JSON number",
        )
    if abs(value) > MAX_SAFE_INTEGER:
        # From 2^53 a double no longer holds every integer, so a literal can be
        # read as a neighbouring whole number: 9007199254740993.0 arrives as
        # 9007199254740992.0, the change _safe_int refuses for the literal
        # without the ".0". Admit only a literal the double reads back as
        # written (1e21, 1.5e300); the comparison is exact, in decimal.
        try:
            as_written = Decimal(literal) == Decimal(repr(value))
        except InvalidOperation:  # pragma: no cover - the decoder's grammar is Decimal's
            as_written = False
        if not as_written:
            raise StrictJsonRefusal(
                "json_unsafe_number",
                "number literal of magnitude 2^53 or more is not read back as "
                "written; send it as a string",
            )
    return value


#: The largest magnitude every IEEE 754 double reader holds exactly
#: (JavaScript's ``Number.MAX_SAFE_INTEGER``). The Worker edge refuses the
#: same literals (``workers/*/src/json_numbers.ts``, ``unsafe_integer``).
MAX_SAFE_INTEGER = 2 ** 53 - 1


def _safe_int(literal: str) -> int:
    # Python holds the integer exactly, so nothing diverges inside REMORA. A
    # reader that parses numbers as doubles (a proxy, a reviewer's tool, a
    # downstream executor) holds a neighbouring value over the same bytes.
    try:
        value = int(literal)
    except ValueError as exc:  # beyond the interpreter's digit limit
        raise StrictJsonRefusal(
            "json_unsafe_integer", "integer literal is too long to read"
        ) from exc
    if abs(value) > MAX_SAFE_INTEGER:
        raise StrictJsonRefusal(
            "json_unsafe_integer",
            "integer literal is beyond 2^53 - 1 in magnitude; send it as a string",
        )
    return value


# ── the admission function ─────────────────────────────────────────────────

def admit_strict_json(
    raw: bytes,
    *,
    max_bytes: int | None = None,
    max_depth: int | None = None,
) -> Any:
    """Admit ``raw`` as strict JSON or raise :class:`StrictJsonRefusal`.

    Returns the decoded value for callers that want it (tests, tooling). The
    middleware discards it: the framework decodes the same bytes itself, so
    the admitted request is exactly the request that would have arrived
    without this guard.
    """
    limit = max_bytes if max_bytes is not None else max_execution_json_bytes()
    depth = max_depth if max_depth is not None else max_execution_json_depth()
    if len(raw) > limit:
        raise StrictJsonRefusal("json_too_large", f"body exceeds {limit} bytes")
    try:
        text = raw.decode("utf-8")  # strict: refuses invalid sequences and CESU surrogates
    except UnicodeDecodeError as exc:
        raise StrictJsonRefusal("json_invalid_utf8", "body is not valid UTF-8") from exc
    if text.startswith("﻿"):
        raise StrictJsonRefusal("json_invalid_utf8", "body starts with a byte order mark")
    _check_depth(text, depth)
    try:
        value = json.loads(
            text, object_pairs_hook=_unique_members,
            parse_constant=_refuse_constant, parse_float=_finite_float,
            parse_int=_safe_int,
        )
    except StrictJsonRefusal:
        raise
    except (ValueError, RecursionError) as exc:
        raise StrictJsonRefusal("json_malformed", "body is not well-formed JSON") from exc
    _check_strings(value)
    return value


def refuse_unstorable_values(raw: bytes) -> None:
    """Refuse a body with a value a record cannot hold; admit any other.

    That is a string with no UTF-8 form, a string with U+0000 (PostgreSQL's
    text and JSONB have none) and a number that is not finite (not JSON). The
    write failed, or the 422 that quoted the value did, so the caller got a
    500. A body that does not parse is left to the framework, which answers
    for it.
    """
    try:
        pending: list[Any] = [json.loads(raw)]
    except (ValueError, RecursionError):
        return
    while pending:
        value = pending.pop()
        if isinstance(value, str):
            try:
                value.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise StrictJsonRefusal(
                    "json_unpaired_surrogate", "string contains an unpaired surrogate"
                ) from exc
            if "\0" in value:
                raise StrictJsonRefusal("json_null_character", "string contains U+0000")
        elif isinstance(value, float) and not math.isfinite(value):
            raise StrictJsonRefusal("json_non_finite_number", "a number is not finite")
        elif isinstance(value, dict):
            pending.extend(value)
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)


# ── ASGI middleware ─────────────────────────────────────────────────────────

def _route_path(scope: Any) -> str:
    """The path the router matches: ``scope["path"]`` without ``root_path``.

    Behind a proxy mounted at a prefix, ``scope["path"]`` starts with the
    prefix, so a comparison against ``/v1/...`` missed and the body reached the
    route unchecked. The rule is the router's own (Starlette
    ``get_route_path``): a path that does not carry the prefix is used as it is.
    """
    path: str = scope.get("path", "")
    root_path: str = scope.get("root_path", "")
    if root_path and path.startswith(root_path + "/"):
        return path[len(root_path):]
    return path


def _path_is_guarded(path: str, prefixes: tuple[str, ...]) -> bool:
    return any(path.startswith(prefix) for prefix in prefixes)


class StrictJsonIngressMiddleware:
    """Refuse non-strict JSON bodies on the guarded paths; replay the rest.

    Buffers the request body (the outer body-size middleware bounds it),
    runs :func:`admit_strict_json`, and on success hands the original bytes
    to the application through a replacement ``receive``. On refusal it
    answers 400 with a JSON body carrying the stable ``code``. Non-HTTP
    scopes, other methods, other paths and empty bodies pass straight
    through.
    """

    def __init__(self, asgi_app: Any, prefixes: tuple[str, ...] = STRICT_PATH_PREFIXES,
                 admit: Callable[[bytes], Any] | None = None) -> None:
        self.app = asgi_app
        self.admit = admit or admit_strict_json
        self.prefixes = tuple(prefixes)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method") not in STRICT_METHODS
            or not _path_is_guarded(_route_path(scope), self.prefixes)
        ):
            await self.app(scope, receive, send)
            return

        chunks: list[bytes] = []
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] == "http.request":
                chunks.append(message.get("body", b""))
                if not message.get("more_body", False):
                    break
        raw = b"".join(chunks)

        if raw:
            try:
                self.admit(raw)
            except StrictJsonRefusal as refusal:
                await self._reject(send, refusal)
                return

        replayed = False

        async def replay() -> Any:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": raw, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)

    @staticmethod
    async def _reject(send: Any, refusal: StrictJsonRefusal) -> None:
        body = json.dumps({
            "detail": f"strict JSON admission refused the request body: {refusal.detail}",
            "code": refusal.code,
        }).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 400,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        })
        await send({"type": "http.response.body", "body": body})


__all__ = [
    "DEFAULT_MAX_BYTES",
    "DEFAULT_MAX_DEPTH",
    "REFUSAL_CODES",
    "STRICT_METHODS",
    "STORED_TEXT_PATH_PREFIXES",
    "STRICT_PATH_PREFIXES",
    "StrictJsonIngressMiddleware",
    "StrictJsonRefusal",
    "admit_strict_json",
    "max_execution_json_bytes",
    "max_execution_json_depth",
    "refuse_unstorable_values",
]
