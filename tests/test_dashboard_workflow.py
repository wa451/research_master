"""Dashboard regressions with only temporary files and offline commands."""
from pathlib import Path
import sys

import pytest

from app.activity_worker import launch_tracked
from app.aruba_scoring import scoring_command
from app.batch_runner import read_json, write_json
from app.evaluation7_selection import MANIFEST_PATH
from app.run_activity import discover_activity, generation_summary, lock_in_use
from src.behavior_pattern_mining.evaluation.evaluation7_formal import exclusive_lock


def test_generation_uses_outcomes_and_pending_instead_of_completed_count():
    normal = {"状態": "正常", "attempts": 1}
    empty = {"状態": "空結果", "attempts": 1}
    failed = {"状態": "失敗", "attempts": 2}
    complete = {"generation_complete": True, "processing_complete": True}
    state, progress, details = generation_summary([normal, empty], [complete], active=False)
    assert (state, progress, details["空結果"]) == ("正常完了", (2, 2), 1)
    state, progress, _ = generation_summary([normal, failed], [complete], active=False)
    assert (state, progress) == ("一部失敗", (2, 2))
    pending = {"状態": "pending", "attempts": 1}
    assert generation_summary([normal, pending], [complete], active=False)[0] == "配送状態不明・要確認"
    assert generation_summary([normal, pending], [complete], active=True, stopping=True)[0] == "中断処理中"
    assert generation_summary([normal], [{}], active=False, interrupted=True)[0] == "中断済み"


@pytest.mark.parametrize("returncode, expected", [(0, "正常完了"), (13, "失敗")])
def test_formal_worker_keeps_lock_and_history_across_processes(tmp_path, returncode, expected):
    lock = tmp_path / "fixture.lock"
    log = tmp_path / "fixture.log"
    # A separate open in the CLI must see the same held lock during execution.
    code = """
import fcntl, sys
with open(sys.argv[1], 'rb') as stream:
    try:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('worker held lock')
    else:
        sys.exit(91)
sys.exit(int(sys.argv[2]))
"""
    with exclusive_lock(lock) as descriptor:
        process = launch_tracked(tmp_path, [sys.executable, "-I", "-B", "-c", code, str(lock), str(returncode)],
                                 cwd=tmp_path, env={"BPM_ALLOW_EXTERNAL_API": "0"}, log=log,
                                 lock=lock, descriptors=(descriptor,), evaluations=("評価10",), title="採点")
    assert process.wait(timeout=15) == returncode
    assert not lock_in_use(lock)
    assert log.read_text().strip() == "worker held lock"
    job, = discover_activity(tmp_path)
    assert job.state == expected
    assert job.started and job.finished and job.log == log
    assert read_json(job.path)["returncode"] == returncode


def test_monitoring_never_creates_a_missing_lock(tmp_path):
    lock = tmp_path / "uncreated.lock"
    assert not lock_in_use(lock)
    assert not lock.exists()


@pytest.mark.parametrize("evaluation, expected_script", [
    ("評価5", "evaluate_adl_correspondence.py"),
    ("評価8", "evaluate_8_frequency_stratified_adl_consistency.py"),
])
def test_formal_aruba_scoring_uses_prepared_source_and_selected_runs(tmp_path, evaluation, expected_script):
    release = tmp_path / "frozen"
    inputs = tmp_path / "inputs"
    generated = tmp_path / "generated"
    destination_root = tmp_path / "results"
    write_json(inputs / "input_preparation_154.json", {
        "source": str(inputs / "source.txt"), "state_series": str(inputs / "state_series.csv"),
        "state_table": str(inputs / "states.txt"), "n_states": 30, "hamming_threshold": 3,
    })
    protocol = {"protocol_id": "test-protocol", "run_ids": [1, 2, 3, 4, 5],
                "aruba": {"match_mode": "exact", "min_overlap_ratio_for_true_label": .1}}
    argv, destination = scoring_command(release, {
        "evaluation": evaluation, "model_results_root": str(destination_root),
        "formal_selection": (tmp_path / MANIFEST_PATH, 30, 3),
    }, inputs, generated, protocol)
    assert str(release / "source/scripts" / expected_script) in argv
    assert str(tmp_path / MANIFEST_PATH) in argv
    assert str(generated / "llm_sequences_modes_30_3_154days_1.json") in argv
    assert argv[argv.index("--runs") + 1] == "5"
    assert str(inputs / "state_series.csv") in argv
    assert destination.is_relative_to(destination_root / "test-protocol" / release.name)
    assert "--allow-api" not in argv
    assert not destination.exists()
