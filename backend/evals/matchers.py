"""Tolerant answer matchers shared by the live test and the report generator.

The agent's result shape depends on the pipeline the LLM writes (field names,
nesting), so we match leniently: a numeric answer passes if the expected value
appears in the executed results (within tolerance) or in the answer text; a name
passes if it appears in the answer text or any returned value.
"""

from __future__ import annotations


def iter_numbers(obj):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        yield float(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from iter_numbers(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_numbers(v)


def iter_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_strings(v)


def number_matches(expected: float, ans, rel: float = 0.01) -> bool:
    """Pass if the expected number appears in the results (±rel) or the answer text."""
    tol = max(1.0, rel * abs(expected))
    if any(abs(n - expected) <= tol for n in iter_numbers(ans.results)):
        return True
    e = int(round(expected))
    return str(e) in ans.answer or f"{e:,}" in ans.answer


def name_matches(substr: str, ans) -> bool:
    """Pass if the expected name appears in the answer text or any result value."""
    low = substr.lower()
    if low in ans.answer.lower():
        return True
    return any(low in s.lower() for s in iter_strings(ans.results))
