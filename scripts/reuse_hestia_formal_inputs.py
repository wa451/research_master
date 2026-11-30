#!/usr/bin/env python3
"""Verify and copy Hestia preparation into a new release without regenerating data."""
from __future__ import annotations

import argparse
import ast
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'Hestia/src'))


def preparation_code_matches(old_source: Path, new_source: Path) -> bool:
    """Allow only stop/model dispatch changes outside native preparation."""
    folder = 'Hestia/src/smart_home_sim/experiments'
    old = ast.parse((old_source / folder / 'research.py').read_text())
    new = ast.parse((new_source / folder / 'research.py').read_text())
    def omit_execution(tree):
        tree = copy.deepcopy(tree)
        tree.body = [n for n in tree.body if not isinstance(n, ast.FunctionDef) or n.name not in {'_worker', 'extract'}]
        return ast.dump(tree, include_attributes=False)
    if omit_execution(old) != omit_execution(new):
        return False
    # The prepare action calls _worker with neither model nor stop path. Check
    # the only permitted _worker edits are inert for that invocation.
    old_worker = next(n for n in old.body if isinstance(n, ast.FunctionDef) and n.name == '_worker')
    new_worker = copy.deepcopy(next(n for n in new.body if isinstance(n, ast.FunctionDef) and n.name == '_worker'))
    if new_worker.args.args[-1].arg != 'stop_file':
        return False
    new_worker.args.args.pop()
    new_worker.args.defaults.pop()
    allowed = {'expected_model_id', 'stop_file is not None',
               'result.returncode == 76 and stop_file is not None and stop_file.exists()'}
    removed = [n for n in new_worker.body if isinstance(n, ast.If) and ast.unparse(n.test) in allowed]
    if {ast.unparse(n.test) for n in removed} != allowed:
        return False
    new_worker.body = [n for n in new_worker.body if n not in removed]
    if ast.dump(old_worker, include_attributes=False) != ast.dump(new_worker, include_attributes=False):
        return False
    def prepare_only(source):
        tree = ast.parse((source / folder / 'research_worker.py').read_text())
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        branch = next(n for n in ast.walk(main) if isinstance(n, ast.If) and ast.unparse(n.test) == "args.action == 'prepare'")
        branch.orelse = []
        return ast.dump(tree, include_attributes=False)
    return prepare_only(old_source) == prepare_only(new_source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--old-source', required=True, type=Path)
    parser.add_argument('--old-release', required=True, type=Path)
    parser.add_argument('--old-inputs', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if os.environ.get('BPM_ALLOW_EXTERNAL_API'):
        raise ValueError('input reuse is offline only')
    from src.behavior_pattern_mining.generation_release import active_release, check_release, read_json, sha256
    from smart_home_sim.experiments.research import research_provenance, verify_prepared
    release = active_release()
    if not release:
        raise ValueError('new verified release required')
    old_source, old_release, old_inputs, output = (p.resolve() for p in (args.old_source, args.old_release, args.old_inputs, args.output))
    old = check_release(old_release, old_source)
    if old['payload']['protocol'] != release['payload']['protocol'] or old['payload']['environment'] != release['payload']['environment']:
        raise ValueError('release protocol or environment changed')
    old_files, new_files = old['payload']['files'], release['payload']['files']
    def relevant(name):
        return (name.startswith(('src/', 'Hestia/src/', 'configs/')) or name in {
            'experiment_config.py', 'uv.lock', 'pyproject.toml', 'Hestia/uv.lock', 'Hestia/pyproject.toml',
            'scripts/run_build_network_from_labeled_casas.py', 'prompts/pattern_extraction_prompt.md'})
    exceptions = {'Hestia/src/smart_home_sim/experiments/research.py', 'Hestia/src/smart_home_sim/experiments/research_worker.py'}
    names = {name for name in set(old_files) | set(new_files) if relevant(name)} - exceptions
    if any(old_files.get(name) != new_files.get(name) for name in names) or not preparation_code_matches(old_source, ROOT):
        raise ValueError('preparation code or settings differ')
    if release['payload']['protocol']['protocol_id'] not in output.parts or output.exists():
        raise ValueError('output must be a new path in the release namespace')
    status = read_json(old_inputs / 'preparation_status.json')
    completed = status.get('completed', [])
    if status.get('release') != old['sha256'] or status.get('complete') is not True or len(completed) != 72 or len(set(completed)) != 72:
        raise ValueError('old preparation grid is incomplete')
    old_provenance = research_provenance(old_source)
    old_provenance['adapter_sha256'] = sha256(old_source / 'Hestia/src/smart_home_sim/experiments/research_worker.py')
    new_provenance = research_provenance(ROOT)
    if {k: v for k, v in old_provenance.items() if k != 'adapter_sha256'} != {k: v for k, v in new_provenance.items() if k != 'adapter_sha256'}:
        raise ValueError('preparation provenance differs')
    original_records = {}
    for relative in completed:
        run = (old_inputs / relative).resolve()
        if not run.is_relative_to(old_inputs) or read_json(run / 'prepared.json')['research'] != old_provenance:
            raise ValueError('old preparation provenance or path differs')
        original_records[relative] = (sha256(run / 'generated.json'), sha256(run / 'prepared.json'))
    env = {k: v for k, v in os.environ.items() if not k.startswith(('BPM_', 'PYTHON'))}
    env.update(BPM_GENERATION_RELEASE=str(old_release), PYTHONPATH=f'{old_source}:{old_source / "Hestia/src"}', PYTHONDONTWRITEBYTECODE='1')
    check = 'import json,sys;from pathlib import Path;from smart_home_sim.experiments.research import verify_prepared;p=Path(sys.argv[1]);s=json.loads((p/"preparation_status.json").read_text());[verify_prepared(p/r) for r in s["completed"]]'
    subprocess.run([str(old_source / '.venv/bin/python'), '-c', check, str(old_inputs)], cwd=old_source, env=env, check=True)
    shutil.copytree(old_inputs, output)
    provenance = []
    for relative in completed:
        run = output / relative
        generated, prepared = run / 'generated.json', run / 'prepared.json'
        old_generated, old_prepared = sha256(generated), sha256(prepared)
        if (old_generated, old_prepared) != original_records[relative]:
            raise ValueError('source preparation metadata changed during copying')
        record = read_json(generated); record['formal_release_sha256'] = release['sha256']
        generated.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
        record = read_json(prepared); record['formal_release_sha256'] = release['sha256']; record['research'] = new_provenance
        prepared.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
        verify_prepared(run)
        provenance.append({'run': relative, 'old_generated_sha256': old_generated, 'old_prepared_sha256': old_prepared,
                           'new_generated_sha256': sha256(generated), 'new_prepared_sha256': sha256(prepared)})
    (output / 'reuse_provenance.json').write_text(json.dumps({'old_release': old['sha256'], 'new_release': release['sha256'],
        'old_inputs': str(old_inputs), 'runs': provenance}, ensure_ascii=False, indent=2) + '\n')
    status['release'] = release['sha256']
    (output / 'preparation_status.json').write_text(json.dumps(status, ensure_ascii=False, indent=2) + '\n')
    print(f'verified and reused {len(provenance)} prepared runs; no API')


if __name__ == '__main__':
    main()
