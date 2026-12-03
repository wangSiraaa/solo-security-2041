"""Persistent bench/desk state, stored as one JSON file.

The fixture table itself is never embedded in the state file; only its name is
remembered so that switching to a different synthetic table is an explicit
action the counter can audit.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Optional

from .bench import ExperimentLedger
from .desk import Desk
from .fixtures import FixtureTable, alternate_table, primary_table, load_table


NAMED_TABLES = {
    "vendor-table-a": primary_table,
    "vendor-table-b": alternate_table,
}


def table_by_name(name: str) -> FixtureTable:
    if name in NAMED_TABLES:
        return NAMED_TABLES[name]()
    raise KeyError(f"unknown named table {name!r}; import it first")


class BoothState:
    """Everything a working day needs, round-trippable through JSON."""

    def __init__(
        self,
        table: FixtureTable,
        ledger: Optional[ExperimentLedger] = None,
        desk: Optional[Desk] = None,
        imported_tables: Optional[Dict[str, str]] = None,
    ) -> None:
        self.table = table
        self.ledger = ledger or ExperimentLedger(table=table)
        self.desk = desk or Desk()
        # name -> source path for tables imported from files
        self.imported_tables: Dict[str, str] = dict(imported_tables or {})

    # -- persistence -------------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "table_name": self.table.name,
            "imported_tables": self.imported_tables,
            "ledger": self.ledger.to_dict(),
            "desk": self.desk.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict, extra_tables: Optional[Dict[str, FixtureTable]] = None) -> "BoothState":
        name = data["table_name"]
        table = (extra_tables or {}).get(name)
        if table is None:
            table = table_by_name(name)
        ledger_data = data.get("ledger", {})
        ledger = ExperimentLedger(
            table=table,
            budget_per_day=ledger_data.get("budget_per_day", 4),
            unveiled={day: list(items) for day, items in ledger_data.get("unveiled", {}).items()},
            log=[tuple(entry) for entry in ledger_data.get("log", [])],
            day=ledger_data.get("day", ""),
        )
        desk = Desk.from_dict(data.get("desk", {}))
        return cls(
            table=table,
            ledger=ledger,
            desk=desk,
            imported_tables=dict(data.get("imported_tables", {})),
        )


def load_state(path: Path) -> BoothState:
    if not path.exists():
        return BoothState(table=primary_table())
    data = json.loads(path.read_text(encoding="utf-8"))
    imported: Dict[str, FixtureTable] = {}
    for name, source in data.get("imported_tables", {}).items():
        source_path = Path(source)
        if source_path.exists():
            imported[name] = load_table(source_path)
    return BoothState.from_dict(data, extra_tables=imported)


def save_state(state: BoothState, path: Path) -> None:
    pending = path.with_suffix(path.suffix + ".next")
    pending.write_text(
        json.dumps(state.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    pending.replace(path)
