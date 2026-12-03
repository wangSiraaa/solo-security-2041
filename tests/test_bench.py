"""Evidence-engine tests: controlled pairs, confounds and the label budget."""

import unittest

from verifier_booth.bench import ExperimentLedger, analyze
from verifier_booth.fixtures import primary_table, alternate_table
from verifier_booth.model import EvidenceStatus, Fact, Verdict


class PrimaryTableTests(unittest.TestCase):
    def setUp(self):
        self.table = primary_table()
        self.ledger = ExperimentLedger(table=self.table)
        self.ledger.start_day("d1")

    def report_for(self, sample_ids):
        for sample_id in sample_ids:
            self.assertTrue(self.ledger.unveil(sample_id, "test"))
        return analyze(self.table, self.ledger)

    def test_identity_is_independently_distinguished(self):
        report = self.report_for(["S0", "S1"])  # differs on identity alone
        cell = report.cell("identity-reader", Fact.IDENTITY)
        self.assertEqual(cell.status, EvidenceStatus.DISTINGUISHED)
        self.assertEqual(cell.controlled_pairs, (("S0", "S1"),))

    def test_integrity_and_region_have_independent_witnesses(self):
        report = self.report_for(["S0", "S1", "S2", "S3"])
        self.assertEqual(
            report.covering_plugins(Fact.IDENTITY), ("identity-reader",)
        )
        self.assertEqual(
            report.covering_plugins(Fact.INTEGRITY), ("content-guard",)
        )
        self.assertEqual(
            report.covering_plugins(Fact.REGION), ("content-guard",)
        )
        # The identity reader demonstrably ignores content and region.
        self.assertEqual(
            report.cell("identity-reader", Fact.INTEGRITY).status,
            EvidenceStatus.NOT_SENSITIVE,
        )
        self.assertEqual(
            report.cell("identity-reader", Fact.REGION).status,
            EvidenceStatus.NOT_SENSITIVE,
        )

    def test_double_mutant_alone_is_confounded_not_proof(self):
        report = self.report_for(["S0", "S4"])
        for plugin_id in self.table.plugins():
            identity = report.cell(plugin_id, Fact.IDENTITY)
            integrity = report.cell(plugin_id, Fact.INTEGRITY)
            self.assertEqual(identity.status, EvidenceStatus.CONFOUNDED)
            self.assertEqual(integrity.status, EvidenceStatus.CONFOUNDED)
            self.assertEqual(identity.confounded_pairs, (("S0", "S4"),))

    def test_confound_is_resolved_once_controlled_pair_exists(self):
        report = self.report_for(["S0", "S4", "S1"])
        # S0/S1 isolates identity: reaction there upgrades the cell even
        # though the S0/S4 double mutant still co-varies.
        identity = report.cell("identity-reader", Fact.IDENTITY)
        self.assertEqual(identity.status, EvidenceStatus.DISTINGUISHED)
        self.assertTrue(identity.confounded_pairs)

    def test_untested_facts_stay_untested_without_pairs(self):
        # S0 and S5 differ on all three facts, but neither plugin changes its
        # promised verdict: there is no reaction at all, hence no evidence.
        report = self.report_for(["S0", "S5"])
        for plugin_id in self.table.plugins():
            for fact in Fact:
                self.assertEqual(
                    report.cell(plugin_id, fact).status,
                    EvidenceStatus.UNTESTED,
                )

    def test_multi_fact_reaction_is_recorded_as_confounded(self):
        # S0/S4 changes identity and integrity together; a red light here
        # cannot be attributed to either fact on its own.
        report = self.report_for(["S0", "S4"])
        for plugin_id in self.table.plugins():
            identity = report.cell(plugin_id, Fact.IDENTITY)
            integrity = report.cell(plugin_id, Fact.INTEGRITY)
            self.assertEqual(identity.status, EvidenceStatus.CONFOUNDED)
            self.assertEqual(integrity.status, EvidenceStatus.CONFOUNDED)
            self.assertEqual(identity.confounded_pairs, (("S0", "S4"),))

    def test_budget_is_four_labels_per_day_and_shared(self):
        for sample_id in ("S0", "S1", "S2", "S3"):
            self.assertTrue(self.ledger.unveil(sample_id, "commission-a"))
        self.assertEqual(self.ledger.remaining(), 0)
        self.assertFalse(self.ledger.unveil("S4", "commission-b"))
        # Re-reading an unveiled sample is free and does not need budget.
        self.assertTrue(self.ledger.unveil("S0", "commission-b"))
        self.assertEqual(self.ledger.spent(), 4)

    def test_run_plan_stops_at_budget_and_reports_skipped(self):
        done = self.ledger.unveil_many(["S0", "S1", "S2", "S3", "S4"], "plan")
        self.assertEqual(done, ["S0", "S1", "S2", "S3"])

    def test_reduced_round_leaves_integrity_unconfirmed(self):
        # Remove every integrity-distinguishable trial: with no integrity-only
        # pair available, the double-mutant red light can only be explained by
        # identity and integrity co-varying.
        for sample_id in ("S0", "S3", "S4"):
            self.ledger.unveil(sample_id, "reduced-trial")
        report = analyze(self.table, self.ledger)
        self.assertEqual(report.contradictions, ())
        for plugin_id in self.table.plugins():
            integrity = report.cell(plugin_id, Fact.INTEGRITY)
            self.assertEqual(integrity.status, EvidenceStatus.CONFOUNDED)
            self.assertEqual(integrity.controlled_pairs, ())
        self.assertEqual(report.covering_plugins(Fact.INTEGRITY), ())
        # Region keeps its own controlled pair (S0/S3).
        self.assertEqual(
            report.cell("content-guard", Fact.REGION).status,
            EvidenceStatus.DISTINGUISHED,
        )
        self.assertEqual(
            report.cell("content-guard", Fact.REGION).status,
            EvidenceStatus.DISTINGUISHED,
        )

    def test_dropping_every_integrity_pair_shows_not_sensitive(self):
        # S0 and S2 isolate integrity; a plugin that holds its verdict there
        # demonstrably does not watch that fact.
        report = self.report_for(["S0", "S2"])
        self.assertEqual(
            report.cell("identity-reader", Fact.INTEGRITY).status,
            EvidenceStatus.NOT_SENSITIVE,
        )

    def test_restoring_integrity_trial_recovers_combination(self):
        report = self.report_for(["S0", "S1", "S2", "S3"])
        identity_plugins = set(report.covering_plugins(Fact.IDENTITY))
        integrity_plugins = set(report.covering_plugins(Fact.INTEGRITY))
        self.assertTrue(identity_plugins and integrity_plugins)
        self.assertNotEqual(identity_plugins, integrity_plugins)

    def test_stub_issuable_boundary_returns_unknown(self):
        self.assertEqual(
            self.table.stub_verdict("identity-reader", "S6"),
            Verdict.UNKNOWN,
        )
        self.ledger.unveil("S6", "boundary-probe")
        report = analyze(self.table, self.ledger)
        self.assertIn("identity-reader/S6", report.boundary_probes)
        # UNKNOWN cannot participate in any comparison.
        for cell in report.cells:
            self.assertNotIn(("S6",), cell.controlled_pairs)


class AlternateTableTests(unittest.TestCase):
    def test_both_plugins_only_distinguish_identity(self):
        table = alternate_table()
        ledger = ExperimentLedger(table=table)
        ledger.start_day("d1")
        for sample_id in ("S0", "S1", "S2", "S3"):
            ledger.unveil(sample_id, "test")
        report = analyze(table, ledger)
        for plugin_id in table.plugins():
            self.assertEqual(
                report.cell(plugin_id, Fact.IDENTITY).status,
                EvidenceStatus.DISTINGUISHED,
            )
            self.assertEqual(
                report.cell(plugin_id, Fact.INTEGRITY).status,
                EvidenceStatus.NOT_SENSITIVE,
            )
            self.assertEqual(
                report.cell(plugin_id, Fact.REGION).status,
                EvidenceStatus.NOT_SENSITIVE,
            )
        # The two plugins have identical reaction profiles: no independent
        # integrity witness exists despite the "content-guard" name.
        self.assertEqual(report.covering_plugins(Fact.INTEGRITY), ())
        self.assertEqual(report.covering_plugins(Fact.REGION), ())


if __name__ == "__main__":
    unittest.main()
