from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from scripts.audit_support.artifact_aliases import canonical_artifact_path
from scripts.reaggregate_paper_statistics import Sources
from scripts import rescore_wake_up_ground_truth as rescoring


class ArtifactWorktreeAliasTests(unittest.TestCase):
    def test_absolute_saved_paths_are_hashed_under_their_worktree_alias(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);root=base/'checkout';root.mkdir()
            physical=base/'shared';physical.mkdir();(physical/'score.json').write_text('{}')
            (root/'results').mkdir();(root/'results/model').symlink_to(physical,target_is_directory=True)
            sources=Sources(root)
            path=sources.remember(physical/'score.json')
            self.assertEqual(path,root/'results/model/score.json')
            self.assertEqual(list(sources.hashes),['results/model/score.json'])
            sources.verify()
            with self.assertRaises(ValueError):canonical_artifact_path(root,base/'unrelated.json')

    def test_offline_guard_cannot_write_through_a_shared_artifact_alias(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);root=base/'checkout';root.mkdir()
            shared=base/'shared';shared.mkdir();(root/'results').mkdir()
            (root/'results/model').symlink_to(shared,target_is_directory=True)
            destination=root/'results/new-audit'
            with patch.object(rescoring,'ROOT',root),patch.object(rescoring,'DESTINATION',destination):
                with self.assertRaises(RuntimeError):rescoring.guard('open',(str(root/'results/model/old.json'),'w',os.O_WRONLY))
                with self.assertRaises(RuntimeError):rescoring.guard('os.remove',(str(shared/'old.json'),-1))
                rescoring.guard('open',(str(destination/'new.json'),'w',os.O_WRONLY))
