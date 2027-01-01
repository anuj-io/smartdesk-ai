"""Reproducible SmartDesk evaluation. No UI, ticket service or employee database."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from threading import Lock
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from smartdesk.index import DATA_DIR, INDEX_DIR, LocalRetriever, load_index, load_records
from smartdesk.model import (
    Action, GEMINI_DECISION_MODEL, GEMINI_TEXT_MODEL, configured_model, uses_gemini,
)
from smartdesk.retrieval import Retriever
from smartdesk.state import Domain, Settings
from smartdesk.supervisor import build_supervisor

DEFAULT_CASES = DATA_DIR.parent / "evals/cases.jsonl"


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1)
    action: Action
    domain: Domain | None
    sources: list[str]
    grade: Literal["relevant", "ambiguous", "irrelevant"] | None = None
    evidence: list[str] | None = None


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    bucket: Literal["paraphrase", "near_miss", "chain", "boundary"]
    turns: list[Turn] = Field(min_length=1)


def read_cases(path: Path, records: dict) -> list[Case]:
    cases = []
    seen = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        case = Case.model_validate_json(line)
        if case.id in seen:
            raise ValueError(f"Duplicate case ID at line {number}")
        seen.add(case.id)
        for turn in case.turns:
            if (turn.action == "answer") != bool(turn.sources):
                raise ValueError(f"{case.id} needs sources exactly when expecting an answer")
            if case.bucket == "paraphrase" and turn.action != "answer":
                raise ValueError(f"Missing paraphrase target in {case.id}")
            if (turn.grade is None) != (turn.evidence is None):
                raise ValueError(f"Incomplete grading probe in {case.id}")
            for key in turn.sources + (turn.evidence or []):
                if key not in records:
                    raise ValueError(f"Unknown policy {key} in {case.id}")
            source_domains = {records[key].domain for key in turn.sources}
            if turn.sources and source_domains != ({turn.domain} if turn.domain else set(Domain)):
                raise ValueError(f"Wrong source domain in {case.id}")
        cases.append(case)
    if not cases:
        raise ValueError("Empty evaluation dataset")
    return cases


class Fusion:
    """Evaluation-only reciprocal rank fusion with a shared domain filter."""
    def __init__(self, lexical: Retriever, semantic: Retriever):
        self.engines = lexical, semantic

    def search(self, query, domain, *, limit=3):
        if limit <= 0:
            return []
        scores = defaultdict(float)
        records = {}
        for engine in self.engines:
            for rank, row in enumerate(engine.search(query, domain, limit=10), 1):
                if row.domain == domain:
                    scores[row.id] += 1 / (60 + rank)
                    records[row.id] = row
        order = sorted(scores, key=lambda key: (-scores[key], key))
        return [records[key] for key in order[:limit]]


def retrieval_scores(cases, engine):
    rows = []
    for case in cases:
        if case.bucket != "paraphrase":
            continue
        for index, turn in enumerate(case.turns, 1):
            hits = engine.search(turn.question, turn.domain, limit=3)
            ids = [hit.id for hit in hits[:3]]
            rank = next((i for i, key in enumerate(ids, 1) if key in turn.sources), None)
            rows.append({"id": f"{case.id}.{index}", "ids": ids, "rank": rank,
                         "recall": len(set(ids) & set(turn.sources)) / len(set(turn.sources))})
    n = len(rows)
    return {"n": n, "recall_at_3": sum(r["recall"] for r in rows) / n if n else None,
            "mrr_at_3": sum(1/r["rank"] for r in rows if r["rank"]) / n if n else None,
            "rows": rows}


def fingerprint(paths):
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def evaluate(cases, records, graph, model):
    from smartdesk.eval_trace import run_turn, probe_grade

    turns, probes = [], []
    for case in cases:
        messages = []
        for index, turn in enumerate(case.turns, 1):
            key = f"{case.id}.{index}"
            messages.append({"role": "user", "content": turn.question})
            result = run_turn(graph, messages)
            messages.append({"role": "assistant", "content": result.pop("notice")})
            turns.append(dict(result, id=key, bucket=case.bucket,
                              expected=turn.model_dump(mode="json", exclude_none=False)))
            print(key, result["action"], round(result["latency_ms"]), "ms", file=sys.stderr, flush=True)
            if turn.grade:
                evidence = [records[k] for k in turn.evidence]
                actual = probe_grade(turn.question, evidence, model=model)
                probes.append({"id": key, "expected": turn.grade, "actual": actual})
    return turns, probes


class CountedModel:
    """Keep fallback decisions in the score, but disclose failed structured calls."""
    def __init__(self, client):
        self.client = client
        self.calls = self.errors = 0
        self.by_schema = {}
        self._lock = Lock()

    @property
    def separate_excerpt(self):
        return getattr(self.client, "separate_excerpt", False)

    def with_structured_output(self, schema, **kwargs):
        from langchain_core.runnables import RunnableLambda

        def invoke(messages):
            with self._lock:
                self.calls += 1
                stats = self.by_schema.setdefault(schema.__name__, {"calls": 0, "errors": 0})
                stats["calls"] += 1
            try:
                return schema.model_validate(
                    self.client.with_structured_output(schema, **kwargs).invoke(messages)
                )
            except Exception:
                with self._lock:
                    self.errors += 1
                    stats["errors"] += 1
                raise

        return RunnableLambda(invoke)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--engine", choices=["lexical", "faiss", "hybrid", "reranked"], default="lexical",
                        help="End-to-end engine. Index-based modes also compare retrieval rankings.")
    parser.add_argument("--live", action="store_true", help="Send evaluation cases to the configured model")
    parser.add_argument("--output", type=Path, default=Path("evals/runs/latest"))
    parser.add_argument("--bucket", choices=["paraphrase", "near_miss", "chain", "boundary"])
    args = parser.parse_args(argv)
    records = {r.id: r for r in load_records()}
    cases = read_cases(args.cases, records)
    if args.bucket:
        cases = [c for c in cases if c.bucket == args.bucket]
        if not cases:
            parser.error("No cases in selected bucket")
    settings = Settings()
    model = None
    if args.live:
        from dotenv import load_dotenv
        load_dotenv()
        settings = Settings.from_env()
        if settings.provider != "bedrock" and not settings.llm_base_url and not uses_gemini(settings):
            parser.error("--live requires an explicit endpoint, Bedrock or Gemini configuration")
        client = configured_model(settings)
        if client is None:
            parser.error("--live requires a model and an API key")
        model = CountedModel(client)
    engines = {"lexical": LocalRetriever()}
    if args.engine != "lexical":
        if not (INDEX_DIR / "manifest.json").is_file():
            parser.error("Build indexes first with python -m smartdesk.index build --allow-download")
        engines["faiss"] = load_index()
        if engines["faiss"]._records != records:
            parser.error("Handbook changed. Rebuild indexes before comparing retrieval.")
        engines["hybrid"] = Fusion(engines["lexical"], engines["faiss"])
        if args.engine == "reranked":
            from smartdesk.rerank import RerankedRetriever
            engines["reranked"] = RerankedRetriever(engines["faiss"], engines["lexical"])
    retrieval = {name: retrieval_scores(cases, engine) for name, engine in engines.items()}
    graph = build_supervisor(engines[args.engine], settings, model=model)
    turns, probes = evaluate(cases, records, graph, model)
    if model and model.calls and model.calls == model.errors:
        parser.error("All model calls failed. Check endpoint, credentials and structured output support.")
    model_name = settings.bedrock_model if settings.provider == "bedrock" else settings.llm_model
    meta = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "engine": args.engine, "mode": "live" if model else "offline",
        "model": (GEMINI_TEXT_MODEL if uses_gemini(settings) else model_name) if model else None,
        "provider": ("bedrock" if settings.provider == "bedrock" else "gemini" if uses_gemini(settings) else "openai") if model else "offline",
        "decision_model": GEMINI_DECISION_MODEL if model and uses_gemini(settings) else None,
        "model_calls": model.calls if model else 0, "model_errors": model.errors if model else 0,
        "calls_by_schema": model.by_schema if model else {},
        "cases": len(cases), "turns": len(turns), "bucket": args.bucket,
        "dataset_sha256": fingerprint([args.cases]),
        "handbook_sha256": fingerprint(DATA_DIR.glob("*.jsonl")),
        "code_sha256": fingerprint(Path(__file__).parent.glob("*.py")),
        "index_sha256": fingerprint([INDEX_DIR / "manifest.json"]) if len(engines) > 1 else None,
    }
    report = {"metadata": meta, "retrieval": retrieval, "turns": turns, "probes": probes}
    args.output.parent.mkdir(exist_ok=True, parents=True)
    from smartdesk.eval_metrics import summarize, markdown
    report["scores"] = summarize(turns, probes)
    args.output.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    models = " + ".join(name for name in (meta["decision_model"], meta["model"]) if name)
    lines = ["# SmartDesk evaluation", "",
             f"{meta['cases']} cases · {len(turns)} turns · {args.engine} · {models or 'offline'}",
             f"\nStructured calls {meta['model_calls']} · Errors {meta['model_errors']}", "",
             "## Retrieval with the target domain supplied", "",
             "| Engine | Queries | Recall@3 | MRR@3 |", "|---|---:|---:|---:|"]
    for name, result in retrieval.items():
        if result["n"]:
            lines.append(f"| {name} | {result['n']} | {result['recall_at_3']:.3f} | {result['mrr_at_3']:.3f} |")
        else:
            lines.append(f"| {name} | 0 | — | — |")
    lines.extend(["", markdown(report["scores"]).rstrip()])
    args.output.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(args.output.with_suffix(".md"))


if __name__ == "__main__":
    main()
