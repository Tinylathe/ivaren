"""Local vector store (LanceDB) for the nightly RAG index."""
from __future__ import annotations

import math
from pathlib import Path

TABLE = "chunks"


def chunk_text(text: str, size: int = 800, overlap: int = 100) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    step = size - overlap
    return [text[i:i + size] for i in range(0, max(1, len(text) - overlap), step)]


def _norm(v) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [float(x) / n for x in v]


class RagStore:
    def __init__(self, directory: Path) -> None:
        import lancedb
        directory.mkdir(parents=True, exist_ok=True)
        self.db = lancedb.connect(str(directory))

    def _table(self):
        listed = self.db.list_tables()
        names = getattr(listed, "tables", listed)
        return self.db.open_table(TABLE) if TABLE in list(names) else None

    def add(self, *, source: str, kind: str, title: str, item_hash: str, mtime: float,
            chunks: list[str], vectors: list[list[float]]) -> None:
        rows = [{"id": f"{item_hash}:{i}", "hash": item_hash, "source": source, "kind": kind, "title": title,
                 "text": c, "mtime": float(mtime), "vector": _norm(v)} for i, (c, v) in enumerate(zip(chunks, vectors))]
        if not rows:
            return
        tbl = self._table()
        if tbl is None:
            self.db.create_table(TABLE, data=rows)
        else:
            tbl.delete(f"hash = '{item_hash}'")
            tbl.add(rows)

    def search(self, vector: list[float], k: int = 5) -> list[dict]:
        tbl = self._table()
        if tbl is None:
            return []
        hits = tbl.search(_norm(vector)).limit(k).to_list()
        return [{key: h[key] for key in ("title", "text", "source", "kind")} | {"distance": h.get("_distance")}
                for h in hits]

    def stats(self) -> dict:
        tbl = self._table()
        if tbl is None:
            return {"chunks": 0, "items": 0, "by_kind": {}}
        data = tbl.to_arrow().select(["hash", "kind"]).to_pylist()
        items = {r["hash"]: r["kind"] for r in data}
        by_kind: dict[str, int] = {}
        for kind in items.values():
            by_kind[kind] = by_kind.get(kind, 0) + 1
        return {"chunks": len(data), "items": len(items), "by_kind": by_kind}


NO_COUNTS = {"chunks": 0, "items": 0, "by_kind": {}}


def _changed_at(directory: Path) -> int:
    """LanceDB adds a file here with every change."""
    versions = directory / f"{TABLE}.lance" / "_versions"
    try:
        return versions.stat().st_mtime_ns
    except OSError:
        return 0


def rag_counts(directory: Path) -> dict:
    """What is in the index, for the window. LanceDB takes 90 MB and over a second to load, so another process
    counts, once after each change, and leaves the result in a small file. Slow the first time: call in a thread."""
    import json
    import subprocess
    import sys
    at, file = _changed_at(directory), directory.with_name("rag_counts.json")
    if not at:
        return NO_COUNTS

    def read() -> dict | None:
        try:
            saved = json.loads(file.read_text(encoding="utf-8"))
            return saved["counts"] if saved["at"] == at else None
        except (OSError, ValueError, KeyError, TypeError):
            return None
    counts = read()
    if counts is None:
        subprocess.run([sys.executable, "-m", "ivaren.memory.rag", str(directory), str(file)], timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        counts = read()
    return counts or NO_COUNTS


def _write_counts(directory: Path, file: Path) -> None:
    import json
    at = _changed_at(directory)
    file.write_text(json.dumps({"at": at, "counts": RagStore(directory).stats()}), encoding="utf-8")


def make_rag_search(directory: Path, embed_model: str, base: str = "http://127.0.0.1:11434"):
    """Synchronous search(query, k) for the memory_search tool. Returns [] if Ollama or the index is missing."""
    import json
    import urllib.request

    def search(query: str, k: int = 5) -> list[dict]:
        if not directory.exists():
            return []
        try:
            req = urllib.request.Request(f"{base}/api/embed", data=json.dumps(
                {"model": embed_model, "input": [query]}).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                vec = json.loads(r.read())["embeddings"][0]
        except Exception:
            return []
        return RagStore(directory).search(vec, k)
    return search


if __name__ == "__main__":
    import sys
    _write_counts(Path(sys.argv[1]), Path(sys.argv[2]))
