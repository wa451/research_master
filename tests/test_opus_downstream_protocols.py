import json
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts.prepare_downstream_release import OPUS_MODEL, SOL_MODEL, protocol_paths
from src.behavior_pattern_mining.generation_release import selection_release


ROOT = Path(__file__).resolve().parents[1]
PARENT_ID = "d243a2b55c528bf367c8b356c97330deb72a4f3c439ad4f48abf88f43cc16806"


@pytest.mark.parametrize("number", [5, 6, 8, 10])
def test_each_opus_evaluation_has_isolated_protocol_and_sol_selection_authority(number):
    config = json.loads((ROOT / f"configs/evaluation{number}_opus55.json").read_text())
    protocol_path, workspace, namespace = protocol_paths(OPUS_MODEL, f"評価{number}")
    assert protocol_path == f"configs/evaluation{number}_opus55.json"
    assert workspace == Path(f"artifacts/evaluation{number}_opus55")
    assert config["protocol_id"] == namespace == f"evaluation{number}_opus55_v1"
    assert config["models"] == [OPUS_MODEL]
    assert config["aruba"]["selection_model"] == SOL_MODEL
    assert config["selection_authority"]["model"] == SOL_MODEL
    assert config["selection_authority"]["opus_results_may_select_downstream_condition"] is False
    assert config["selection_parent_sha256"] == PARENT_ID


def test_opus_eval7_cannot_be_used_as_downstream_selection_parent(tmp_path):
    protocol = json.loads((ROOT / "configs/evaluation5_opus55.json").read_text())
    parent = json.loads((ROOT / "configs/evaluation7_gpt62_sol.json").read_text())
    parent_record = {"sha256": PARENT_ID, "payload": {"protocol": parent}}
    parent_path = tmp_path / "freeze_manifest.json"
    parent_path.write_text("fixture")
    release = {"sha256": "downstream", "payload": {"protocol": protocol}}
    with patch.dict("os.environ", {"BPM_SELECTION_RELEASE": str(parent_path)}), patch(
        "src.behavior_pattern_mining.generation_release.check_release", return_value=parent_record
    ):
        assert selection_release(release) == parent_record
        invalid = json.loads(json.dumps(release))
        invalid["payload"]["protocol"]["selection_authority"][
            "opus_results_may_select_downstream_condition"] = True
        with pytest.raises(ValueError, match="K/h authority"):
            selection_release(invalid)


def test_opus_has_no_evaluation9_downstream_protocol():
    with pytest.raises(ValueError, match="not enabled"):
        protocol_paths(OPUS_MODEL, "評価9")
    assert protocol_paths(SOL_MODEL, "評価9")[0] == "configs/downstream_gpt62_sol.json"
