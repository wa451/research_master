from pathlib import Path

import pytest

from smart_home_sim.experiments import research


def test_formal_invalid_output_never_archives_or_removes_checkpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prediction_dir = tmp_path / "predictions/llm"
    prediction_dir.mkdir(parents=True)
    output = prediction_dir / "llm_sequences.json"
    output.write_text("invalid output", encoding="utf-8")
    checkpoint = prediction_dir / "llm_mode_records_run1/state_transition_Morning.json"
    checkpoint.parent.mkdir()
    checkpoint.write_text("saved response", encoding="utf-8")
    pending = prediction_dir / "requests/1.pending"
    pending.parent.mkdir()
    pending.write_text("sent", encoding="utf-8")
    monkeypatch.setattr(research, "formal_release_sha", lambda: "release")

    with pytest.raises(ValueError, match="automatic archival"):
        research._archive_invalid_llm_output(tmp_path, 1, output)

    assert output.read_text(encoding="utf-8") == "invalid output"
    assert checkpoint.read_text(encoding="utf-8") == "saved response"
    assert pending.read_text(encoding="utf-8") == "sent"
    assert not (prediction_dir / "invalid_completed").exists()
