"""Track artifacts shared into an isolated worktree without losing their aliases."""
from pathlib import Path
import os


ARTIFACT_TREES=('results','output','state','picture','data','new_labeled_data')


def artifact_aliases(root):
    root=Path(root)
    aliases=[]
    for name in ARTIFACT_TREES:
        path=root/name
        aliases.append(path)
        if path.is_dir() and not path.is_symlink():
            aliases.extend(child for child in path.iterdir() if child.is_symlink())
    return aliases


def canonical_artifact_path(root, path):
    """Return a root-relative reachable alias; reject unrelated external inputs."""
    root=Path(root).absolute()
    path=Path(os.path.abspath(path))
    if path==root or root in path.parents:
        return path
    physical=path.resolve()
    for alias in sorted(artifact_aliases(root),key=lambda p:len(p.parts),reverse=True):
        target=alias.resolve()
        if physical==target or target in physical.parents:
            return alias/physical.relative_to(target)
    raise ValueError(f'input is not reachable through the repository artifact roots: {path}')
