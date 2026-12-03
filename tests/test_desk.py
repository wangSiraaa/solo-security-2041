"""Admission desk tests: scope, dates, gates, evidence and independence."""

import unittest

from verifier_booth.bench import ExperimentLedger, analyze
from verifier_booth.desk import (
    Desk,
    DeskConfig,
    Reason,
    standard_notices,
)
from verifier_booth.fixtures import alternate_table, primary_table
from verifier_booth.model import Decision, Fact, Notice, NoticeKind


def full_round(table, samples=("S0", "S1", "S2", "S3")):
    ledger = ExperimentLedger(table=table)
    ledger.start_day("2026-12-03")
    for sample_id in samples:
        ledger.unveil(sample_id, "preregistered")
    return analyze(table, ledger)


class FullRoundAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.table = primary_table()
        self.report = full_round(self.table)
        self.desk = Desk(DeskConfig(day="2026-12-03"))
        self.notices = standard_notices()

    def test_early_identity_only_notice_is_admitted(self):
        record = self.desk.admit(self.notices["N-early"], self.table, self.report)
        self.assertEqual(record.decision, Decision.ADMITTED)
        self.assertEqual(record.reasons, ())
        self.assertIsNotNone(self.desk.find_entry("N-early"))

    def test_late_three_fact_notice_is_admitted_with_full_round(self):
        # S5 is a fresh sample; the same fact-level evidence round still
        # establishes which plugins independently watch each fact.
        record = self.desk.admit(self.notices["N-late"], self.table, self.report)
        self.assertEqual(record.decision, Decision.ADMITTED)
        self.assertEqual(
            set(record.coverage),
            {Fact.IDENTITY.value, Fact.INTEGRITY.value, Fact.REGION.value},
        )
        self.assertEqual(len(self.desk.case_contents()), 1)

    def test_identity_and_integrity_must_be_witnessed_by_different_plugins(self):
        # On the alternate table both plugins watch identity alone.
        alt = alternate_table()
        report = full_round(alt)
        desk = Desk(DeskConfig(day="2026-12-03"))
        record = desk.admit(self.notices["N-late"], alt, report)
        self.assertEqual(record.decision, Decision.PENDING)
        self.assertIn(Reason.FACT_UNTESTED, record.reasons)
        self.assertIn(Reason.MISSING_INDEPENDENT_TEST, record.reasons)
        self.assertEqual(desk.case_contents(), ())

    def test_bulletin_is_rejected_even_with_perfect_evidence(self):
        record = self.desk.admit(self.notices["N-bulletin"], self.table, self.report)
        self.assertEqual(record.decision, Decision.REJECTED)
        self.assertEqual(record.reasons, (Reason.OUTSIDE_COUNTER_SCOPE,))
        self.assertIsNone(self.desk.find_entry("N-bulletin"))

    def test_future_notice_is_rejected_until_publication_date(self):
        record = self.desk.admit(self.notices["N-future"], self.table, self.report)
        self.assertEqual(record.decision, Decision.REJECTED)
        self.assertEqual(record.reasons, (Reason.NOT_YET_PUBLISHED,))
        later = Desk(DeskConfig(day="2026-12-11")).admit(
            self.notices["N-future"], self.table, self.report
        )
        self.assertEqual(later.decision, Decision.ADMITTED)

    def test_scope_notice_is_rejected_outside_managed_change_scope(self):
        record = self.desk.admit(self.notices["N-scope"], self.table, self.report)
        self.assertEqual(record.decision, Decision.REJECTED)
        self.assertEqual(record.reasons, (Reason.OUTSIDE_CHANGE_SCOPE,))

    def test_closed_entity_gate_rejects_party_notices(self):
        desk = Desk(DeskConfig(day="2026-12-03", entity_gate_open=False))
        record = desk.admit(self.notices["N-early"], self.table, self.report)
        self.assertEqual(record.decision, Decision.REJECTED)
        self.assertIn(Reason.ENTITY_GATE_CLOSED, record.reasons)

    def test_boundary_sample_holds_notice_does_not_guess(self):
        record = self.desk.admit(
            self.notices["N-boundary"], self.table, self.report
        )
        self.assertEqual(record.decision, Decision.PENDING)
        self.assertIn(Reason.OUTSIDE_ISSUABLE_BOUNDARY, record.reasons)
        self.assertIsNone(self.desk.find_entry("N-boundary"))

    def test_unknown_sample_is_rejected(self):
        notice = Notice(
            "N-missing", NoticeKind.PARTY, "S99",
            frozenset({Fact.IDENTITY}), "2026-12-01",
        )
        record = self.desk.admit(notice, self.table, self.report)
        self.assertEqual(record.decision, Decision.REJECTED)
        self.assertEqual(record.reasons, (Reason.UNKNOWN_SAMPLE,))


