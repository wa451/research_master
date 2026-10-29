"""Shared evaluation helpers for sequence metrics."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Sequence, Tuple


@dataclass(frozen=True)
class EvaluationResult:
    """Evaluation metrics and matched items."""

    tp: int
    fp: int
    fn: int
    precision: float
    recall: float
    f1: float
    tp_items: List[Tuple[List[str], List[int]]]
    fp_items: List[List[str]]
    fn_items: List[List[str]]


def load_sequences(path: Path) -> List[List[str]]:
    """Load sequences from a JSON list.

    Supported formats:
    1) [["状態1", "状態2"], ...]
    2) [{"パターン名": "...", "遷移のパターン": ["状態1", ...]}, ...]
    """
    if not path.exists():
        raise FileNotFoundError(f"ファイルが見つかりません: {path}")

    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError(f"不正な形式です（配列が必要）: {path}")

    normalized: List[List[str]] = []
    for i, item in enumerate(payload):
        if isinstance(item, list):
            if not all(isinstance(x, str) for x in item):
                raise ValueError(f"不正なパターン形式です: index={i}, path={path}")
            normalized.append(item)
            continue

        if isinstance(item, dict):
            seq = item.get("遷移のパターン")
            if seq is None:
                seq = item.get("遷移のシーケンス")
            if seq is None:
                seq = item.get("sequence")
            if not isinstance(seq, list) or not all(isinstance(x, str) for x in seq):
                raise ValueError(f"不正なパターン形式です: index={i}, path={path}")
            normalized.append(seq)
            continue

        raise ValueError(f"不正な要素形式です: index={i}, path={path}")
    return normalized


def load_sequences_from_state_count_json(path: Path) -> List[List[str]]:
    """Load sequences from state_sequence_counts.json format."""
    if not path.exists():
        raise FileNotFoundError(f"ファイルが見つかりません: {path}")

    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError(f"不正な形式です（配列が必要）: {path}")

    normalized: List[List[str]] = []
    for i, item in enumerate(payload):
        if not isinstance(item, dict):
            raise ValueError(f"不正な要素形式です（objectが必要）: index={i}, path={path}")
        seq = item.get("sequence")
        if not isinstance(seq, list) or not all(isinstance(x, str) for x in seq):
            raise ValueError(f"sequence が不正です: index={i}, path={path}")
        normalized.append(seq)

    return normalized


def is_contiguous_subsequence(shorter: Sequence[str], longer: Sequence[str]) -> bool:
    """Return True if shorter is a contiguous subsequence of longer."""
    n, m = len(shorter), len(longer)
    if n == 0 or n > m:
        return False
    for start in range(m - n + 1):
        if list(longer[start : start + n]) == list(shorter):
            return True
    return False


def is_match(
    seq_llm: Sequence[str],
    seq_base: Sequence[str],
    allow_base_contains_llm: bool,
    allow_llm_contains_base: bool,
) -> bool:
    """Return True if two sequences match under containment rules."""
    if list(seq_llm) == list(seq_base):
        return True

    if allow_llm_contains_base and is_contiguous_subsequence(seq_base, seq_llm):
        return True

    if allow_base_contains_llm and is_contiguous_subsequence(seq_llm, seq_base):
        return True

    return False


def compute_metrics(
    baseline_results: Sequence[Sequence[str]],
    llm_results: Sequence[Sequence[str]],
    allow_base_contains_llm: bool,
    allow_llm_contains_base: bool,
) -> EvaluationResult:
    """Compute TP/FP/FN, precision/recall/f1 with one-to-one matching."""
    tp_items: List[Tuple[List[str], List[int]]] = []
    fp_items: List[List[str]] = []

    # Maximum cardinality one-to-one matching; containment must not depend on input order.
    from collections import deque
    edges = {i: sorted((j for j, base in enumerate(baseline_results)
                        if is_match(seq, base, allow_base_contains_llm, allow_llm_contains_base)),
                       key=lambda j: (tuple(baseline_results[j]), j))
             for i, seq in enumerate(llm_results)}
    matched_base = {}
    matched_llm = {}
    for origin in sorted(edges, key=lambda i: (tuple(llm_results[i]), i)):
        queue = deque([origin])
        parents = {origin: None}
        via = {}
        free = None
        while queue and free is None:
            current = queue.popleft()
            for target in edges[current]:
                if target not in matched_base:
                    free = (current, target)
                    break
                following = matched_base[target]
                if following not in parents:
                    parents[following] = current
                    via[following] = target
                    queue.append(following)
        if free is not None:
            current, target = free
            while current is not None:
                matched_llm[current] = target
                matched_base[target] = current
                previous = parents[current]
                if previous is not None:
                    target = via[current]
                current = previous
    for i, seq in enumerate(llm_results):
        if i in matched_llm:
            tp_items.append((list(seq), [matched_llm[i]]))
        else:
            fp_items.append(list(seq))
    unmatched_base_indices = set(range(len(baseline_results))) - set(matched_base)

    fn_items = [list(baseline_results[i]) for i in sorted(unmatched_base_indices)]

    tp = len(tp_items)
    fp = len(fp_items)
    fn = len(fn_items)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    return EvaluationResult(
        tp=tp,
        fp=fp,
        fn=fn,
        precision=precision,
        recall=recall,
        f1=f1,
        tp_items=tp_items,
        fp_items=fp_items,
        fn_items=fn_items,
    )


def format_seq(seq: Sequence[str]) -> str:
    """Format a sequence for display."""
    return " -> ".join(seq)


def build_report_text(
    baseline_results: Sequence[Sequence[str]],
    llm_results: Sequence[Sequence[str]],
    result: EvaluationResult,
    allow_base_contains_llm: bool,
    allow_llm_contains_base: bool,
) -> str:
    """Build a human-readable evaluation report text."""
    lines: List[str] = []
    lines.append("=" * 80)
    lines.append("パターン評価レポート")
    lines.append("=" * 80)
    lines.append(f"ベースライン系列数                 : {len(baseline_results)}")
    lines.append(f"LLM系列数                          : {len(llm_results)}")
    lines.append(f"ベースラインがLLMを包含を許可      : {allow_base_contains_llm}")
    lines.append(f"LLMがベースラインを包含を許可      : {allow_llm_contains_base}")
    lines.append("-" * 80)
    lines.append(f"TP                                 : {result.tp}")
    lines.append(f"FP                                 : {result.fp}")
    lines.append(f"FN                                 : {result.fn}")
    lines.append(f"Precision                          : {result.precision:.3f}")
    lines.append(f"Recall                             : {result.recall:.3f}")
    lines.append(f"F1-score                           : {result.f1:.3f}")
    lines.append("=" * 80)

    lines.append(f"[TP一覧: {len(result.tp_items)}件] LLM系列 と マッチした baseline index")
    if not result.tp_items:
        lines.append("  なし")
    for seq, matched_indices in result.tp_items:
        lines.append(f"  - {format_seq(seq)}")
        lines.append(f"    matched_baseline_indices: {matched_indices}")

    lines.append(f"[FP一覧: {len(result.fp_items)}件] LLM系列でマッチしなかったもの")
    if not result.fp_items:
        lines.append("  なし")
    for seq in result.fp_items:
        lines.append(f"  - {format_seq(seq)}")

    lines.append(f"[FN一覧: {len(result.fn_items)}件] baseline系列でカバーされなかったもの")
    if not result.fn_items:
        lines.append("  なし")
    for seq in result.fn_items:
        lines.append(f"  - {format_seq(seq)}")

    return "\n".join(lines)
