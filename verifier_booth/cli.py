"""Command line entry point for the verification booth.

All subcommands print JSON so the counter's conclusions stay machine-checkable.
The demo subcommand runs the whole opening-day story in memory and never
touches the persistent state file.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
from pathlib import Path
from typing import List, Sequence

from .bench import ExperimentLedger, analyze
from .desk import Desk, DeskConfig, standard_notices
from .fixtures import FixtureTable, alternate_table, load_table, primary_table, save_table
from .storage import BoothState, load_state, save_state, table_by_name

DEFAULT_STATE = Path("booth_state.json")
COMMISSIONS = {
    "N-early": "contract-identity",
    "N-late": "exhibit-full",
    "N-bulletin": "exhibit-full",
    "N-future": "contract-identity",
    "N-scope": "exhibit-full",
    "N-boundary": "exhibit-full",
}


def emit(payload: object) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


# --------------------------------------------------------------------------
# Demo: the full opening-day narrative, in memory only
# --------------------------------------------------------------------------


def _round(
    table: FixtureTable,
    day: str,
    unveils: Sequence[str],
    commission: str,
    budget: int = 4,
) -> tuple[ExperimentLedger, object]:
    ledger = ExperimentLedger(table=table, budget_per_day=budget)
    ledger.start_day(day)
    skipped: List[str] = []
    for sample_id in unveils:
        if not ledger.unveil(sample_id, commission):
            skipped.append(sample_id)
    report = analyze(table, ledger, day)
    ledger_view = {
        "day": day,
        "budget": budget,
        "unveiled": list(ledger.unveiled_set(day)),
        "spent": ledger.spent(day),
        "remaining": ledger.remaining(day),
        "skipped_budget_exhausted": skipped,
    }
    return ledger, {"ledger": ledger_view, "report": report.to_dict()}


def _decisions(table: FixtureTable, report, config: DeskConfig) -> List[dict]:
    desk = Desk(config=config)
    notices = standard_notices()
    out = []
    for notice_id in ("N-early", "N-late", "N-bulletin", "N-future", "N-scope", "N-boundary"):
        record = desk.admit(notices[notice_id], table, report)
        out.append(record.to_dict())
    out.append({"case_contents": [entry.to_dict() for entry in desk.case_contents()]})
    return out


def run_demo() -> None:
    story: List[dict] = []

    # 1. Pre-registered public experiment design: all four labels used to
    #    build mutually comparable controlled pairs before opening.
    table = primary_table()
    _, full = _round(
        table,
        "2026-12-03",
        ["S0", "S1", "S2", "S3"],
        commission="preregistered-public-design",
    )
    story.append({
        "chapter": "1_full_comparable_round",
        "title": "开馆前四份标签组成可相互比对的公开实验",
        **full,
        "decisions": _decisions(table, analyze(
            table,
            ExperimentLedger(table=table, budget_per_day=4,
                             unveiled={"2026-12-03": ["S0", "S1", "S2", "S3"]},
                             day="2026-12-03"),
        ), DeskConfig()),
    })

    # 2. Incremental spending: two controlled pairs first, the simple message
    #    goes up early; the three-fact exhibit must fight for the remainder.
    ledger = ExperimentLedger(table=table, budget_per_day=4)
    ledger.start_day("2026-12-03")
    ledger.unveil_many(["S0", "S1"], COMMISSIONS["N-early"])
    early_report = analyze(table, ledger)
    desk = Desk()
    early_record = desk.admit(standard_notices()["N-early"], table, early_report)
    # A competing commission consumes the remaining two labels on samples
    # that build neither an integrity- nor a region-isolating comparison.
    ledger.unveil_many(["S3", "S5"], "other-commission")
    late_report = analyze(table, ledger)
    late_record = desk.admit(standard_notices()["N-late"], table, late_report)
    story.append({
        "chapter": "2_incremental_budget",
        "title": "先两份对照使早到通知入柜，三份事实的展报争不到剩余机会",
        "ledger": {
            "spent": ledger.spent(),
            "remaining": ledger.remaining(),
            "unveiled": list(ledger.unveiled_set()),
        },
        "early": early_record.to_dict(),
        "late": late_record.to_dict(),
        "case_contents": [entry.to_dict() for entry in desk.case_contents()],
        "late_report_cells": late_report.to_dict()["cells"],
    })

    # 3. Remove the integrity-distinguishable trial: no unveiled pair isolates
    #    integrity, so the previously usable combination can only be held.
    _, reduced = _round(
        table,
        "2026-12-03",
        ["S0", "S3", "S4"],
        commission="reduced-trial",
        budget=4,
    )
    reduced_report = analyze(
        table,
        ExperimentLedger(table=table, budget_per_day=4,
                         unveiled={"2026-12-03": ["S0", "S3", "S4"]},
                         day="2026-12-03"),
    )
    story.append({
        "chapter": "3_remove_integrity_trial",
        "title": "去掉完整性可区分试验：组合只能留待确认；放回后恢复",
        **reduced,
        "late_decision": Desk().admit(
            standard_notices()["N-late"], table, reduced_report
        ).to_dict(),
    })

    # 4. A general bulletin never becomes admissible through verification.
    bulletin = Desk().admit(
        standard_notices()["N-bulletin"], table, analyze(
            table,
            ExperimentLedger(table=table, budget_per_day=4,
                             unveiled={"2026-12-03": ["S0", "S1", "S2", "S3"]},
                             day="2026-12-03"),
        )
    )
    story.append({
        "chapter": "4_bulletin_scope",
        "title": "展会总公告在柜台接收范围之外，核验再好也不放行",
        "bulletin_decision": bulletin.to_dict(),
    })

    # 5. Re-import a slightly different synthetic table: both plugins actually
    #    watch identity only. Same round, weaker conclusions.
    alt = alternate_table()
    _, alt_round = _round(
        alt,
        "2026-12-03",
        ["S0", "S1", "S2", "S3"],
        commission="preregistered-public-design",
    )
    alt_report = analyze(
        alt,
        ExperimentLedger(table=alt, budget_per_day=4,
                         unveiled={"2026-12-03": ["S0", "S1", "S2", "S3"]},
                         day="2026-12-03"),
    )
    story.append({
        "chapter": "5_alternate_table_rerun",
        "title": "导入稍不同的合成样表重做一轮：两灯其实同看身份",
        **alt_round,
        "decisions": _decisions(alt, alt_report, DeskConfig()),
    })

    emit({"demo": "verification-booth-opening-day", "chapters": story})


# --------------------------------------------------------------------------
# Persistent CLI
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m verifier_booth",
        description="核验试验工位与展柜通告口（证据驱动的本地存根核验）",
    )
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE,
                        help="本地状态文件，默认 booth_state.json")
    actions = parser.add_subparsers(dest="action", required=True)

    sub = actions.add_parser("tables", help="列出已知合成样表")
    sub = actions.add_parser("samples", help="列出当前样表的合成档与已知真值")
    sub = actions.add_parser("stub", help="按承诺样表查询单个插件存根响应")
    sub.add_argument("plugin_id")
    sub.add_argument("sample_id")

    imp = actions.add_parser("import-table", help="导入稍不同的合成样表并切换")
    imp.add_argument("path", type=Path)

    use = actions.add_parser("use-table", help="切换到已登记的合成样表")
    use.add_argument("name")

    reset = actions.add_parser("reset-day", help="开新的一天：清空揭标记录，保留展箱")
    reset.add_argument("day")

    unveil = actions.add_parser("unveil", help="在当天预算内揭开一份实验标签")
    unveil.add_argument("sample_id")
    unveil.add_argument("--commission", default="manual")

    plan = actions.add_parser("run-plan", help="按顺序揭标直到预算用尽")
    plan.add_argument("sample_ids", nargs="+")
    plan.add_argument("--commission", default="plan")

    sub = actions.add_parser("report", help="输出当天对照实验的可复查证据报告")

    sub = actions.add_parser("notices", help="列出通告席可处理的通知类型")

    decide = actions.add_parser("decide", help="对一张通知给出准入裁决并维护展箱")
    decide.add_argument("notice_id")

    sub = actions.add_parser("case", help="翻看展箱中究竟哪一张已就位")

    gate = actions.add_parser("gate", help="设置实体模拟门开/关")
    gate.add_argument("open", choices=["open", "closed"])

    sub = actions.add_parser("demo", help="运行完整开馆日叙事（不落盘）")
    return parser


def _table_payload(table: FixtureTable, state: BoothState) -> dict:
    return {
        "active_table": table.name,
        "description": table.description,
        "plugins": list(table.plugins()),
        "imported": state.imported_tables,
    }


def main(argv: Sequence[str] | None = None) -> None:
    args = build_parser().parse_args(argv)

    if args.action == "demo":
        run_demo()
        return

    state = load_state(args.state)
    table = state.table

    if args.action == "tables":
        payload = _table_payload(table, state)
        payload["known_tables"] = sorted(
            set(["vendor-table-a", "vendor-table-b"]) | set(state.imported_tables)
        )
        emit(payload)
        return

    if args.action == "samples":
        emit({
            "table": table.name,
            "samples": [
                {
                    **sample.to_dict(),
                    "truth_labels": table.truth_labels(sample.sample_id),
                    "stub_verdicts": {
                        plugin_id: table.stub_verdict(
                            plugin_id, sample.sample_id
                        ).value
                        for plugin_id in table.plugins()
                    },
                }
                for sample in table.samples.values()
            ],
        })
        return

    if args.action == "stub":
        sample = table.sample(args.sample_id)  # raises KeyError with message
        emit({
            "table": table.name,
            "plugin_id": args.plugin_id,
            "sample_id": args.sample_id,
            "truth_labels": table.truth_labels(args.sample_id),
            "verdict": table.stub_verdict(args.plugin_id, args.sample_id).value,
        })
        return

    if args.action == "import-table":
        imported = load_table(args.path)
        if imported.name in ("vendor-table-a", "vendor-table-b"):
            raise SystemExit("imported table must not shadow a built-in table name")
        save_table(imported, args.path)  # validation side effect only rewrites file
        state.imported_tables[imported.name] = str(args.path)
        state.table = imported
        state.ledger = ExperimentLedger(table=imported)
        save_state(state, args.state)
        emit(_table_payload(imported, state))
        return

    if args.action == "use-table":
        if args.name in state.imported_tables:
            chosen = load_table(Path(state.imported_tables[args.name]))
        else:
            chosen = table_by_name(args.name)
        state.table = chosen
        state.ledger = ExperimentLedger(table=chosen)
        save_state(state, args.state)
        emit(_table_payload(chosen, state))
        return

    if args.action == "reset-day":
        state.ledger = ExperimentLedger(table=table)
        state.ledger.start_day(args.day)
        state.desk.config = dataclasses.replace(state.desk.config, day=args.day)
        save_state(state, args.state)
        emit({"day": args.day, "spent": 0, "case_entries": len(state.desk.case_entries)})
        return

    if args.action == "unveil":
        if not state.ledger.day:
            state.ledger.start_day(state.desk.config.day)
        accepted = state.ledger.unveil(
            args.sample_id, args.commission
        )
        save_state(state, args.state)
        emit({
            "unveiled": accepted,
            "sample_id": args.sample_id,
            "spent": state.ledger.spent(),
            "remaining": state.ledger.remaining(),
            "day": state.ledger.day,
        })
        return

    if args.action == "run-plan":
        if not state.ledger.day:
            state.ledger.start_day(state.desk.config.day)
        done = state.ledger.unveil_many(args.sample_ids, args.commission)
        save_state(state, args.state)
        emit({
            "requested": list(args.sample_ids),
            "unveiled": done,
            "skipped": [sid for sid in args.sample_ids if sid not in done],
            "spent": state.ledger.spent(),
            "remaining": state.ledger.remaining(),
        })
        return

    if args.action == "report":
        report = analyze(table, state.ledger)
        emit(report.to_dict())
        return

    if args.action == "notices":
        emit({
            notice_id: notice.to_dict()
            for notice_id, notice in standard_notices().items()
        })
        return

    if args.action == "decide":
        notices = standard_notices()
        if args.notice_id not in notices:
            raise SystemExit(f"unknown notice {args.notice_id!r}")
        report = analyze(table, state.ledger)
        record = state.desk.admit(notices[args.notice_id], table, report)
        save_state(state, args.state)
        emit(record.to_dict())
        return

    if args.action == "case":
        emit({
            "day": state.desk.config.day,
            "case_contents": [entry.to_dict() for entry in state.desk.case_contents()],
        })
        return

    if args.action == "gate":
        state.desk.config = dataclasses.replace(
            state.desk.config, entity_gate_open=args.open == "open"
        )
        save_state(state, args.state)
        emit({"entity_gate_open": state.desk.config.entity_gate_open})
        return

    raise AssertionError(f"unhandled action {args.action!r}")


if __name__ == "__main__":
    main()
