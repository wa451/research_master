"""The scoring-only reassessment must reject generation and external writes."""

import os
import unittest

from scripts.rescore_wake_up_ground_truth import DESTINATION, ROOT, SCORERS, guard


class OfflineRescoreGuardTests(unittest.TestCase):
    def test_network_and_subprocesses_are_rejected(self):
        for event in ("socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system"):
            with self.subTest(event=event), self.assertRaises(RuntimeError):
                guard(event, ())

    def test_protected_repository_writes_are_rejected(self):
        with self.assertRaises(RuntimeError):
            guard("open", (str(ROOT / "results/gpt-5.6-sol/pattern.json"), "w", os.O_WRONLY))
        with self.assertRaises(RuntimeError):
            guard("os.remove", (str(ROOT / "state/test.txt"), -1))
        with self.assertRaises(RuntimeError):
            guard("os.rename", (str(DESTINATION / "test.csv"), str(ROOT / "output/test.csv"), -1, -1))

    def test_reading_originals_and_writing_new_scores_are_allowed(self):
        guard("open", (str(ROOT / "results/gpt-5.6-sol/pattern.json"), "r", os.O_RDONLY))
        guard("open", (str(DESTINATION / "new_score.csv"), "w", os.O_WRONLY))

    def test_no_generation_entry_point_is_accepted(self):
        self.assertNotIn("run_evaluation6_strict_ablation.py", SCORERS)
        self.assertNotIn("run_llm_extraction.py", SCORERS)
        self.assertNotIn("evaluate_9_hestia.py", SCORERS)
        self.assertNotIn("evaluate_10_switchbot.py", SCORERS)


if __name__ == "__main__":
    unittest.main()
