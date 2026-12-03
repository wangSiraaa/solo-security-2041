"""Admission desk and exhibit case.

The desk consumes the evidence report produced by the bench and routes one
notice to exactly one of three outcomes.  Each rejection or hold carries a
machine-readable reason so the counter can re-check the conclusion without
guessing at plugin internals.

Check order matters:

1. counter scope -- only party notices may be admitted on verification;
2. published date and the entity simulation gate;
3. current change scope;
4. catalog membership and the stubs' issuable boundary;
5. evidence coverage, including independent plugins for identity plus
   integrity when both facts are required ("the main order").
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple

from .bench import EvidenceReport
from .fixtures import FixtureTable
from .model import (
    Decision,
    EvidenceStatus,
    Fact,
    Notice,
    NoticeKind,
    Verdict,
)


class Reason(str, Enum):
    """Reviewable reason codes attached to every non-admitted decision."""

    OUTSIDE_COUNTER_SCOPE = "outside_counter_scope"        # 总公告
    NOT_YET_PUBLISHED = "not_yet_published"                # 公开日期未到
    ENTITY_GATE_CLOSED = "entity_gate_closed"              # 实体模拟门关闭
    OUTSIDE_CHANGE_SCOPE = "outside_change_scope"          # 超出变更范围
    UNKNOWN_SAMPLE = "unknown_sample"                      # 不在合成目录
    OUTSIDE_ISSUABLE_BOUNDARY = "outside_issuable_boundary"  # 存根无承诺
    LABEL_CONTRADICTION = "label_contradiction"            # 样表与真值冲突
    FACT_UNTESTED = "fact_untested"                        # 证据不足
    MISSING_INDEPENDENT_TEST = "missing_independent_test"  # 未由两方独测
    FULL_DAY_REQUIRED = "full_day_required"                # 预注册整轮未齐


@dataclass(frozen=True)
class DecisionRecord:
    """One reviewable desk conclusion."""

    notice_id: str
    decision: Decision
    reasons: Tuple[Reason, ...]
    required_facts: Tuple[Fact, ...]
    coverage: Dict[str, Tuple[str, ...]]
    trace: Dict[str, object]

    def to_dict(self) -> dict:
        return {
            "notice_id": self.notice_id,
            "decision": self.decision.value,
            "reasons": [reason.value for reason in self.reasons],
            "required_facts": [fact.value for fact in self.required_facts],
            "coverage": {
                fact: list(plugins) for fact, plugins in self.coverage.items()
            },
            "trace": self.trace,
        }


@dataclass(frozen=True)
class DeskConfig:
    """What the counter currently manages."""

    day: str = "2026-12-03"
    accepted_kinds: FrozenSet[NoticeKind] = frozenset(
        {
            NoticeKind.PARTY,
            NoticeKind.PARTY_FUTURE,
            NoticeKind.PARTY_SCOPE,
        }
    )
    entity_gate_open: bool = True
    change_scope: str = "exhibit-hall-A"
    require_full_round: bool = False


@dataclass
class CaseEntry:
    """One notice physically placed into the exhibit case."""

    notice_id: str
    sample_id: str
    admitted_on: str
    table_name: str
    required_facts: Tuple[Fact, ...]
    covered_by: Dict[str, Tuple[str, ...]]

    def to_dict(self) -> dict:
        return {
            "notice_id": self.notice_id,
            "sample_id": self.sample_id,
            "admitted_on": self.admitted_on,
            "table_name": self.table_name,
            "required_facts": [fact.value for fact in self.required_facts],
            "covered_by": {
                fact: list(plugins) for fact, plugins in self.covered_by.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CaseEntry":
        return cls(
            notice_id=data["notice_id"],
            sample_id=data["sample_id"],
            admitted_on=data["admitted_on"],
            table_name=data["table_name"],
            required_facts=tuple(Fact(name) for name in data["required_facts"]),
            covered_by={
                fact: tuple(plugins)
                for fact, plugins in data["covered_by"].items()
            },
        )


def evaluate_notice(
    notice: Notice,
    table: FixtureTable,
    report: EvidenceReport,
    config: DeskConfig,
) -> DecisionRecord:
    """Apply the admission rules to one notice against one evidence round."""
    reasons: List[Reason] = []
    coverage: Dict[str, Tuple[str, ...]] = {}
    trace: Dict[str, object] = {
        "kind": notice.kind.value,
        "sample_id": notice.sample_id,
        "published_on": notice.published_on,
        "day": config.day,
        "table": table.name,
        "unveiled": list(report.unveiled),
    }

    # 1. Counter scope: a general bulletin cannot ride on verification.
    if notice.kind not in config.accepted_kinds:
        reasons.append(Reason.OUTSIDE_COUNTER_SCOPE)
        return _record(notice, Decision.REJECTED, reasons, coverage, trace)

    # 2. Publication date and the entity simulation gate.  Both are hard
    #    counter conditions evaluated before any evidence is consulted.
    if notice.published_on > config.day:
        reasons.append(Reason.NOT_YET_PUBLISHED)
    if not config.entity_gate_open:
        reasons.append(Reason.ENTITY_GATE_CLOSED)
    if reasons:
        return _record(notice, Decision.REJECTED, reasons, coverage, trace)

    # 3. Current content change scope.
    if notice.kind is NoticeKind.PARTY_SCOPE:
        trace["change_scope"] = config.change_scope
        reasons.append(Reason.OUTSIDE_CHANGE_SCOPE)
        return _record(notice, Decision.REJECTED, reasons, coverage, trace)

    # 4. Catalog membership and the stubs' issuable boundary.
    if notice.sample_id not in table.samples:
        reasons.append(Reason.UNKNOWN_SAMPLE)
        return _record(notice, Decision.REJECTED, reasons, coverage, trace)

    sample = table.sample(notice.sample_id)
    boundary_misses = [
        plugin_id
        for plugin_id in table.plugins()
        if table.stub_verdict(plugin_id, sample.sample_id) is Verdict.UNKNOWN
    ]
    if boundary_misses:
        reasons.append(Reason.OUTSIDE_ISSUABLE_BOUNDARY)
        trace["boundary_misses"] = boundary_misses

    if report.contradictions:
        reasons.append(Reason.LABEL_CONTRADICTION)
        trace["contradictions"] = list(report.contradictions)

    # 5. Evidence coverage for every fact the notice needs.
    for fact in notice.required_facts:
        covering = report.covering_plugins(fact)
        coverage[fact.value] = covering
        if not covering:
            cell = _first_cell(report, fact)
            reasons.append(Reason.FACT_UNTESTED)
            trace.setdefault("weak_cells", {})[fact.value] = (
                cell.status.value if cell else EvidenceStatus.UNTESTED.value
            )

    # 6. Main order: identity and integrity must be independently tested by
    #    two different plugins; one plugin covering both does not satisfy it.
    identity_plugins = set(coverage.get(Fact.IDENTITY.value, ()))
    integrity_plugins = set(coverage.get(Fact.INTEGRITY.value, ()))
    independent = identity_plugins and integrity_plugins and identity_plugins != integrity_plugins
    if (
        Fact.IDENTITY in notice.required_facts
        and Fact.INTEGRITY in notice.required_facts
        and not independent
    ):
        reasons.append(Reason.MISSING_INDEPENDENT_TEST)
        trace["identity_plugins"] = sorted(identity_plugins)
        trace["integrity_plugins"] = sorted(integrity_plugins)

    if config.require_full_round and report.unveiled and reasons:
        if Reason.FACT_UNTESTED in reasons or Reason.MISSING_INDEPENDENT_TEST in reasons:
            trace["mode"] = "preregistered_full_round"

    if reasons:
        decision = Decision.PENDING if _is_holdable(reasons) else Decision.REJECTED
        return _record(notice, decision, tuple(reasons), coverage, trace)

    return _record(notice, Decision.ADMITTED, (), coverage, trace)


def _first_cell(report: EvidenceReport, fact: Fact):
    for cell in report.cells:
        if cell.fact is fact:
            return cell
    return None


_HOLDABLE = frozenset(
    {
        Reason.OUTSIDE_ISSUABLE_BOUNDARY,
        Reason.FACT_UNTESTED,
        Reason.MISSING_INDEPENDENT_TEST,
        Reason.LABEL_CONTRADICTION,
        Reason.FULL_DAY_REQUIRED,
    }
)


def _is_holdable(reasons: Sequence[Reason]) -> bool:
    """Evidence gaps hold the notice; scope/date failures reject it outright."""
    return all(reason in _HOLDABLE for reason in reasons)


def _record(
    notice: Notice,
    decision: Decision,
    reasons: Sequence[Reason],
    coverage: Dict[str, Tuple[str, ...]],
    trace: Dict[str, object],
) -> DecisionRecord:
    return DecisionRecord(
        notice_id=notice.notice_id,
        decision=decision,
        reasons=tuple(reasons),
        required_facts=tuple(notice.required_facts),
        coverage=coverage,
        trace=trace,
    )


# --------------------------------------------------------------------------
# Notice catalog and persistent desk state
# --------------------------------------------------------------------------


def standard_notices() -> Dict[str, Notice]:
    """The notice types the branch is asked to handle on opening day."""
    identity_only = frozenset({Fact.IDENTITY})
    all_facts = frozenset({Fact.IDENTITY, Fact.INTEGRITY, Fact.REGION})
    return {
        # Early party notice: author identity only.
        "N-early": Notice(
            "N-early", NoticeKind.PARTY, "S0", identity_only, "2026-12-01"
        ),
        # Late exhibit report: content and station scope matter as well.
        "N-late": Notice(
            "N-late", NoticeKind.PARTY, "S5", all_facts, "2026-12-02"
        ),
        # General bulletin: not something the counter may accept at all.
        "N-bulletin": Notice(
            "N-bulletin", NoticeKind.BULLETIN, "S5", all_facts, "2026-12-02"
        ),
        # Party notice whose publication date has not arrived.
        "N-future": Notice(
            "N-future", NoticeKind.PARTY_FUTURE, "S0", identity_only, "2026-12-10"
        ),
        # Party notice asking for a scope the counter is not managing today.
        "N-scope": Notice(
            "N-scope", NoticeKind.PARTY_SCOPE, "S5", all_facts, "2026-12-02"
        ),
        # Boundary probe: catalog sample absent from the promised vendor table.
        "N-boundary": Notice(
            "N-boundary", NoticeKind.PARTY, "S6", all_facts, "2026-12-02"
        ),
    }


class Desk:
    """Stateful admission desk owning the exhibit case."""

    def __init__(
        self,
        config: Optional[DeskConfig] = None,
        case_entries: Optional[List[CaseEntry]] = None,
    ) -> None:
        self.config = config or DeskConfig()
        self.case_entries: List[CaseEntry] = list(case_entries or [])

    def admit(
        self,
        notice: Notice,
        table: FixtureTable,
        report: EvidenceReport,
    ) -> DecisionRecord:
        record = evaluate_notice(notice, table, report, self.config)
        if record.decision is Decision.ADMITTED:
            self.case_entries.append(
                CaseEntry(
                    notice_id=notice.notice_id,
                    sample_id=notice.sample_id,
                    admitted_on=self.config.day,
                    table_name=table.name,
                    required_facts=record.required_facts,
                    covered_by={
                        fact: tuple(plugins)
                        for fact, plugins in record.coverage.items()
                    },
                )
            )
        return record

    def case_contents(self) -> Tuple[CaseEntry, ...]:
        return tuple(self.case_entries)

    def find_entry(self, notice_id: str) -> Optional[CaseEntry]:
        for entry in self.case_entries:
            if entry.notice_id == notice_id:
                return entry
        return None

    def to_dict(self) -> dict:
        return {
            "config": {
                "day": self.config.day,
                "accepted_kinds": sorted(kind.value for kind in self.config.accepted_kinds),
                "entity_gate_open": self.config.entity_gate_open,
                "change_scope": self.config.change_scope,
                "require_full_round": self.config.require_full_round,
            },
            "case_entries": [entry.to_dict() for entry in self.case_entries],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Desk":
        config_data = data.get("config", {})
        config = DeskConfig(
            day=config_data.get("day", "2026-12-03"),
            accepted_kinds=frozenset(
                NoticeKind(kind) for kind in config_data.get(
                    "accepted_kinds",
                    [kind.value for kind in DeskConfig().accepted_kinds],
                )
            ),
            entity_gate_open=config_data.get("entity_gate_open", True),
            change_scope=config_data.get("change_scope", "exhibit-hall-A"),
            require_full_round=config_data.get("require_full_round", False),
        )
        entries = [CaseEntry.from_dict(item) for item in data.get("case_entries", [])]
        return cls(config=config, case_entries=entries)
