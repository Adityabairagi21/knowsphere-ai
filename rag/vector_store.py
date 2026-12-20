"""Persistent ChromaDB storage.

A chunk can have several vectors (see Embedder.windows). They share a chunk_id,
and search returns each chunk once, with the score of its best vector.
"""
import re
import threading
from pathlib import Path

import chromadb
import numpy as np
from chromadb.config import Settings

from .types import Chunk

_stores = {}
_lock = threading.Lock()
BATCH = 500


def get_store(config):
    key = (config.chroma_dir, config.embedding_model)
    with _lock:
        if key not in _stores:
            _stores[key] = VectorStore(config.chroma_dir, config.embedding_model)
        return _stores[key]


class VectorStore:
    def __init__(self, directory, embedding_model):
        Path(directory).mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(str(directory), Settings(anonymized_telemetry=False))
        # One collection per embedding model: vectors of different models cannot be compared.
        name = "chunks-" + re.sub(r"[^a-z0-9]+", "-", embedding_model.lower().split("/")[-1]).strip("-")
        self.collection = self.client.get_or_create_collection(
            name[:60].rstrip("-"), metadata={"hnsw:space": "cosine"}, embedding_function=None)
        self.write_lock = threading.Lock()
        self.version = 0  # changes on every write, so caches know when to rebuild

    def replace_document(self, owner_id, document_id, chunks, positions, vectors):
        """Store a document. Anything stored for it before is removed first.

        positions[i] is the place in `chunks` that vectors[i] belongs to.
        """
        ids, metadatas, texts, parts = [], [], [], {}
        for position in positions:
            chunk, part = chunks[position], parts.get(position, 0)
            parts[position] = part + 1
            ids.append(f"{chunk.id}:{part}")
            texts.append(chunk.text)
            metadatas.append({
                "owner_id": str(owner_id), "document_id": chunk.document_id, "chunk_id": chunk.id,
                "chunk_index": chunk.index, "part": part, "page_number": chunk.page or 0,
                "section": chunk.section, "filename": chunk.filename, "file_type": chunk.file_type,
                "upload_timestamp": chunk.uploaded_at, "tokens": chunk.tokens,
            })
        with self.write_lock:
            self._delete(document_id)
            for start in range(0, len(ids), BATCH):
                part = slice(start, start + BATCH)
                self.collection.upsert(ids=ids[part], documents=texts[part], metadatas=metadatas[part],
                                       embeddings=np.asarray(vectors[part]))
            self.version += 1

    def delete_document(self, document_id):
        with self.write_lock:
            self._delete(document_id)
            self.version += 1

    def _delete(self, document_id):
        self.collection.delete(where={"document_id": str(document_id)})

    @staticmethod
    def _where(owner_id, document_ids, *extra):
        rules = [{"owner_id": str(owner_id)}, *extra]
        if document_ids is not None:
            rules.append({"document_id": {"$in": [str(d) for d in document_ids]}})
        return rules[0] if len(rules) == 1 else {"$and": rules}

    def search(self, vector, owner_id, limit, document_ids=None):
        """Return [(chunk, cosine similarity)], best first, for one owner only."""
        if document_ids is not None and not document_ids:
            return []
        found = self.collection.query(query_embeddings=[np.asarray(vector)], n_results=limit,
                                      where=self._where(owner_id, document_ids),
                                      include=["documents", "metadatas", "distances"])
        best = {}
        for text, meta, distance in zip(found["documents"][0], found["metadatas"][0], found["distances"][0]):
            if meta["chunk_id"] not in best:
                best[meta["chunk_id"]] = (_to_chunk(text, meta), 1.0 - float(distance))
        return list(best.values())

    def chunks(self, owner_id, document_ids=None):
        """Every chunk of an owner, for the keyword search."""
        if document_ids is not None and not document_ids:
            return []
        found = self.collection.get(where=self._where(owner_id, document_ids, {"part": 0}),
                                    include=["documents", "metadatas"])
        return [_to_chunk(text, meta) for text, meta in zip(found["documents"], found["metadatas"])]

    def vectors(self, chunk_ids):
        """Return {chunk_id: array of its vectors}."""
        if not chunk_ids:
            return {}
        found = self.collection.get(where={"chunk_id": {"$in": list(chunk_ids)}},
                                    include=["embeddings", "metadatas"])
        grouped = {}
        for vector, meta in zip(found["embeddings"], found["metadatas"]):
            grouped.setdefault(meta["chunk_id"], []).append(vector)
        return {key: np.asarray(value) for key, value in grouped.items()}

    def count_chunks(self, document_id):
        where = {"$and": [{"document_id": str(document_id)}, {"part": 0}]}
        return len(self.collection.get(where=where, include=[])["ids"])


def _to_chunk(text, meta):
    return Chunk(document_id=meta["document_id"], index=meta["chunk_index"], text=text,
                 page=meta["page_number"] or None, section=meta["section"], filename=meta["filename"],
                 file_type=meta["file_type"], uploaded_at=meta["upload_timestamp"], tokens=meta["tokens"])
