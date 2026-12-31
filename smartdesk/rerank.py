"""Optional local reranking of domain-scoped semantic candidates."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from statistics import median
from time import perf_counter_ns

from smartdesk.index import INDEX_DIR, LocalRetriever, load_index, load_records
from smartdesk.retrieval import KnowledgeRecord, Retriever
from smartdesk.state import Domain


# Expand common phrases for lexical scoring only. The semantic query stays intact.
_EXPANSIONS = (
    (r"\btime off\b", "leave"),
    (r"\bbook (?:time off|leave)\b", "request"),
    (r"\bout of pocket\b", "expense"),
    (r"\bmoney back\b", "reimbursement"),
)


def _lexical_query(query: str) -> str:
    additions = [term for pattern, term in _EXPANSIONS if re.search(pattern, query, re.I)]
    return " ".join([query, *additions])


class RerankedRetriever:
    """Rerank semantic candidates with local BM25 scores and a rank prior.

    Pass a domain-scoped FaissRetriever as `semantic`. No model is loaded by
    the reranker. The caller explicitly opts in by constructing this wrapper.
    """

    def __init__(
        self,
        semantic: Retriever,
        lexical: LocalRetriever | None = None,
        *,
        candidate_k: int = 10,
    ) -> None:
        if candidate_k < 1:
            raise ValueError("candidate_k must be positive")
        self.semantic = semantic
        self.lexical = lexical if lexical is not None else LocalRetriever()
        self.candidate_k = candidate_k

    def search(self, query: str, domain: Domain, *, limit: int = 3) -> list[KnowledgeRecord]:
        domain = Domain(domain)
        if limit <= 0 or not query.strip():
            return []
        candidates = self.semantic.search(query, domain, limit=max(self.candidate_k, limit))
        # Enforce the domain boundary and keep only the first occurrence of an ID.
        unique: dict[str, KnowledgeRecord] = {}
        for record in candidates:
            if record.domain == domain:
                unique.setdefault(record.id, record)
        if not unique:
            return []
        scores = self.lexical.scores(_lexical_query(query), domain)
        maximum = max(scores.values(), default=0) or 1
        ranked = [
            (1 / (1 + 0.1 * rank) + scores.get(record.id, 0) / maximum, record)
            for rank, record in enumerate(unique.values())
        ]
        ranked.sort(key=lambda item: (-item[0], item[1].id))
        return [record for _, record in ranked[:limit]]


def benchmark(cases, reranked: RerankedRetriever, *, repeat: int = 3) -> dict:
    """Compare candidate coverage, top-three ranks and warm search latency."""
    if repeat < 1:
        raise ValueError("repeat must be positive")
    paraphrases, near_misses, queries = [], [], []
    for case in cases:
        if case.bucket not in {"paraphrase", "near_miss"}:
            continue
        for number, turn in enumerate(case.turns, 1):
            key = f"{case.id}.{number}"
            query, domain = turn.question, turn.domain
            if domain is None:
                continue
            queries.append((query, domain))
            candidates = reranked.semantic.search(
                query, domain, limit=max(20, reranked.candidate_k)
            )
            ids = [record.id for record in candidates]
            reordered = [
                record.id for record in reranked.search(
                    query, domain, limit=max(3, reranked.candidate_k)
                )
            ]
            if case.bucket == "paraphrase":
                targets = set(turn.sources)
                rank = next((i for i, key_id in enumerate(ids, 1) if key_id in targets), None)
                new_rank = next(
                    (i for i, key_id in enumerate(reordered, 1) if key_id in targets), None
                )
                paraphrases.append({
                    "id": key, "targets": sorted(targets), "semantic_rank": rank,
                    "reranked_rank": new_rank, "semantic_top3": ids[:3],
                    "reranked_top3": reordered[:3],
                    "coverage": {
                        str(k): len(targets & set(ids[:k])) / len(targets)
                        for k in (3, 10, 20)
                    },
                })
            else:
                near_misses.append({
                    "id": key, "semantic_top3": ids[:3], "reranked_top3": reordered[:3],
                    "fixed_probe_evidence": turn.evidence,
                })

    timings = {}
    for name, engine in (("semantic", reranked.semantic), ("reranked", reranked)):
        elapsed = []
        for _ in range(repeat):
            for query, domain in queries:
                start = perf_counter_ns()
                engine.search(query, domain, limit=3)
                elapsed.append((perf_counter_ns() - start) / 1_000_000)
        timings[name] = {"searches": len(elapsed), "median_ms": median(elapsed) if elapsed else None}

    n = len(paraphrases)
    def mean(values):
        return sum(values) / n if n else None

    return {
        "candidate_k": reranked.candidate_k,
        "paraphrases": n,
        "candidate_recall": {
            str(k): mean(row["coverage"][str(k)] for row in paraphrases) for k in (3, 10, 20)
        },
        "semantic_mrr_at_3": mean(
            1 / row["semantic_rank"] if row["semantic_rank"] and row["semantic_rank"] <= 3 else 0
            for row in paraphrases
        ),
        "reranked_mrr_at_3": mean(
            1 / row["reranked_rank"] if row["reranked_rank"] and row["reranked_rank"] <= 3 else 0
            for row in paraphrases
        ),
        "semantic_recall_at_3": mean(row["coverage"]["3"] for row in paraphrases),
        "reranked_recall_at_3": mean(
            len(set(row["targets"]) & set(row["reranked_top3"])) / len(row["targets"])
            for row in paraphrases
        ),
        "paraphrases_by_case": paraphrases, "near_misses": near_misses, "timings": timings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index-dir", type=Path, default=INDEX_DIR)
    parser.add_argument("--cases", type=Path, default=INDEX_DIR.parent.parent / "evals/cases.jsonl")
    parser.add_argument("--candidate-k", type=int, default=10)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if args.candidate_k < 1 or args.repeat < 1:
        parser.error("--candidate-k and --repeat must be positive")
    from smartdesk.eval import read_cases

    records = {record.id: record for record in load_records()}
    semantic = load_index(args.index_dir)
    if semantic._records != records:
        parser.error("Handbook changed. Rebuild the index before benchmarking.")
    cases = read_cases(args.cases, records)
    print(json.dumps(benchmark(cases, RerankedRetriever(semantic, candidate_k=args.candidate_k),
                               repeat=args.repeat), indent=2))


if __name__ == "__main__":
    main()
