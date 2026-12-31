"""Domain-isolated lexical and local FAISS retrieval.

The vector dependencies are optional until a FAISS index is built or loaded.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
import os
import sys
from pathlib import Path
import re
import tempfile
from typing import TYPE_CHECKING, Any

from smartdesk.retrieval import KnowledgeRecord
from smartdesk.state import Domain

# Keep PyTorch and FAISS from starting competing OpenMP pools on macOS.
if sys.platform == "darwin":
    os.environ.setdefault("OMP_NUM_THREADS", "1")

if TYPE_CHECKING:
    from langchain_core.embeddings import Embeddings

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
INDEX_DIR = DATA_DIR / "indices"
DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


def _record_from_dict(value: dict[str, Any]) -> KnowledgeRecord:
    fields = {"id", "domain", "topic", "question", "answer", "source"}
    if set(value) != fields or not all(isinstance(item, str) for item in value.values()):
        raise ValueError("A knowledge record must contain six string fields")
    return KnowledgeRecord(**{**value, "domain": Domain(value["domain"])})


def load_records(data_dir: Path = DATA_DIR) -> list[KnowledgeRecord]:
    """Read both JSONL files, validating domain membership and unique IDs."""
    records: list[KnowledgeRecord] = []
    seen: set[str] = set()
    for domain in Domain:
        path = Path(data_dir) / f"{domain.value.lower()}.jsonl"
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            try:
                record = _record_from_dict(json.loads(line))
                if record.domain != domain or record.id in seen:
                    raise ValueError("wrong domain or duplicate ID")
            except (ValueError, TypeError, AttributeError) as exc:
                raise ValueError(f"Invalid record at {path}:{number}") from exc
            seen.add(record.id)
            records.append(record)
    return records


# Small, explicit normalization helps the offline fallback with common phrasing.
_STOP = frozenset(
    "a an and are as at be can do does for from how i in is it me my of on or our "
    "the to what when where which who with work company please should get".split()
)
_ALIASES = {
    "configure": "setup", "configuration": "setup", "set": "setup",
    "connect": "setup", "connecting": "setup", "forgot": "forgotten",
    "forget": "forgotten", "passwords": "password", "passcode": "password",
    "payslip": "statement", "payslips": "statement", "statements": "statement",
    "salary": "payroll", "pay": "payroll",
    "vacation": "annual leave", "holiday": "annual leave",
    "holidays": "annual leave", "newstarter": "onboarding",
    "employees": "employee", "hire": "starter", "new": "starter",
    "lost": "lose", "losing": "lose", "authenticator": "secondfactor",
    "mfa": "secondfactor", "2fa": "secondfactor",
    "phishing": "suspicious", "spam": "suspicious",
    "printer": "printer", "printing": "printer",
    "reimbursement": "expense", "expenses": "expense",
}


def _tokens(text: str) -> list[str]:
    text = text.lower().replace("wi-fi", "wifi").replace("wi fi", "wifi")
    text = re.sub(r"\b(?:multi|two|second)[ -]factor\b", "secondfactor", text)
    words = re.findall(r"[a-z0-9]+", text)
    return [
        term
        for word in words if word not in _STOP
        for term in _ALIASES.get(word, word).split()
    ]


class LocalRetriever:
    """In-memory BM25-style lexical search. No model or network is required."""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.records = load_records(data_dir)
        self._terms: dict[Domain, list[tuple[KnowledgeRecord, Counter[str]]]] = {}
        self._frequencies: dict[Domain, Counter[str]] = {}
        self._average_lengths: dict[Domain, float] = {}
        for domain in Domain:
            rows = []
            frequencies: Counter[str] = Counter()
            for record in self.records:
                if record.domain != domain:
                    continue
                terms = Counter(
                    _tokens(record.topic + " " + record.question) * 2
                    + _tokens(record.answer)
                )
                rows.append((record, terms))
                frequencies.update(terms.keys())
            self._terms[domain] = rows
            self._frequencies[domain] = frequencies
            self._average_lengths[domain] = (
                sum(sum(terms.values()) for _, terms in rows) / len(rows) if rows else 1
            )

    def scores(self, query: str, domain: Domain) -> dict[str, float]:
        """Return positive BM25-style scores for records in the requested domain."""
        domain = Domain(domain)
        terms = sorted(set(_tokens(query)))
        if not terms:
            return {}
        rows = self._terms[domain]
        frequencies = self._frequencies[domain]
        average = self._average_lengths[domain] or 1
        scores = {}
        for record, counts in rows:
            length = sum(counts.values())
            score = 0.0
            for term in terms:
                count = counts[term]
                if count:
                    inverse = math.log1p((len(rows) - frequencies[term] + 0.5) / (frequencies[term] + 0.5))
                    score += inverse * count * 2.2 / (count + 1.2 * (0.25 + 0.75 * length / average))
            if score > 0:
                scores[record.id] = score
        return scores

    def search(self, query: str, domain: Domain, *, limit: int = 3) -> list[KnowledgeRecord]:
        domain = Domain(domain)
        if limit <= 0:
            return []
        scores = self.scores(query, domain)
        ranked = sorted(
            (record for record, _ in self._terms[domain] if record.id in scores),
            key=lambda record: (-scores[record.id], record.id),
        )
        return ranked[:limit]


def _local_embeddings(model_name: str, allow_download: bool) -> Embeddings:
    from langchain_huggingface import HuggingFaceEmbeddings

    embeddings = HuggingFaceEmbeddings(
        model_name=model_name,
        model_kwargs={"device": "cpu", "local_files_only": not allow_download},
        encode_kwargs={"normalize_embeddings": True},
    )
    # Initialize the model's native runtime before importing FAISS. Some CPU
    # builds otherwise encounter an OpenMP conflict on the first inference.
    embeddings.embed_query("SmartDesk")
    return embeddings


def _document_text(record: KnowledgeRecord) -> str:
    return f"{record.topic}\n{record.question}\n{record.answer}"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_indexes(
    data_dir: Path = DATA_DIR,
    index_dir: Path = INDEX_DIR,
    *,
    embeddings: Embeddings | None = None,
    model_name: str = DEFAULT_MODEL,
    allow_download: bool = False,
) -> None:
    """Build one LangChain FAISS index per domain and save metadata as JSON."""
    records = load_records(data_dir)
    if embeddings is None:
        embeddings = _local_embeddings(model_name, allow_download)
    import faiss
    from langchain_community.vectorstores import FAISS
    from langchain_core.documents import Document

    index_dir = Path(index_dir)
    index_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {"version": 1, "model_name": model_name, "domains": {}}
    # Finish both indexes before publishing the manifest. Checksums detect incomplete writes.
    with tempfile.TemporaryDirectory(dir=index_dir.parent) as temporary:
        staging = Path(temporary)
        for domain in Domain:
            subset = [record for record in records if record.domain == domain]
            if not subset:
                raise ValueError(f"No records for {domain}")
            folder = staging / domain.value.lower()
            folder.mkdir()
            documents = [
                Document(page_content=_document_text(record), metadata={"id": record.id})
                for record in subset
            ]
            store = FAISS.from_documents(documents, embeddings, ids=[record.id for record in subset])
            faiss.write_index(store.index, str(folder / "index.faiss"))
            payload = [
                {"id": r.id, "domain": r.domain.value, "topic": r.topic, "question": r.question,
                 "answer": r.answer, "source": r.source}
                for r in subset
            ]
            (folder / "records.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            manifest["domains"][domain.value] = {
                "index_sha256": _digest(folder / "index.faiss"),
                "records_sha256": _digest(folder / "records.json"),
            }
        (staging / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        for domain in Domain:
            destination = index_dir / domain.value.lower()
            destination.mkdir(exist_ok=True)
            for name in ("index.faiss", "records.json"):
                os.replace(staging / domain.value.lower() / name, destination / name)
        os.replace(staging / "manifest.json", index_dir / "manifest.json")


class FaissRetriever:
    """Search the selected domain's LangChain FAISS store."""

    def __init__(self, stores: dict[Domain, Any], records: dict[str, KnowledgeRecord]) -> None:
        self._stores = stores
        self._records = records

    def search(self, query: str, domain: Domain, *, limit: int = 3) -> list[KnowledgeRecord]:
        domain = Domain(domain)
        if limit <= 0 or not query.strip():
            return []
        store = self._stores[domain]
        matches = store.similarity_search(query, k=min(limit, store.index.ntotal))
        return [self._records[document.metadata["id"]] for document in matches]


