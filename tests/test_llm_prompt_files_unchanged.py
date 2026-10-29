from __future__ import annotations

import ast
import hashlib
import unittest
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
EXPECTED_SHA256 = {
    "prompts/pattern_extraction_prompt.md": (
        "935a08cd4e5930118d2c214d864a0e4501c5428db045345a3aac5c590b9e9f75"
    ),
    "prompts/direct_log_pattern_extraction_prompt.md": (
        "c33039e6e5fec9835e17d9dca34ccb6c4bb72f6142255c351d9cbb3afa3dd37f"
    ),
}


# Freeze prompt assembly while permitting authorized checkpoint/ingestion repairs.
EXPECTED_PROMPT_CODE_SHA256 = {'src/behavior_pattern_mining/llm/pattern_extractor.py': '6b22683788fcf834b47fac911cff2ee29c320a092221b14de5bf8cbd9ef618a7', 'src/behavior_pattern_mining/llm/direct_log_extractor.py': 'cf1a9f22bf7ec27346ca192e2f2fd7fc51f34889bf2373b67aae1d4d4f1997ba'}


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
                and ("prompt" in node.name or node.name == "mode_label_from_path")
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
