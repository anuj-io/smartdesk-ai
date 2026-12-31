"""Credential-free retrieval checks. FAISS checks use fake embeddings and real indexes."""

from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
from types import ModuleType

import pytest
from langchain_core.embeddings import Embeddings

from smartdesk.index import LocalRetriever, build_indexes, load_index, load_records
from smartdesk.state import Domain


class FakeEmbeddings(Embeddings):
    """Deterministic hashed word vectors for exercising the real FAISS store."""

    @staticmethod
    def vector(text: str) -> list[float]:
        counts = Counter(re.findall(r"[a-z0-9]+", text.lower()))
        vector = [0.0] * 512
        for word, count in counts.items():
            bucket = int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], "big") % len(vector)
            vector[bucket] += count
        norm = math.sqrt(sum(value * value for value in vector)) or 1
        return [value / norm for value in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self.vector(text)


def test_reviewed_corpus_has_stable_ids_and_complete_records():
    records = load_records()
    assert len(records) == len({record.id for record in records}) >= 40
    for domain in Domain:
        subset = [record for record in records if record.domain == domain]
        assert [record.id for record in subset] == [f"{domain.value}-{n:03}" for n in range(1, len(subset) + 1)]
        assert all(record.source.endswith(record.id) for record in subset)
        assert all(len(record.answer.split()) >= 12 for record in subset)
    assert not any("flicker" in record.answer.lower() or "flicker" in record.question.lower()
                   for record in records)


@pytest.mark.parametrize(("domain", "query", "expected"), [
    (Domain.IT, "How can I set up my VPN connection?", "IT-001"),
    (Domain.IT, "I forgot my password", "IT-002"),
    (Domain.IT, "Someone sent me a phishing email", "IT-016"),
    (Domain.IT, "How do I connect to Wi-Fi?", "IT-006"),
    (Domain.HR, "How much vacation leave do I have left?", "HR-008"),
    (Domain.HR, "Where can I get my payslip?", "HR-005"),
    (Domain.HR, "When will my salary be paid?", "HR-004"),
    (Domain.HR, "I am sick and cannot work", "HR-002"),
])
def test_lexical_paraphrases(domain, query, expected):
    hits = LocalRetriever().search(query, domain)
    assert hits[0].id == expected
    assert len(hits) <= 3
    assert all(record.domain == domain for record in hits)


def test_lexical_isolation_limits_and_gap():
    retriever = LocalRetriever()
    assert all(r.domain == Domain.HR for r in retriever.search("VPN setup", Domain.HR))
    assert retriever.search("My monitor keeps flickering", Domain.IT) == []
    assert retriever.search("", Domain.IT) == []
    assert retriever.search("VPN", Domain.IT, limit=0) == []
    assert len(retriever.search("VPN", Domain.IT, limit=1)) == 1
    with pytest.raises(ValueError):
        retriever.search("VPN", "UNKNOWN")


def test_lexical_scores_match_search_and_stay_in_domain():
    retriever = LocalRetriever()
    for domain in Domain:
        scores = retriever.scores("leave portal request", domain)
        records = {record.id: record for record in retriever.records}
        assert scores and all(score > 0 for score in scores.values())
        assert all(records[key].domain == domain for key in scores)
        expected = sorted(scores, key=lambda key: (-scores[key], key))
        assert [record.id for record in retriever.search(
            "leave portal request", domain, limit=100
        )] == expected
    assert retriever.scores("", Domain.IT) == {}
    with pytest.raises(ValueError):
        retriever.scores("leave", "UNKNOWN")


def test_reject_duplicate_and_wrong_domain(tmp_path):
    records = load_records()
    row = records[0]
    value = {"id": row.id, "domain": row.domain.value, "topic": row.topic,
             "question": row.question, "answer": row.answer, "source": row.source}
    (tmp_path / "it.jsonl").write_text((json.dumps(value) + "\n") * 2)
    (tmp_path / "hr.jsonl").write_text("")
    with pytest.raises(ValueError, match="it.jsonl:2"):
        load_records(tmp_path)
    (tmp_path / "it.jsonl").write_text(json.dumps({**value, "domain": "HR"}) + "\n")
    with pytest.raises(ValueError, match="it.jsonl:1"):
        load_records(tmp_path)


@pytest.fixture
def indexed(tmp_path):
    pytest.importorskip("faiss")
    pytest.importorskip("langchain_community")
    path = tmp_path / "indices"
    embeddings = FakeEmbeddings()
    build_indexes(index_dir=path, embeddings=embeddings, model_name="fake-test-model")
    return path, embeddings


def test_faiss_roundtrip_and_domain_isolation(indexed):
    path, embeddings = indexed
    assert (path / "it" / "index.faiss").is_file()
    assert (path / "hr" / "index.faiss").is_file()
    assert not list(path.rglob("*.pkl"))
    retriever = load_index(path, embeddings=embeddings, model_name="fake-test-model")
    for domain, query, expected in [
        (Domain.IT, "How do I configure the company VPN?", "IT-001"),
        (Domain.HR, "Where can I download my payslip?", "HR-005"),
    ]:
        hits = retriever.search(query, domain)
        assert hits[0].id == expected
        assert len(hits) == 3
        assert all(record.domain == domain for record in hits)
        assert all(record.source.endswith(record.id) for record in hits)
    assert len(retriever.search("VPN", Domain.HR, limit=1)) == 1
    assert retriever.search(" ", Domain.IT) == []
    assert retriever.search("VPN", Domain.IT, limit=0) == []


def test_reranking_is_opt_in_and_keeps_faiss_domain_boundary(indexed):
    from smartdesk.rerank import RerankedRetriever

    path, embeddings = indexed
    semantic = load_index(path, embeddings=embeddings)
    original = semantic.search("VPN setup", Domain.IT)
    reranked = RerankedRetriever(semantic, candidate_k=10)
    hits = reranked.search("VPN setup", Domain.IT)
    assert hits and all(record.domain == Domain.IT for record in hits)
    assert {record.id for record in hits} <= {
        record.id for record in semantic.search("VPN setup", Domain.IT, limit=10)
    }
    assert semantic.search("VPN setup", Domain.IT) == original


def test_faiss_rejects_model_mismatch_and_corrupt_metadata(indexed):
    path, embeddings = indexed
    with pytest.raises(ValueError, match="Model name"):
        load_index(path, embeddings=embeddings, model_name="other-model")
    (path / "hr" / "records.json").write_text("[]")
    with pytest.raises(ValueError, match="checksum"):
        load_index(path, embeddings=embeddings)


def test_cli_help_does_not_load_models():
    result = subprocess.run(
        [sys.executable, "-m", "smartdesk.index", "--help"],
        capture_output=True, text=True, check=True,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert "--allow-download" in result.stdout
    assert "--index-dir" in result.stdout


@pytest.mark.parametrize("allow_download", [False, True])
def test_local_embedding_configuration_and_warmup(monkeypatch, allow_download):
    from smartdesk.index import _local_embeddings

    calls = []

    class StubEmbeddings:
        def __init__(self, **kwargs):
            calls.append(kwargs)

        def embed_query(self, query):
            calls.append(query)
            return [1.0]

    module = ModuleType("langchain_huggingface")
    module.HuggingFaceEmbeddings = StubEmbeddings
    monkeypatch.setitem(sys.modules, "langchain_huggingface", module)
    assert isinstance(_local_embeddings("local-model", allow_download), StubEmbeddings)
    assert calls == [
        {"model_name": "local-model",
         "model_kwargs": {"device": "cpu", "local_files_only": not allow_download},
         "encode_kwargs": {"normalize_embeddings": True}},
        "SmartDesk",
    ]
