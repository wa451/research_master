"""Evaluation 7 accepts only model-specific fixed protocols."""
import copy
import json
from pathlib import Path

import pytest

from src.behavior_pattern_mining.evaluation.evaluation7_formal import (
    MODEL, OPUS_MODEL, runtime_config, validate_protocol,
)


def test_opus_protocol_preserves_fixed_grid_and_rejects_model_mixups():
    root = Path(__file__).resolve().parents[1]
    sol = json.loads((root / 'configs/evaluation7_gpt62_sol.json').read_text())
    opus = json.loads((root / 'configs/evaluation7_opus55.json').read_text())
    validate_protocol(sol)
    validate_protocol(opus)
    for name in ('runtime', 'transport', 'run_ids', 'time_bands', 'completion'):
        assert sol[name] == opus[name]
    assert {k: v for k, v in sol['aruba'].items() if k != 'selection_model'} == {
        k: v for k, v in opus['aruba'].items() if k != 'selection_model'}
    assert opus['models'] == [OPUS_MODEL]
    assert opus['aruba']['selection_model'] == MODEL
    assert opus['selection_authority'] == {
        'model': MODEL, 'opus_results_may_select_downstream_condition': False}
    assert runtime_config(opus).model_name == OPUS_MODEL
    bad = copy.deepcopy(opus)
    bad['models'] = sol['models']
    with pytest.raises(ValueError):
        validate_protocol(bad)
