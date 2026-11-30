"""Only preparation-equivalent code can reuse Hestia input artifacts."""
from pathlib import Path
import shutil
import subprocess

from scripts.reuse_hestia_formal_inputs import preparation_code_matches

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = Path('Hestia/src/smart_home_sim/experiments')


def test_preparation_comparison_rejects_prepare_changes(tmp_path):
    old, new = tmp_path / 'old', tmp_path / 'new'
    for root in (old, new):
        (root / DIRECTORY).mkdir(parents=True)
    for name in ('research.py', 'research_worker.py'):
        original = subprocess.check_output(['git', 'show', f'cb34db8:{DIRECTORY / name}'], cwd=ROOT)
        (old / DIRECTORY / name).write_bytes(original)
        shutil.copyfile(ROOT / DIRECTORY / name, new / DIRECTORY / name)
    assert preparation_code_matches(old, new)
    worker = new / DIRECTORY / 'research_worker.py'
    worker.write_text(worker.read_text().replace('visualizer.extract_representative_states()',
                                                 'visualizer.extract_representative_states()\n        pass', 1))
    assert not preparation_code_matches(old, new)
