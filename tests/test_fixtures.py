"""Fixture table validation and serialization tests."""

import json
import tempfile
import unittest
from pathlib import Path

from verifier_booth.fixtures import (
    FixtureTable,
    alternate_table,
    load_table,
    primary_table,
)
from verifier_booth.model import Verdict


class FixtureRoundTripTests(unittest.TestCase):
    def test_builtin_tables_round_trip_through_json(self):
        for table in (primary_table(), alternate_table()):
            clone = FixtureTable.from_dict(table.to_dict())
            self.assertEqual(clone.name, table.name)
            self.assertEqual(set(clone.samples), set(table.samples))
            for plugin_id in table.plugins():
                for sample_id in table.samples:
                    self.assertEqual(
                        clone.stub_verdict(plugin_id, sample_id),
                        table.stub_verdict(plugin_id, sample_id),
                    )

    def test_load_from_file(self):
        table = primary_table()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "table.json"
            path.write_text(json.dumps(table.to_dict()), encoding="utf-8")
            loaded = load_table(path)
            self.assertEqual(loaded.name, table.name)

    def test_validation_rejects_promised_unknown(self):
        data = primary_table().to_dict()
        data["plugin_responses"]["identity-reader"]["S0"] = Verdict.UNKNOWN.value
        with self.assertRaises(ValueError):
            FixtureTable.from_dict(data)

    def test_validation_rejects_responses_for_unknown_samples(self):
        data = primary_table().to_dict()
        data["plugin_responses"]["identity-reader"]["S99"] = "valid"
        with self.assertRaises(ValueError):
            FixtureTable.from_dict(data)

    def test_boundary_sample_is_present_in_catalog_but_absent_from_stubs(self):
        table = primary_table()
        self.assertIn("S6", table.samples)
        for plugin_id in table.plugins():
            self.assertEqual(
                table.stub_verdict(plugin_id, "S6"), Verdict.UNKNOWN
            )

    def test_alternate_table_collapses_both_plugins_onto_identity(self):
        alt = alternate_table()
        for sample_id in alt.samples:
            self.assertEqual(
                alt.stub_verdict("identity-reader", sample_id),
                alt.stub_verdict("content-guard", sample_id),
            )


if __name__ == "__main__":
    unittest.main()
