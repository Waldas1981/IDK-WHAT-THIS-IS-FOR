"""Failure triage: stable fingerprints and severity classification."""

from __future__ import annotations

import hashlib
import re

SEVERITIES = ("critical", "high", "medium", "low", "informational")
INTEGRITY_TAGS = frozenset({"security", "integrity"})
ESSENTIAL_TAG = "essential"


def fingerprint(*, mutant: str | None, scenario_id: str, status: str, error_type: str | None,
                message: str | None) -> str:
    """Group equivalent failures. Digits are normalised so 'index 3' and 'index 7' cluster together."""
    normalised = re.sub(r"\d+", "N", message or "")
    raw = "|".join([mutant or "baseline", scenario_id, status, error_type or "", normalised])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def severity_for(status: str, tags: tuple[str, ...] | list[str], kind: str = "unit") -> str | None:
    """Map a non-passing outcome to a severity. Returns None for passing outcomes.

    - Security or data-integrity failures are critical.
    - Crashes and timeouts are high.
    - Inconclusive scenarios are low: the test is a gap, not a product defect.
    - Failures in essential functionality are high; everything else is medium.
    """
    if status == "pass":
        return None
    tagset = set(tags)
    if tagset & INTEGRITY_TAGS and status in ("fail", "error"):
        return "critical"
    if status in ("error", "timeout"):
        return "high"
    if status == "inconclusive":
        return "low"
    if ESSENTIAL_TAG in tagset:
        return "high"
    return "medium"
