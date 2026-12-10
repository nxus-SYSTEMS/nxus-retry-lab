"""Check the retry lab's project-specific walkthrough and control coverage."""

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class RetryWalkthroughCoverage(unittest.TestCase):
    def setUp(self):
        path = ROOT / "docs/user/walkthroughs/catalog.json"
        self.catalog = json.loads(path.read_text(encoding="utf-8"))

    def test_all_ten_distinct_cases_resolve_to_executed_evidence(self):
        fixtures = ROOT / "tests/fixtures/supplied_scenarios.json"
        expected = [f"A{number:02}" for number in range(1, 11)]
        self.assertEqual(json.loads(fixtures.read_text())["scenario_ids"], expected)
        flows = self.catalog["flows"]
        self.assertEqual([flow["id"].upper() for flow in flows], expected)
        self.assertEqual(len({flow["document"] for flow in flows}), len(expected))
        for case, flow in zip(expected, flows):
            with self.subTest(case=case):
                self.assertIn(case, flow["source_ids"])
                self.assertEqual(flow["status"], "implemented")
                self.assertEqual(flow["mode"], "offline")
                self.assertTrue(flow["evidence_refs"])
                self.assertTrue(all((ROOT / path).is_file() for path in flow["evidence_refs"]))
                self.assertTrue(flow["steps"][2]["interactive"])

    def test_role_and_control_groups_cover_run_inspection_and_recovery(self):
        controls = {control["id"]: control for control in self.catalog["controls"]}
        self.assertEqual(
            {key: (row["role"], row["group"]) for key, row in controls.items()},
            {
                "run-controls": ("operator", "launch-and-compare"),
                "record-inspection": ("reviewer", "inspect-observations"),
                "reset-recovery": ("operator", "reset-and-recover"),
            },
        )
        for row in controls.values():
            identifier = row["id"]
            self.assertEqual(row["visual_ids"], [identifier, identifier + "-annotation"])
        for flow in self.catalog["flows"]:
            self.assertEqual(flow["steps"][1]["control_ids"], ["run-controls"])
            self.assertEqual(flow["steps"][2]["control_ids"], ["record-inspection", "reset-recovery"])
        self.assertEqual(self.catalog["flows"][-1]["steps"][2]["visual_ids"], ["reset-recovery"])