class BudgetStoryTests(unittest.TestCase):
    def test_incremental_spending_admits_early_but_holds_late(self):
        table = primary_table()
        ledger = ExperimentLedger(table=table)
        ledger.start_day("2026-12-03")
        desk = Desk(DeskConfig(day="2026-12-03"))
        notices = standard_notices()

        # Two controlled pairs aimed at the contract's identity condition.
        ledger.unveil_many(["S0", "S1"], "contract-identity")
        early_report = analyze(table, ledger)
        early = desk.admit(notices["N-early"], table, early_report)
        self.assertEqual(early.decision, Decision.ADMITTED)

        # Another commission takes the remaining two labels. Neither sample
        # builds an integrity- or region-isolating pair with what is on the
        # bench, so the three-fact notice is short of the comparisons it needs.
        ledger.unveil_many(["S3", "S5"], "other-commission")
        self.assertEqual(ledger.remaining(), 0)
        late_report = analyze(table, ledger)
        late = desk.admit(notices["N-late"], table, late_report)
        self.assertEqual(late.decision, Decision.PENDING)
        self.assertIn(Reason.FACT_UNTESTED, late.reasons)
        # Only the simple message is physically in the case.
        self.assertEqual(
            [entry.notice_id for entry in desk.case_contents()],
            ["N-early"],
        )

    def test_removing_integrity_trial_holds_main_order(self):
        table = primary_table()
        # No unveiled pair isolates integrity: the main order's independent
        # integrity witness cannot be established.
        report = full_round(table, samples=("S0", "S3", "S4"))
        desk = Desk(DeskConfig(day="2026-12-03"))
        record = desk.admit(standard_notices()["N-late"], table, report)
        self.assertEqual(record.decision, Decision.PENDING)
        self.assertIn(Reason.FACT_UNTESTED, record.reasons)
        self.assertIn(Reason.MISSING_INDEPENDENT_TEST, record.reasons)

    def test_new_notice_type_reuses_same_day_evidence(self):
        # A new notice arriving later on the same day needs no new unveils.
        table = primary_table()
        report = full_round(table)
        desk = Desk(DeskConfig(day="2026-12-03"))
        fresh = Notice(
            "N-new-type", NoticeKind.PARTY, "S5",
            frozenset({Fact.IDENTITY}), "2026-12-03",
        )
        record = desk.admit(fresh, table, report)
        self.assertEqual(record.decision, Decision.ADMITTED)


class StateRoundTripTests(unittest.TestCase):
    def test_desk_state_round_trips(self):
        from verifier_booth.storage import BoothState, save_state, load_state
        import tempfile
        from pathlib import Path

        table = primary_table()
        report = full_round(table)
        desk = Desk(DeskConfig(day="2026-12-03"))
        desk.admit(standard_notices()["N-early"], table, report)
        state = BoothState(table=table, desk=desk)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            save_state(state, path)
            restored = load_state(path)
            self.assertEqual(restored.table.name, table.name)
            self.assertEqual(
                [entry.notice_id for entry in restored.desk.case_contents()],
                ["N-early"],
            )


if __name__ == "__main__":
    unittest.main()
