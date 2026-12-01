"""Show the observation prerequisite shared with saved Evaluation 6 scoring."""
import csv
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st

from src.behavior_pattern_mining.evaluation.period_splits import (
    casas_record_bounds,
    saved_casas_scoring_end,
)
from src.behavior_pattern_mining.generation_release import read_json


@st.cache_data(show_spinner=False)
def _observed_bounds(source: Path, signature: tuple[int, int]):
    return casas_record_bounds(source)


def render_scoring_end(repo: Path, manifest: Path, *, key: str) -> tuple[str, str | None]:
    reference = st.checkbox("日付境界までの参考採点", key=key)
    policy = "calendar-reference" if reference else "observed"
    try:
        selection = read_json(manifest)
        with (manifest.parent / "evaluation7_condition_summary_by_run.csv").open(encoding="utf-8") as stream:
            row = next((row for row in csv.DictReader(stream)
                        if int(row["n_states"]) == selection["n_states"]
                        and int(row["hamming_threshold"]) == selection["hamming_threshold"]), None)
        if row is None:
            raise ValueError("選定条件に紐づく14日版入力が見つかりません。")
        contract = read_json(Path(row["patterns_path"]).parent / "generation_contract.json")
        preparation = read_json(contract["payload"]["context"]["input_preparation"])
        source = Path(preparation["source"])
        if not source.is_absolute():
            source = repo / source
        day_one = datetime.fromisoformat(selection["generation_start"])
        start = day_one + timedelta(days=selection["test_start_day"] - 1)
        end = day_one + timedelta(days=selection["test_end_day"])
        stat = source.stat()
        bounds = _observed_bounds(source, (stat.st_size, stat.st_mtime_ns))
        scoring_end = saved_casas_scoring_end(bounds, start, end, policy=policy)
        label = "参考" if reference else "正式"
        st.caption(f"{label}採点 · Day {selection['test_start_day']}–{selection['test_end_day']} "
                   f"· {start} 以上 {scoring_end} 未満")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return policy, str(exc)
    return policy, None
