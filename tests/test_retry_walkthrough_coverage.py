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
        self.assertEqual(json.loads(fixtures.read_text())["scenario_ids"][:10], expected)
        flows = self.catalog["flows"][:10]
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
        controls = {control["id"]: control for control in self.catalog["controls"]
                    if not control["id"].startswith(("broker-", "scheduling-"))}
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
        for flow in self.catalog["flows"][:10]:
            self.assertEqual(flow["steps"][1]["control_ids"], ["run-controls"])
            self.assertEqual(flow["steps"][2]["control_ids"], ["record-inspection", "reset-recovery"])
        self.assertEqual(self.catalog["flows"][9]["steps"][2]["visual_ids"], ["reset-recovery"])

    def test_all_eight_comparison_cases_have_native_sources_and_distinct_evidence_steps(self):
        expected = [f"AC-{number:02}" for number in range(1, 9)]
        cases = json.loads((ROOT / "tests/fixtures/supplied_scenarios.json").read_text())["scenario_ids"]
        self.assertEqual(cases[10:18], expected)
        controls = {
            "broker-launch": ("operator", "launch-and-compare", "ac-04"),
            "broker-inspection": ("reviewer", "inspect-observations", "ac-05"),
            "broker-reset": ("operator", "reset-and-recover", "ac-08"),
        }
        comparison_controls = {row["id"]: row for row in self.catalog["controls"] if row["id"].startswith("broker-")}
        self.assertEqual(comparison_controls.keys(), controls.keys())
        for key, (role, group, visual) in controls.items():
            row = comparison_controls[key]
            self.assertEqual((row["role"], row["group"]), (role, group))
            self.assertEqual(row["visual_ids"], [visual, visual + "-annotation"])

        flows = [row for row in self.catalog["flows"] if row["id"].startswith("ac-")]
        self.assertEqual([row["id"].upper() for row in flows], expected)
        self.assertEqual(len({row["document"] for row in flows}), len(expected))
        for case, flow in zip(expected, flows):
            with self.subTest(case=case):
                self.assertIn(case, flow["source_ids"])
                self.assertIn("specs/002-compare-broker-recovery/spec.md", flow["source_ids"])
                self.assertEqual(flow["status"], "implemented")
                self.assertEqual(flow["mode"], "recorded-simulation" if case == "AC-07" else "offline")
                self.assertTrue(all((ROOT / path).is_file() for path in flow["evidence_refs"]))
                self.assertEqual(flow["steps"][1]["control_ids"], ["broker-launch"])
                self.assertTrue(flow["steps"][2]["interactive"])
                self.assertEqual(flow["steps"][2]["visual_ids"], [case.lower()])
                self.assertEqual(flow["steps"][2]["control_ids"], ["broker-inspection", "broker-reset"])


    def test_scheduling_has_distinct_proof_walkthroughs_and_preserved_baselines(self):
        expected = {f"scheduling-ac-{number:02d}" for number in (1, 2, 3, 4, 6)}
        expected.update(("scheduling-ac-07-incomplete", "scheduling-ac-07-contradiction"))
        flows = {flow["id"]: flow for flow in self.catalog["flows"]}
        scheduling = {key for key in flows if key.startswith("scheduling-")}
        self.assertEqual(scheduling, expected)
        self.assertEqual(len({flows[key]["document"] for key in expected}), len(expected))
        for key in expected:
            with self.subTest(case=key):
                flow = flows[key]
                self.assertIn("specs/003-compare-scheduling-recovery/spec.md", flow["source_ids"])
                self.assertTrue(flow["steps"][2]["interactive"])
                self.assertEqual(flow["steps"][2]["visual_ids"], [key])
                self.assertTrue(all((ROOT / path).is_file() for path in flow["evidence_refs"]))
        self.assertEqual(flows["scheduling-ac-07-incomplete"]["mode"], "offline")
        self.assertEqual(flows["scheduling-ac-07-contradiction"]["mode"], "recorded-simulation")
        for key in ("a08", "a09"):
            self.assertIn("scheduling-AC-05", flows[key]["source_ids"])
        self.assertIn("scheduling-AC-08", flows["ac-05"]["source_ids"])
        groups = {row["group"] for row in self.catalog["controls"] if row["id"].startswith("scheduling-")}
        self.assertEqual(groups, {"launch-and-compare", "inspect-observations", "reset-and-recover"})
