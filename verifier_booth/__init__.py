"""Verification booth: evidence-driven admission desk for exhibit notices.

The package models three real-world facts that a notice may depend on:

* ``identity``  -- whether a sample was signed by the registered author;
* ``integrity`` -- whether the content fingerprint still matches the author's
  published fingerprint (a swapped sample fails this fact);
* ``region``    -- whether the sample's workstation lies inside the author's
  registered station scope.

Plugin names never decide what a plugin checks.  Only controlled comparisons
on samples with known truth labels can distinguish a fact that a plugin
actually tests from a pattern that could be explained by co-varying facts.
"""

from .model import (
    Decision,
    EvidenceStatus,
    Fact,
    Notice,
    NoticeKind,
    Sample,
    Verdict,
)
from .fixtures import AuthorRegistration, FixtureTable, primary_table, alternate_table
from .bench import EvidenceReport, FactEvidence, ExperimentLedger, analyze
from .desk import CaseEntry, Desk, DeskConfig, evaluate_notice

__all__ = [
    "Decision",
    "EvidenceStatus",
    "Fact",
    "Notice",
    "NoticeKind",
    "Sample",
    "Verdict",
    "AuthorRegistration",
    "FixtureTable",
    "primary_table",
    "alternate_table",
    "EvidenceReport",
    "FactEvidence",
    "ExperimentLedger",
    "analyze",
    "CaseEntry",
    "Desk",
    "DeskConfig",
    "evaluate_notice",
]
