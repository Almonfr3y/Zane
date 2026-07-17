"""
Memória de conhecimento do Zane.

Responde a: "Zane tem banco de dados próprio?" -> Sim. Este módulo guarda
conhecimento em formato de texto livre, indexado por similaridade
(ChromaDB), 100% local no seu servidor. É aqui que o Zane "aprende" e
consulta o que já sabe antes de decidir se precisa recorrer a uma IA externa.
"""
import os
import chromadb

MEMORY_PATH = os.getenv("ZANE_MEMORY_PATH", "./data/memory")

_client = None
_collection = None


def get_collection():
    global _client, _collection
    if _collection is None:
        os.makedirs(MEMORY_PATH, exist_ok=True)
        _client = chromadb.PersistentClient(path=MEMORY_PATH)
        _collection = _client.get_or_create_collection(name="zane_knowledge")
    return _collection


def remember(text: str, metadata: dict = None, doc_id: str = None):
    """Guarda um pedaço de conhecimento na memória do Zane."""
    collection = get_collection()
    doc_id = doc_id or f"mem_{collection.count()}"
    collection.add(
        documents=[text],
        metadatas=[metadata or {}],
        ids=[doc_id],
    )
    return doc_id


def recall(query: str, n_results: int = 3) -> list[dict]:
    """Busca conhecimento relevante já armazenado, pelo significado do texto."""
    collection = get_collection()
    if collection.count() == 0:
        return []
    n_results = min(n_results, collection.count())
    results = collection.query(query_texts=[query], n_results=n_results)
    memories = []
    for doc_id, doc, meta, dist in zip(
        results.get("ids", [[]])[0],
        results.get("documents", [[]])[0],
        results.get("metadatas", [[]])[0],
        results.get("distances", [[]])[0],
    ):
        memories.append({"id": doc_id, "text": doc, "metadata": meta, "distance": dist})
    return memories


def adjust_trust(doc_id: str, rating: int, forget_after_negatives: int = 3) -> dict:
    """
    Ajusta a confiança de uma memória específica com base em feedback.
    Memórias com feedback negativo repetido são esquecidas automaticamente
    (deletadas da base) - é assim que o Zane "desaprende" o que estava errado.
    """
    collection = get_collection()
    existing = collection.get(ids=[doc_id])
    if not existing or not existing.get("ids"):
        return {"status": "not_found"}

    meta = dict(existing["metadatas"][0] or {})
    positives = int(meta.get("positive_count", 0))
    negatives = int(meta.get("negative_count", 0))

    if rating > 0:
        positives += 1
    elif rating < 0:
        negatives += 1

    if negatives >= forget_after_negatives:
        collection.delete(ids=[doc_id])
        return {"status": "forgotten", "id": doc_id, "negatives": negatives}

    meta["positive_count"] = positives
    meta["negative_count"] = negatives
    collection.update(ids=[doc_id], metadatas=[meta])
    return {"status": "updated", "id": doc_id, "positives": positives, "negatives": negatives}
