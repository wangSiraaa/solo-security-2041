"""Experiment bench: the daily label budget and the comparison engine.

Only unveiled samples are evidence.  The engine never inspects how a stub is
implemented; it compares promised outputs across samples whose truth labels
are known:

* a pair differing on exactly one fact is a controlled comparison;
* a pair differing on several facts where the plugin reacts can only be
  recorded as co-variation (``CONFOUNDED``), never as proof for one fact;
* a controlled pair on which the plugin stays silent proves the plugin does
  not watch that fact (``NOT_SENSITIVE``);
* any verdict pointing away from the known label is a contradiction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple

from .fixtures import FixtureTable
from .model import EvidenceStatus, Fact, Sample, Verdict


# --------------------------------------------------------------------------
# Daily label budget
# --------------------------------------------------------------------------


@dataclass
class ExperimentLedger:
    """The four-label-per-day bench budget.

    Unveiling a sample reveals every plugin's promised verdict for it.  A
    sample unveiled twice on the same day is not charged again; the budget is
    shared by every commission the branch takes on that day.
    """

    table: FixtureTable
    budget_per_day: int = 4
    unveiled: Dict[str, List[str]] = field(default_factory=dict)
    # Per-day list of (commission, sample_id) in unveiling order.
    log: List[Tuple[str, str, str]] = field(default_factory=list)
    day: str = ""

    def start_day(self, day: str) -> None:
        self.day = day
        self.unveiled.setdefault(day, [])

    def spent(self, day: Optional[str] = None) -> int:
        return len(self.unveiled.get(day or self.day, []))

    def remaining(self, day: Optional[str] = None) -> int:
        return max(0, self.budget_per_day - self.spent(day))

    def is_unveiled(self, sample_id: str, day: Optional[str] = None) -> bool:
        return sample_id in self.unveiled.get(day or self.day, [])

    def unveil(
        self, sample_id: str, commission: str, day: Optional[str] = None
    ) -> bool:
        """Unveil one sample label. Returns False when the budget is exhausted."""
        day = day or self.day
        self.unveiled.setdefault(day, [])
        if sample_id in self.unveiled[day]:
            self.log.append((day, commission, sample_id))  # free re-read
            return True
        if len(self.unveiled[day]) >= self.budget_per_day:
            return False
        if sample_id not in self.table.samples:
            raise KeyError(f"unknown sample {sample_id!r}")
        self.unveiled[day].append(sample_id)
        self.log.append((day, commission, sample_id))
        return True

    def unveil_many(
        self, sample_ids: Sequence[str], commission: str, day: Optional[str] = None
    ) -> List[str]:
        """Unveil in order; return the samples actually unveiled this call."""
        done = []
        for sample_id in sample_ids:
            if not self.unveil(sample_id, commission, day):
                break
            done.append(sample_id)
        return done

    def unveiled_set(self, day: Optional[str] = None) -> FrozenSet[str]:
        return frozenset(self.unveiled.get(day or self.day, []))

    def to_dict(self) -> dict:
        return {
            "table_name": self.table.name,
            "budget_per_day": self.budget_per_day,
            "day": self.day,
            "unveiled": self.unveiled,
            "log": [list(entry) for entry in self.log],
        }


# --------------------------------------------------------------------------
# Comparison primitives
# --------------------------------------------------------------------------


def _fact_vector(sample: Sample, table: FixtureTable) -> Dict[Fact, bool]:
    return {fact: sample.truth_label(fact, table) for fact in Fact}


def _differing_facts(
    left: Sample, right: Sample, table: FixtureTable
) -> FrozenSet[Fact]:
    left_labels = _fact_vector(left, table)
    right_labels = _fact_vector(right, table)
    return frozenset(fact for fact in Fact if left_labels[fact] != right_labels[fact])


def _reaction(
    table: FixtureTable, plugin_id: str, left_id: str, right_id: str
) -> Optional[str]:
    """How the plugin's two promised verdicts relate.

    Returns ``"reacts"`` when the verdicts differ, ``"constant"`` when they are
    identical and known, and ``None`` when either side is outside the stub's
    issuable boundary (UNKNOWN cannot support a comparison).
    """
    left = table.stub_verdict(plugin_id, left_id)
    right = table.stub_verdict(plugin_id, right_id)
    if Verdict.UNKNOWN in (left, right):
        return None
    return "reacts" if left != right else "constant"


def _verdict_agrees(
    sample: Sample,
    table: FixtureTable,
    plugin_id: str,
    sensitive_facts: FrozenSet[Fact],
) -> bool:
    """Whether one verdict matches the known truth labels.

    A plugin is only answerable once it has demonstrated sensitivity to at
    least one fact through a controlled comparison.  A VALID verdict then
    requires every watched label to be true; an INVALID verdict is honest on
    any sample carrying at least one false label anywhere, and only
    contradicts the shelf on an entirely valid sample.
    """
    verdict = table.stub_verdict(plugin_id, sample.sample_id)
    if verdict is Verdict.UNKNOWN or not sensitive_facts:
        return True  # no promise made, or no basis to judge the promise yet
    labels = _fact_vector(sample, table)
    any_label_false = any(not labels[fact] for fact in Fact)
    if verdict is Verdict.VALID:
        # VALID promises every watched label is true.
        return all(labels[fact] for fact in sensitive_facts)
    # INVALID promises that at least one check failed.  A red light stays
    # honest whenever the sample carries any false known label; only a red
    # light on an entirely valid sample contradicts the truth shelf.
    return any_label_false


# --------------------------------------------------------------------------
# Evidence report
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class FactEvidence:
    """What one experiment round established for one plugin and one fact."""

    plugin_id: str
    fact: Fact
    status: EvidenceStatus
    controlled_pairs: Tuple[Tuple[str, str], ...]
    confounded_pairs: Tuple[Tuple[str, str], ...]

    def to_dict(self) -> dict:
        return {
            "plugin_id": self.plugin_id,
            "fact": self.fact.value,
            "status": self.status.value,
            "controlled_pairs": [list(pair) for pair in self.controlled_pairs],
            "confounded_pairs": [list(pair) for pair in self.confounded_pairs],
        }


@dataclass(frozen=True)
class EvidenceReport:
    """Reviewable conclusions for every plugin/fact cell and every sample."""

    table_name: str
    day: str
    unveiled: Tuple[str, ...]
    cells: Tuple[FactEvidence, ...]
    contradictions: Tuple[str, ...]
    boundary_probes: Tuple[str, ...]
    table: FixtureTable = field(compare=False, repr=False)

    def cell(self, plugin_id: str, fact: Fact) -> Optional[FactEvidence]:
        for item in self.cells:
            if item.plugin_id == plugin_id and item.fact is fact:
                return item
        return None

    def covering_plugins(self, fact: Fact) -> Tuple[str, ...]:
        """Plugins with distinguished, contradiction-free evidence for fact."""
        return tuple(
            cell.plugin_id
            for cell in self.cells
            if cell.fact is fact and cell.status is EvidenceStatus.DISTINGUISHED
        )

    def sample_verdicts(self) -> Dict[str, Dict[str, str]]:
        return {
            sample_id: {
                plugin_id: self.table.stub_verdict(plugin_id, sample_id).value
                for plugin_id in self.table.plugins()
            }
            for sample_id in self.unveiled
        }

    def to_dict(self) -> dict:
        return {
            "table_name": self.table_name,
            "day": self.day,
            "unveiled": list(self.unveiled),
            "cells": [cell.to_dict() for cell in self.cells],
            "contradictions": list(self.contradictions),
            "boundary_probes": list(self.boundary_probes),
            "sample_verdicts": self.sample_verdicts(),
        }


def analyze(
    table: FixtureTable,
    ledger: ExperimentLedger,
    day: Optional[str] = None,
) -> EvidenceReport:
    """Turn an unveiled sample set into per-plugin/per-fact evidence cells."""
    day = day or ledger.day
    unveiled_ids = tuple(sorted(ledger.unveiled_set(day)))
    unveiled = [table.sample(sample_id) for sample_id in unveiled_ids]

    boundary_probes = tuple(
        f"{plugin_id}/{sample_id}"
        for sample_id in unveiled_ids
        for plugin_id in table.plugins()
        if table.stub_verdict(plugin_id, sample_id) is Verdict.UNKNOWN
    )

    # First pass: classify every plugin/fact cell from the comparisons alone.
    preliminary: Dict[str, Dict[Fact, FactEvidence]] = {}
    for plugin_id in table.plugins():
        preliminary[plugin_id] = {}
        for fact in Fact:
            controlled: List[Tuple[str, str]] = []
            confounded: List[Tuple[str, str]] = []
            reacts_on_controlled = False
            constant_on_controlled = False
            for index, left in enumerate(unveiled):
                for right in unveiled[index + 1:]:
                    differing = _differing_facts(left, right, table)
                    if not differing:
                        continue
                    reaction = _reaction(
                        table, plugin_id, left.sample_id, right.sample_id
                    )
                    if reaction is None:
                        continue
                    pair = (left.sample_id, right.sample_id)
                    if differing == frozenset((fact,)):
                        controlled.append(pair)
                        if reaction == "reacts":
                            reacts_on_controlled = True
                        else:
                            constant_on_controlled = True
                    elif fact in differing and reaction == "reacts":
                        confounded.append(pair)

            if reacts_on_controlled:
                # A controlled reaction proves the fact even if other
                # multi-fact pairs also moved the plugin.
                status = EvidenceStatus.DISTINGUISHED
            elif constant_on_controlled:
                status = EvidenceStatus.NOT_SENSITIVE
            elif confounded:
                status = EvidenceStatus.CONFOUNDED
            else:
                status = EvidenceStatus.UNTESTED

            preliminary[plugin_id][fact] = FactEvidence(
                plugin_id=plugin_id,
                fact=fact,
                status=status,
                controlled_pairs=tuple(controlled),
                confounded_pairs=tuple(confounded),
            )

    # A plugin is answerable for every fact it distinguished anywhere in the
    # round, including facts proven from pairs unrelated to the current cell.
    def watched_facts(plugin_id: str) -> FrozenSet[Fact]:
        return frozenset(
            fact
            for fact, cell in preliminary[plugin_id].items()
            if cell.status is EvidenceStatus.DISTINGUISHED
        )

    # Second pass: promised verdicts may only contradict facts the plugin has
    # demonstrably committed to watching.  A red light on a multi-fact pair
    # before any single-fact trial exists is never a label contradiction.
    contradictions: List[str] = []
    cells: List[FactEvidence] = []
    for plugin_id in table.plugins():
        watched = watched_facts(plugin_id)
        for sample in unveiled:
            if not _verdict_agrees(sample, table, plugin_id, watched):
                contradictions.append(f"{plugin_id}/{sample.sample_id}")
        plugin_contradicted = any(
            item.startswith(f"{plugin_id}/") for item in contradictions
        )
        for fact in Fact:
            cell = preliminary[plugin_id][fact]
            if plugin_contradicted:
                cell = FactEvidence(
                    plugin_id=plugin_id,
                    fact=fact,
                    status=EvidenceStatus.CONTRADICTS_LABELS,
                    controlled_pairs=cell.controlled_pairs,
                    confounded_pairs=cell.confounded_pairs,
                )
            cells.append(cell)

    return EvidenceReport(
        table_name=table.name,
        day=day,
        unveiled=unveiled_ids,
        cells=tuple(cells),
        contradictions=tuple(contradictions),
        boundary_probes=boundary_probes,
        table=table,
    )
