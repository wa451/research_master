"""Evaluation 7 accepts only model-specific fixed protocols."""
import copy
import json
from pathlib import Path

import pytest

from src.behavior_pattern_mining.evaluation.evaluation7_formal import (
    MODEL, OPUS_MODEL, _preprocessing_compatible, runtime_config, validate_protocol,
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


@pytest.mark.parametrize(("module", "used", "unrelated"), [
    ("aruba_formal_inputs.py", "verify_14_preparation", "prepare_154_inputs"),
    ("adl.py", "write_state_series_csv", "find_exact_occurrences"),
])
def test_opus_reuse_allows_only_unchanged_14day_functions(tmp_path, module, used, unrelated):
    origin = tmp_path / 'origin'
    source = origin / 'source/src/behavior_pattern_mining/evaluation'
    current = tmp_path / 'src/behavior_pattern_mining/evaluation'
    source.mkdir(parents=True)
    current.mkdir(parents=True)
    old = source / module
    new = current / old.name
    old.write_text(f'def {used}(path):\n    return path\n\ndef {unrelated}():\n    return 1\n')
    new.write_text(f'def {used}(path):\n    return path\n\ndef {unrelated}():\n    return 2\n')
    name = f'src/behavior_pattern_mining/evaluation/{module}'
    _preprocessing_compatible(tmp_path, origin, {name: 'old-hash'}, {name: 'new-hash'})
    new.write_text(f'def {used}(path):\n    return None\n')
    with pytest.raises(ValueError, match='前処理コードが変化'):
        _preprocessing_compatible(tmp_path, origin, {name: 'old-hash'}, {name: 'new-hash'})