def load_index(
    index_dir: Path = INDEX_DIR,
    *,
    embeddings: Embeddings | None = None,
    model_name: str | None = None,
    allow_download: bool = False,
) -> FaissRetriever:
    """Load trusted local FAISS files without Python pickle deserialization."""
    index_dir = Path(index_dir)
    manifest = json.loads((index_dir / "manifest.json").read_text(encoding="utf-8"))
    if manifest["version"] != 1:
        raise ValueError("Unsupported index version")
    if model_name is not None and model_name != manifest["model_name"]:
        raise ValueError("Model name differs from the index manifest")
    if embeddings is None:
        embeddings = _local_embeddings(manifest["model_name"], allow_download)
    import faiss
    from langchain_community.docstore.in_memory import InMemoryDocstore
    from langchain_community.vectorstores import FAISS
    from langchain_core.documents import Document

    stores = {}
    records: dict[str, KnowledgeRecord] = {}
    for domain in Domain:
        folder = index_dir / domain.value.lower()
        checks = manifest["domains"][domain.value]
        if (_digest(folder / "index.faiss") != checks["index_sha256"]
                or _digest(folder / "records.json") != checks["records_sha256"]):
            raise ValueError(f"Index checksum mismatch for {domain}")
        subset = [_record_from_dict(row) for row in json.loads((folder / "records.json").read_text(encoding="utf-8"))]
        for record in subset:
            if record.domain != domain or record.id in records:
                raise ValueError("Invalid index record domain or duplicate ID")
            records[record.id] = record
        index = faiss.read_index(str(folder / "index.faiss"))
        if not subset or index.ntotal != len(subset):
            raise ValueError(f"Index size mismatch for {domain}")
        documents = {
            r.id: Document(page_content=_document_text(r), metadata={"id": r.id}) for r in subset
        }
        stores[domain] = FAISS(
            embedding_function=embeddings,
            index=index,
            docstore=InMemoryDocstore(documents),
            index_to_docstore_id={i: r.id for i, r in enumerate(subset)},
        )
    return FaissRetriever(stores, records)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build local SmartDesk FAISS indexes")
    parser.add_argument("command", choices=["build"])
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--index-dir", type=Path, default=INDEX_DIR)
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Local model directory or model name")
    parser.add_argument("--allow-download", action="store_true", help="Allow downloading model weights")
    args = parser.parse_args()
    build_indexes(args.data_dir, args.index_dir, model_name=args.model, allow_download=args.allow_download)
    print(f"Built IT and HR indexes in {args.index_dir}")


if __name__ == "__main__":
    main()
