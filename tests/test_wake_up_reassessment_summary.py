"""Label diagnostics must distinguish pooled binary and pattern-set metrics."""

import unittest

from scripts.summarize_wake_up_reassessment import binary_label_rows
from scripts.verify_wake_up_manuscript import pm, table_rows


class ReassessmentSummaryTests(unittest.TestCase):
    def row(self, truth, pred, **kwargs):
        return {"method": "proposed", "occurrence_status": "matched", "truth_status": "defined",
                "prediction_status": "valid", "true_adl_labels": truth, "pred_adl_labels": pred, **kwargs}

    def test_binary_label_counts_and_metrics_use_only_defined_occurrences(self):
        rows = [self.row("Toileting;Wake-up", "Wake-up"), self.row("Toileting", "Wake-up"),
                self.row("Wake-up", "", prediction_status="missing"),
                self.row("Wake-up", "Wake-up", occurrence_status="unmatched", truth_status="undefined")]
        result = {row["label"]: row for row in binary_label_rows(rows, "fixture", "after")}
        wake = result["Wake-up"]
        self.assertEqual((wake["tp"], wake["fp"], wake["fn"]), (1, 1, 1))
        self.assertEqual(wake["precision"], 0.5)
        self.assertEqual(wake["recall"], 0.5)
        self.assertEqual(wake["f1"], 0.5)
        self.assertEqual(wake["jaccard"], 1/3)
        self.assertEqual(wake["eligible_records"], 3)
        self.assertIsNone(result["Hygiene"]["recall"])
        self.assertIsNone(result["Hygiene"]["f1"])

    def test_invalid_prediction_is_not_partially_rewarded(self):
        result = binary_label_rows([self.row("Wake-up", "Wake-up", prediction_status="unknown")], "fixture", "after")
        wake = next(row for row in result if row["label"] == "Wake-up")
        self.assertEqual(wake["tp"], 0)
        self.assertEqual(wake["fn"], 1)

    def test_manuscript_rounding_keeps_sample_sd(self):
        self.assertEqual(pm(0.783960113960114, 0.07740796315495602), r"$0.784\pm0.077$")

    def test_manuscript_rows_are_scoped_to_the_named_table(self):
        text = r"""\label{wanted}
        Full & Sol & $0.784\pm0.077$ \\
        \end{table*}
        \label{unrelated}
        Strict & fable5 & $0.759\pm0.055$ \\
        \end{table*}"""
        self.assertEqual(table_rows(text, "wanted"), [["Full", "Sol", r"$0.784\pm0.077$"]])


if __name__ == "__main__":
    unittest.main()
