from pathlib import Path

import pytest

from smart_home_sim.experiments.research_worker import generation_prompt


def test_generation_prompt_uses_current_shared_prompt() -> None:
    root = Path(__file__).resolve().parents[2]
    path = root / "prompts/pattern_extraction_prompt.md"
    assert generation_prompt(path) == path.read_text(encoding="utf-8")


def test_generation_prompt_rejects_obsolete_resident_assumption(tmp_path: Path) -> None:
    path = tmp_path / "prompt.md"
    path.write_text("単身高齢者宅", encoding="utf-8")
    with pytest.raises(ValueError, match="obsolete resident"):
        generation_prompt(path)
