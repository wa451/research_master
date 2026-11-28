from __future__ import annotations

import ast
import hashlib
import unittest
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
EXPECTED_SHA256 = {
    "prompts/pattern_extraction_prompt.md": (
        "a7c10d4ffd1350c51311855bab57ba7fa3341d0fa480762ab233e019543a45c6"
    ),
    "prompts/direct_log_pattern_extraction_prompt.md": (
        "b3895be95c9c1abbc47af4443b90b20d34556402a890d0bda57a71448caa49c0"
    ),
    "prompts/evaluation6_strict_ablation_prompt.md": "930f1a256bf990ccc2ad562b88bd9c1d54e359eeb1b4f8e2b60e2e9a5850f340",
}


# Freeze prompt assembly while permitting authorized checkpoint/ingestion repairs.
EXPECTED_PROMPT_CODE_SHA256 = {'src/behavior_pattern_mining/llm/pattern_extractor.py': 'db051e2a0a4fecbf287d9c4203f01d24a16bb540f145a5e08719cd1a4ca7d8af', 'src/behavior_pattern_mining/llm/direct_log_extractor.py': 'ead54c689561d6946221a40d103197ed828d8b65cbb27a7e0a762e85125cc119'}


class LLMPromptFilesUnchangedTests(unittest.TestCase):
    def test_prompt_files_and_prompt_generation_modules_are_unchanged(self) -> None:
        actual = {
            relative_path: hashlib.sha256(
                (ROOT_DIR / relative_path).read_bytes()
            ).hexdigest()
            for relative_path in EXPECTED_SHA256
        }
        self.assertEqual(actual, EXPECTED_SHA256)

    def test_prompt_assembly_code_is_unchanged(self) -> None:
        actual = {}
        for relative_path in EXPECTED_PROMPT_CODE_SHA256:
            tree = ast.parse((ROOT_DIR / relative_path).read_text(encoding="utf-8"))
            nodes = [node for node in tree.body if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and ("prompt" in node.name or node.name in {"mode_label_from_path", "build_user_message", "build_mode_user_message"})
            ) or (isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id.startswith("PROMPT")
                for target in node.targets
            ))]
            actual[relative_path] = hashlib.sha256(
                ast.dump(ast.Module(body=nodes, type_ignores=[])).encode()
            ).hexdigest()
        self.assertEqual(actual, EXPECTED_PROMPT_CODE_SHA256)


if __name__ == "__main__":
    unittest.main()
