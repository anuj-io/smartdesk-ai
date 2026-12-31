"""Evidence grading contracts and conservative offline grading."""

from dataclasses import dataclass
from enum import StrEnum
import re

from smartdesk.retrieval import KnowledgeRecord


class Verdict(StrEnum):
    RELEVANT = "relevant"
    AMBIGUOUS = "ambiguous"
    IRRELEVANT = "irrelevant"


@dataclass(frozen=True)
class EvidenceGrade:
    verdict: Verdict
    rationale: str
    source_ids: tuple[str, ...] = ()


# Common question words and procedural filler carry little subject information.
_STOP = frozenset(
    "a an the i my me do does how what when where why can could would should "
    "is are am to for of on in it its this that and or with from about please "
    "get set up configure request need help tell use using work works policy "
    "company employee find check change update process procedure information "
    "steps want apply follow know much many then there also have has be by".split()
)


def _terms(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {word.removesuffix("s") for word in words if len(word) > 2 and word not in _STOP}


_LEAD_TIME = re.compile(r"\bhow (?:far|early|much notice|many (?:days|weeks|hours))\b", re.I)


def _question_terms(text: str) -> set[str]:
    terms = _terms(text)
    if _LEAD_TIME.search(text) and not re.search(r"how many days of", text, re.I):
        terms -= {"far", "early", "notice", "advance", "day", "week", "hour"}
        terms.add("leadtime")
    return terms


def offline_grade(
    question: str, records: list[KnowledgeRecord], *, focus: str | None = None
) -> EvidenceGrade:
    """Require strong subject overlap before returning a source without a model."""
    terms = _question_terms(question)
    focus_terms = _question_terms(focus) if focus else terms
    if not terms or not records:
        return EvidenceGrade(Verdict.IRRELEVANT, "No subject evidence.")
    relevant = []
    partial = False
    for record in records:
        subject = _terms(f"{record.topic} {record.question}")
        passage = subject | _terms(record.answer)
        if re.search(r"\b(?:days?|weeks?|hours?|months?)\b", record.answer, re.I) and re.search(
            r"\b(?:before|advance|prior|at least)\b", record.answer, re.I
        ):
            passage.add("leadtime")
        overlap = terms & passage
        if overlap:
            partial = True
        focus_supported = not focus_terms or len(focus_terms & passage) / len(focus_terms) >= 0.75
        if terms & subject and len(overlap) / len(terms) >= 0.75 and focus_supported:
            relevant.append(record.id)
    if relevant:
        return EvidenceGrade(Verdict.RELEVANT, "Subject terms match the policy.", tuple(relevant))
    if partial:
        return EvidenceGrade(Verdict.AMBIGUOUS, "Only part of the question is supported.")
    return EvidenceGrade(Verdict.IRRELEVANT, "No matching subject evidence.")


def validate_grade(
    verdict: Verdict, source_ids: list[str], records: list[KnowledgeRecord]
) -> EvidenceGrade:
    """A relevant verdict must identify only sources actually retrieved."""
    available = {record.id for record in records}
    if verdict == Verdict.RELEVANT:
        if not source_ids or any(source_id not in available for source_id in source_ids):
            return EvidenceGrade(Verdict.AMBIGUOUS, "The grader did not identify valid sources.")
        return EvidenceGrade(verdict, "Retrieved passages support the question.", tuple(dict.fromkeys(source_ids)))
    return EvidenceGrade(verdict, "Retrieved passages do not fully support the question.")
