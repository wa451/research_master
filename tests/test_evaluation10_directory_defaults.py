from unittest.mock import patch

from app import streamlit_app


def test_opus_reuses_verified_sol_evaluation10_preparation_when_available(tmp_path):
    root = tmp_path
    opus_output = root / "output/claude-opus-5.5"
    opus_results = root / "results/claude-opus-5.5"
    sol_preparation = root / "output/gpt-6.2-sol/10_real_home_temporal_generalization/snapshot/preparation.json"
    sol_preparation.parent.mkdir(parents=True)
    sol_preparation.write_text("{}")
    common = {"model_id": "us.anthropic.claude-opus-5-5",
              "model_output_root": str(opus_output), "model_results_root": str(opus_results)}
    with patch.object(streamlit_app, "PROJECT_ROOT", root):
        output, results = streamlit_app.evaluation10_directory_defaults(common, "snapshot")
    assert output == "output/gpt-6.2-sol/10_real_home_temporal_generalization/snapshot"
    assert results == "results/claude-opus-5.5/10_real_home_temporal_generalization/snapshot"


def test_opus_uses_model_specific_evaluation10_preparation_when_sol_prep_is_missing(tmp_path):
    root = tmp_path
    common = {"model_id": "us.anthropic.claude-opus-5-5",
              "model_output_root": str(root / "output/claude-opus-5.5"),
              "model_results_root": str(root / "results/claude-opus-5.5")}
    with patch.object(streamlit_app, "PROJECT_ROOT", root):
        output, results = streamlit_app.evaluation10_directory_defaults(common, "snapshot")
    assert output == "output/claude-opus-5.5/10_real_home_temporal_generalization/snapshot"
    assert results == "results/claude-opus-5.5/10_real_home_temporal_generalization/snapshot"
