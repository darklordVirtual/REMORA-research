# SPDX-License-Identifier: BUSL-1.1
"""Read-only diagnostics for one trusted snapshot. No grants or side effects.

All clocks are nonnegative integer ticks on one timeline. Callers authenticate
sources and establish a single issuer, distinct sensors and a single policy scope.
"""
from collections import Counter
from collections.abc import Iterable
from fractions import Fraction
from typing import NamedTuple


def _natural(n: int) -> int:
    if type(n) is not int or n < 0:
        raise ValueError("expected a nonnegative integer")
    return n


def _name(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected a nonempty identifier")
    return value


class Event(NamedTuple):
    sequence: int
    subject: str
    granted: bool


def status_at(events: Iterable[Event], subject: str, through: int) -> tuple[str, int | None]:
    """A gap before the last known decision cannot change that decision."""
    _natural(through)
    _name(subject)
    seen: dict[int, Event] = {}
    latest = 0
    for event in events:
        seq = _natural(event.sequence)
        if not seq or type(event.granted) is not bool:
            raise ValueError("expected a positive sequence and boolean decision")
        if seq > through:
            continue
        if seen.setdefault(seq, event) != event:
            raise ValueError("inconsistent issuer log")
        if _name(event.subject) == subject:
            latest = max(latest, seq)
    if sum(s > latest for s in seen) != through - latest:
        return "UNKNOWN", latest or None
    return ("ALLOW" if latest and seen[latest].granted else "DENY"), latest or None


class Version(NamedTuple):
    identifier: str
    start: int
    end: int | None


def version_at(versions: Iterable[Version], at: int, horizon: int) -> tuple[str, str, int]:
    """Sweep endpoints, using space proportional to version count, not horizon."""
    _natural(at)
    _natural(horizon)
    active = []
    delta: Counter[int] = Counter({0: 0, horizon: 0})
    ids: set[str] = set()
    for name, start, end in versions:
        if _name(name) in ids or (end is not None and _natural(end) <= start):
            raise ValueError("duplicate version or empty interval")
        ids.add(name)
        delta[min(_natural(start), horizon)] += 1
        delta[horizon if end is None else min(horizon, end)] -= 1
        if start <= at and (end is None or at < end):
            active.append(name)
    previous = count = ambiguous = 0
    for tick in sorted(delta):
        if count != 1:
            ambiguous += tick - previous
        count += delta[tick]
        previous = tick
    if len(active) == 1:
        return "APPLY", active[0], ambiguous
    return "REFUSE", "overlap" if active else "gap", ambiguous


def reading_bounds(samples: Iterable[tuple[int, int]], *, max_age: int, faulty: int,
                   threshold: int) -> tuple[str, int | None, int | None]:
    """Each pair is (value, age). The freshness limit is inclusive."""
    _natural(max_age)
    _natural(faulty)
    if type(threshold) is not int:
        raise ValueError("integer threshold required")
    values = []
    for value, age in samples:
        if type(value) is not int:
            raise ValueError("integer reading required")
        if _natural(age) <= max_age:
            values.append(value)
    if len(values) <= 2 * faulty:
        return "UNKNOWN", None, None
    values.sort()
    low, high = values[faulty], values[~faulty]
    if high <= threshold:
        return "ALLOW", low, high
    return ("DENY" if low > threshold else "UNKNOWN"), low, high


class Task(NamedTuple):
    tick: int
    status: str
    quality: int


def completion(tasks: Iterable[Task], *, start: int, end: int, minimum: Fraction,
               weighted: bool) -> tuple[str, Fraction | None, Fraction | None]:
    if _natural(start) > _natural(end) or type(weighted) is not bool:
        raise ValueError("invalid interval or method")
    if not isinstance(minimum, Fraction) or not 0 <= minimum <= 1:
        raise ValueError("expected a rational minimum in [0,1]")
    total = completed = points = 0
    for tick, status, quality in tasks:
        if status not in ("completed", "pending", "failed", "abandoned") or _natural(quality) > 4:
            raise ValueError("invalid task")
        if start <= _natural(tick) < end and status != "pending":
            total += 1
            if status == "completed":
                completed += 1
                points += quality
    if not total:
        return "UNKNOWN", None, None
    strict = Fraction(completed, total)
    quality_score = Fraction(points, 4 * total)
    score = quality_score if weighted else strict
    return ("ALLOW" if score >= minimum else "DENY"), strict, quality_score


def retention_summary(requests: Iterable[tuple[int, str, str]], *,
                      retention: int | None = None) -> tuple[int, int, int, str]:
    """Counterfactual replay analysis for one scope. Never expires live records."""
    if retention is not None and not _natural(retention):
        raise ValueError("retention must be positive or permanent")
    prior: dict[str, tuple[int, str]] = {}
    totals: Counter[str] = Counter()
    last = "EMPTY"
    clock = 0
    for tick, key, fingerprint in requests:
        if _natural(tick) < clock:
            raise ValueError("out-of-order request")
        clock = tick
        old = prior.get(_name(key))
        _name(fingerprint)
        if old is None or (retention is not None and tick - old[0] >= retention):
            prior[key] = (tick, fingerprint)
            last = "EXECUTE"
        else:
            last = "DUPLICATE" if old[1] == fingerprint else "CONFLICT"
        totals[last] += 1
    return totals["EXECUTE"], totals["DUPLICATE"], totals["CONFLICT"], last
