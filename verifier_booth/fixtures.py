"""Synthetic sample catalogs and vendor-promised local stubs.

A fixture table bundles three things:

1. the public fingerprint shelf -- registrations of synthetic authors, their
   public fingerprints and the workstation regions they are approved for;
2. the synthetic sample catalog, with truth labels derived from the shelf;
3. the vendor sample table -- the only input/output pairs the local stubs are
   allowed to answer.  Samples outside the table get ``UNKNOWN`` instead of a
   guessed verdict; that is the stub's issuable boundary.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Mapping, Tuple

from .model import Fact, Sample, Verdict


def _fp(fill: str) -> str:
    """Build a deterministic 64-hex-character fingerprint placeholder."""
    return (fill * 64)[:64]


FP_A = _fp("a")
FP_B = _fp("b")
FP_ROGUE = _fp("7")
CONTENT_C0 = _fp("0")
CONTENT_C2 = _fp("2")
CONTENT_C4 = _fp("4")
CONTENT_C5 = _fp("5")
CONTENT_C6 = _fp("6")


@dataclass(frozen=True)
class AuthorRegistration:
    """One public fingerprint entry on the registration shelf."""

    author_id: str
    public_fp: str
    allowed_regions: Tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "author_id": self.author_id,
            "public_fp": self.public_fp,
            "allowed_regions": list(self.allowed_regions),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AuthorRegistration":
        return cls(
            author_id=data["author_id"],
            public_fp=data["public_fp"],
            allowed_regions=tuple(data["allowed_regions"]),
        )


def _catalog_samples() -> Dict[str, Sample]:
    return {
        # Control: registered author, untouched content, approved workstation.
        "S0": Sample("S0", "author_a", FP_A, CONTENT_C0, "north", False),
        # Identity mutant: same content and workstation, foreign signing
        # fingerprint -- differs from S0 on identity alone.
        "S1": Sample("S1", "author_a", FP_ROGUE, CONTENT_C0, "north", False),
        # Integrity mutant: genuine signature, swapped content -- differs from
        # S0 on integrity alone.
        "S2": Sample("S2", "author_a", FP_A, CONTENT_C2, "north", True),
        # Region mutant: genuine signature and content at an unapproved
        # workstation -- differs from S0 on region alone.
        "S3": Sample("S3", "author_a", FP_A, CONTENT_C0, "west", False),
        # Double mutant: identity and integrity change together.
        "S4": Sample("S4", "author_a", FP_ROGUE, CONTENT_C4, "north", True),
        # Fresh, fully admissible new sample from a second author.
        "S5": Sample("S5", "author_b", FP_B, CONTENT_C5, "south", False),
        # Catalog sample deliberately missing from the vendor table: stubs may
        # only answer UNKNOWN for it (issuable boundary probe).
        "S6": Sample("S6", "author_b", FP_B, CONTENT_C6, "south", False),
    }


def _registrations() -> Dict[str, AuthorRegistration]:
    return {
        "author_a": AuthorRegistration("author_a", FP_A, ("north", "hub")),
        "author_b": AuthorRegistration("author_b", FP_B, ("south",)),
    }


@dataclass(frozen=True)
class FixtureTable:
    """Catalog plus the promised stub responses for one vendor table."""

    name: str
    description: str
    registrations: Mapping[str, AuthorRegistration]
    samples: Mapping[str, Sample]
    plugin_responses: Mapping[str, Mapping[str, Verdict]] = field(default_factory=dict)

    # -- shelf lookups -----------------------------------------------------

    def registration_of(self, author_id: str):
        return self.registrations.get(author_id)

    def sample(self, sample_id: str) -> Sample:
        if sample_id not in self.samples:
            raise KeyError(f"unknown sample {sample_id!r}")
        return self.samples[sample_id]

    # -- local stub behavior ----------------------------------------------

    def plugins(self) -> Tuple[str, ...]:
        return tuple(self.plugin_responses)

    def stub_verdict(self, plugin_id: str, sample_id: str) -> Verdict:
        """Answer exactly what the vendor table promises; never guess."""
        table = self.plugin_responses.get(plugin_id)
        if table is None:
            raise KeyError(f"unknown plugin {plugin_id!r}")
        return table.get(sample_id, Verdict.UNKNOWN)

    def truth_labels(self, sample_id: str) -> Dict[str, bool]:
        sample = self.sample(sample_id)
        return {
            fact.value: sample.truth_label(fact, self) for fact in Fact
        }

    # -- (de)serialization -------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "registrations": [item.to_dict() for item in self.registrations.values()],
            "samples": [sample.to_dict() for sample in self.samples.values()],
            "plugin_responses": {
                plugin_id: {
                    sample_id: verdict.value
                    for sample_id, verdict in responses.items()
                }
                for plugin_id, responses in self.plugin_responses.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FixtureTable":
        registrations = {
            item["author_id"]: AuthorRegistration.from_dict(item)
            for item in data["registrations"]
        }
        samples = {
            sample_data["sample_id"]: Sample.from_dict(sample_data)
            for sample_data in data["samples"]
        }
        plugin_responses = {
            plugin_id: {
                sample_id: Verdict(value)
                for sample_id, value in responses.items()
            }
            for plugin_id, responses in data["plugin_responses"].items()
        }
        table = cls(
            name=data["name"],
            description=data.get("description", ""),
            registrations=registrations,
            samples=samples,
            plugin_responses=plugin_responses,
        )
        table.validate()
        return table

    def validate(self) -> None:
        """Reject tables whose promised answers contradict known labels."""
        for sample_id in self.samples:
            labels = self.truth_labels(sample_id)
            for plugin_id, responses in self.plugin_responses.items():
                verdict = responses.get(sample_id)
                if verdict is None:
                    continue  # outside the issuable boundary: UNKNOWN is fine
                if verdict is Verdict.UNKNOWN:
                    raise ValueError(
                        f"{plugin_id}/{sample_id}: UNKNOWN must be represented "
                        "by leaving the sample out of the vendor table"
                    )
        for plugin_id, responses in self.plugin_responses.items():
            unknown = set(responses) - set(self.samples)
            if unknown:
                raise ValueError(
                    f"{plugin_id}: responses reference unknown samples "
                    f"{sorted(unknown)}"
                )


def primary_table() -> FixtureTable:
    """Vendor table A: the two plugins really watch different facts.

    ``identity-reader`` turns red exactly when the identity label is false.
    ``content-guard`` turns red when either integrity or region fails, so the
    two plugins cannot both explain a single red light.
    """
    samples = _catalog_samples()
    table_samples = {sid: s for sid, s in samples.items() if sid != "S6"}
    registrations = _registrations()

    def identity_verdict(sample: Sample) -> Verdict:
        registration = registrations[sample.claimed_author]
        genuine = sample.signing_fp == registration.public_fp
        return Verdict.VALID if genuine else Verdict.INVALID

    def guard_verdict(sample: Sample) -> Verdict:
        registration = registrations[sample.claimed_author]
        intact = not sample.tampered
        in_scope = sample.workstation_region in registration.allowed_regions
        return Verdict.VALID if intact and in_scope else Verdict.INVALID

    plugin_responses = {
        "identity-reader": {
            sid: identity_verdict(sample) for sid, sample in table_samples.items()
        },
        "content-guard": {
            sid: guard_verdict(sample) for sid, sample in table_samples.items()
        },
    }
    table = FixtureTable(
        name="vendor-table-a",
        description=(
            "identity-reader independently tests identity; content-guard "
            "independently tests integrity and region"
        ),
        registrations=registrations,
        samples=samples,
        plugin_responses=plugin_responses,
    )
    table.validate()
    return table


def alternate_table() -> FixtureTable:
    """Vendor table B: both plugins key on identity only.

    The catalog and truth labels are unchanged; only the promised responses
    differ.  Re-running the same round on this table must conclude that the
    second plugin adds no integrity or region evidence despite its name.
    """
    base = primary_table()
    identity_responses = dict(base.plugin_responses["identity-reader"])
    plugin_responses = {
        "identity-reader": dict(identity_responses),
        "content-guard": dict(identity_responses),
    }
    table = FixtureTable(
        name="vendor-table-b",
        description=(
            "both plugins respond to identity alone; the second plugin name "
            "does not create integrity or region evidence"
        ),
        registrations=base.registrations,
        samples=base.samples,
        plugin_responses=plugin_responses,
    )
    table.validate()
    return table


def load_table(path: Path) -> FixtureTable:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return FixtureTable.from_dict(data)


def save_table(table: FixtureTable, path: Path) -> None:
    target = Path(path)
    pending = target.with_suffix(target.suffix + ".next")
    pending.write_text(
        json.dumps(table.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    pending.replace(target)
