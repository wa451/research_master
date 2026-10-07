"""Evaluation 5 rate semantics; ADL support is not rationale faithfulness."""

from __future__ import annotations

import math
import statistics
from typing import Any, Sequence


FRAGMENTATION_DEFINITION = (
    "num_fragmented / num_evaluable_patterns when comparable pairs exist; "
    "otherwise null (N/A, no_comparable_pairs). Run mean/sample SD exclude N/A."
)


def fragmentation_fields(fragmented: int, evaluable: int, pairs: int) -> dict[str, Any]:
    """Keep the original evaluable-pattern denominator and the legacy rate."""
    if min(fragmented, evaluable, pairs) < 0 or fragmented > evaluable:
        raise ValueError("Invalid fragmentation counts")
    if pairs == 0 and fragmented:
        raise ValueError("Fragmented patterns require comparable pairs")
    if pairs and not evaluable:
        raise ValueError("Comparable pairs require evaluable patterns")
    legacy = fragmented / evaluable if evaluable else 0.0
    valid = pairs > 0
    return {
        "fragmentation_rate": legacy if valid else None,
        "fragmentation_rate_legacy": legacy,
        "fragmentation_status": "evaluated" if valid else "N/A",
        "fragmentation_reason": "" if valid else "no_comparable_pairs",
        "num_valid_fragmentation_runs": int(valid),
        "num_na_fragmentation_runs": int(not valid),
        "fragmentation_rate_num_valid_runs": int(valid),
        "fragmentation_rate_num_na_runs": int(not valid),
    }


def aggregate_fragmentation(rows: Sequence[dict], *, with_std: bool) -> dict[str, Any]:
    """Missing rates and explicit zero-pair legacy rows never enter the mean."""
    values = []
    legacy_values = []
    na_reasons = []
    for row in rows:
        value = row.get("fragmentation_rate")
        no_pairs = row.get("num_comparable_fragment_pairs") not in (None, "") and float(
            row["num_comparable_fragment_pairs"]
        ) == 0
        valid = value not in (None, "", "N/A") and row.get("fragmentation_status") != "N/A" and not no_pairs
        if valid and math.isfinite(float(value)):
            values.append(float(value))
        else:
            na_reasons.append("no_comparable_pairs" if no_pairs else row.get("fragmentation_reason") or "missing_fragmentation_rate")
        legacy = row.get("fragmentation_rate_legacy", value)
        legacy_value = float(legacy) if legacy not in (None, "", "N/A") else 0.0
        legacy_values.append(legacy_value if math.isfinite(legacy_value) else 0.0)
    valid_count = len(values)
    result = {
        "fragmentation_rate": statistics.mean(values) if values else None,
        "fragmentation_rate_legacy": statistics.mean(legacy_values) if legacy_values else None,
        "fragmentation_status": "evaluated" if values else "N/A",
        "fragmentation_reason": "" if values else (
            "no_comparable_pairs" if na_reasons and set(na_reasons) == {"no_comparable_pairs"}
            else "unavailable_fragmentation_rate"
        ),
        "num_valid_fragmentation_runs": valid_count,
        "num_na_fragmentation_runs": len(rows) - valid_count,
        "fragmentation_rate_num_valid_runs": valid_count,
        "fragmentation_rate_num_na_runs": len(rows) - valid_count,
    }
    if with_std:
        result["fragmentation_rate_std"] = (
            statistics.stdev(values) if len(values) > 1 else 0.0 if values else None
        )
        result["fragmentation_rate_legacy_std"] = (
            statistics.stdev(legacy_values) if len(legacy_values) > 1 else 0.0
        )
    return result
