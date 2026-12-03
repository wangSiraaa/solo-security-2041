"""Core value types shared by the bench, the stubs and the admission desk."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import FrozenSet


class Fact(str, Enum):
    """A real-world fact that a verification result may depend on."""

    IDENTITY = "identity"
    INTEGRITY = "integrity"
    REGION = "region"


class Verdict(str, Enum):
    """What a local stub answers for a given input sample.

    ``UNKNOWN`` means the sample is outside the vendor-promised sample table,
    i.e. outside the stub's issuable boundary.  It must never be guessed.
    """

    VALID = "valid"
    INVALID = "invalid"
    UNKNOWN = "unknown"


class NoticeKind(str, Enum):
    """Where a notice originates and which facts it therefore needs."""

    PARTY = "party_notice"        # 当事人通知：柜台可接收
    BULLETIN = "bulletin"         # 展会总公告：柜台接收范围之外
    PARTY_FUTURE = "party_future"  # 当事人通知，但公开日期未到
    PARTY_SCOPE = "party_scope"    # 当事人通知，但请求超出现行变更范围


class EvidenceStatus(str, Enum):
    """How well an experiment round supports one fact for one plugin."""

    DISTINGUISHED = "distinguished"  # 单因子对照已试出：该插件独测此事实
    CONFOUNDED = "confounded"        # 只观察到多事实共同变化
    NOT_SENSITIVE = "not_sensitive"  # 单因子对照显示该插件不看此事实
    UNTESTED = "untested"            # 当天没有任何可用对照
    CONTRADICTS_LABELS = "contradicts_labels"  # 输出与已知真值相反


class Decision(str, Enum):
    """The admission desk's reviewable verdict on one notice."""

    ADMITTED = "admitted"
    PENDING = "pending"
    REJECTED = "rejected"


@dataclass(frozen=True)
class Sample:
    """A synthetic exhibit sample whose truth labels are known.

    The three truth labels are derived from the registration shelf and the
    content descriptor, never from any plugin output:

    * identity  -- the claimed author is registered and ``signing_fp`` equals
      the registered public fingerprint;
    * integrity -- the content was not tampered with;
    * region    -- the sample workstation lies inside the claimed author's
      registered station scope.
    """

    sample_id: str
    claimed_author: str
    signing_fp: str
    content_fp: str
    workstation_region: str
    tampered: bool

    def truth_label(self, fact: Fact, table: "object | None" = None) -> bool:
        """Return the known truth value of ``fact`` for this sample."""
        if fact is Fact.INTEGRITY:
            return not self.tampered
        if table is None:
            raise ValueError("identity and region labels need a FixtureTable")
        registration = table.registration_of(self.claimed_author)
        if fact is Fact.IDENTITY:
            return (
                registration is not None
                and self.signing_fp == registration.public_fp
            )
        if fact is Fact.REGION:
            return (
                registration is not None
                and self.workstation_region in registration.allowed_regions
            )
        raise AssertionError(f"unhandled fact {fact!r}")

    def to_dict(self) -> dict:
        return {
            "sample_id": self.sample_id,
            "claimed_author": self.claimed_author,
            "signing_fp": self.signing_fp,
            "content_fp": self.content_fp,
            "workstation_region": self.workstation_region,
            "tampered": self.tampered,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Sample":
        return cls(
            sample_id=data["sample_id"],
            claimed_author=data["claimed_author"],
            signing_fp=data["signing_fp"],
            content_fp=data["content_fp"],
            workstation_region=data["workstation_region"],
            tampered=bool(data["tampered"]),
        )


@dataclass(frozen=True)
class Notice:
    """One update notification routed to the counter.

    ``required_facts`` is the set of facts whose evidence must be in place
    before the notice may be put into the exhibit case.
    """

    notice_id: str
    kind: NoticeKind
    sample_id: str
    required_facts: FrozenSet[Fact]
    published_on: str  # ISO date the notice becomes public

    def to_dict(self) -> dict:
        return {
            "notice_id": self.notice_id,
            "kind": self.kind.value,
            "sample_id": self.sample_id,
            "required_facts": sorted(fact.value for fact in self.required_facts),
            "published_on": self.published_on,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Notice":
        return cls(
            notice_id=data["notice_id"],
            kind=NoticeKind(data["kind"]),
            sample_id=data["sample_id"],
            required_facts=frozenset(Fact(name) for name in data["required_facts"]),
            published_on=data["published_on"],
        )
