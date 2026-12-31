"""Evidence grading contracts for the specialist agents."""

from dataclasses import dataclass
from enum import StrEnum


class Verdict(StrEnum):
    RELEVANT = "relevant"
    AMBIGUOUS = "ambiguous"
    IRRELEVANT = "irrelevant"


@dataclass(frozen=True)
class EvidenceGrade:
    verdict: Verdict
    rationale: str
    source_ids: tuple[str, ...] = ()
