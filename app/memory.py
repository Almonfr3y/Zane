"""
Memória de conhecimento do Zane.

Responde a: "Zane tem banco de dados próprio?" -> Sim. Este módulo guarda
conhecimento em formato de texto livre, indexado por similaridade
(ChromaDB), 100% local no seu servidor. É aqui que o Zane "aprende" e
consulta o que já sabe antes de decidir se precisa recorrer a uma IA externa.

Como a busca funciona:
- O que é indexado é a PERGUNTA que gerou cada conhecimento; a resposta fica
  nos metadados. Assim uma pergunta nova é comparada com perguntas antigas
  (parecidas entre si), e não com respostas (textos de outra natureza).
- Os embeddings vêm de um modelo multilíngue
  (paraphrase-multilingual-MiniLM-L12-v2, via fastembed/ONNX), que entende
  português. A distância usada é a de cosseno (0 = idêntico, 2 = oposto).
"""
import os
import threading
import uuid

import chromadb
from chromadb import Documents, EmbeddingFunction, Embeddings

from app import modelo_memoria

MEMORY_PATH = os.getenv("ZANE_MEMORY_PATH", "./data/memory")

COLECAO = "zane_conhecimento"
# Coleção da versão anterior (modelo só em inglês, indexando a resposta).
# É migrada automaticamente para COLECAO no primeiro uso e mantida intacta.
COLECAO_ANTIGA = "zane_knowledge"

_client = None
_collection = None
_trava_colecao = threading.RLock()
# Os testes trocam por uma função determinística, sem baixar o modelo.
_embedding_function = None


def pasta_modelos() -> str:
    """
    Onde o modelo de embeddings (~240 MB) fica guardado: ZANE_MODELOS_PATH, se
    definida, ou modelos/ ao lado da pasta da memória (dentro dos dados do
    usuário). Ele é baixado uma única vez, em segundo plano (modelo_memoria);
    até ficar pronto, o Zane segue sem memória.
    """
    definida = os.getenv("ZANE_MODELOS_PATH", "").strip()
    if definida:
        return definida
    return os.path.join(os.path.dirname(os.path.abspath(MEMORY_PATH)), "modelos")


class EmbeddingMultilingue(EmbeddingFunction[Documents]):
    """Embeddings multilíngues via fastembed (ONNX, sem PyTorch)."""

    def __init__(self, pasta: str = None):
        self._pasta = pasta

    def __call__(self, input: Documents) -> Embeddings:
        modelo = modelo_memoria.obter(self._pasta or pasta_modelos())
        return [vetor.tolist() for vetor in modelo.embed(list(input))]

    @staticmethod
    def name() -> str:
        return "zane_multilingual_minilm"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "EmbeddingMultilingue":
        return EmbeddingMultilingue()


def _funcao_embedding():
    return _embedding_function or EmbeddingMultilingue()


def get_collection():
    global _client, _collection
    with _trava_colecao:
        if _collection is None:
            os.makedirs(MEMORY_PATH, exist_ok=True)
            _client = chromadb.PersistentClient(path=MEMORY_PATH)
            colecao = _client.get_or_create_collection(
                name=COLECAO,
                embedding_function=_funcao_embedding(),
                metadata={"hnsw:space": "cosine"},
            )
            # Só vale depois de migrar: se o modelo ainda não está pronto, a
            # migração falha aqui e é refeita na próxima vez.
            _migrar_colecao_antiga(_client, colecao)
            _collection = colecao
        return _collection


def _migrar_colecao_antiga(client, nova) -> int:
    """
    Copia as memórias da versão anterior para a coleção nova, reindexando
    cada uma pela pergunta que a gerou (guardada em metadata["pergunta"]).
    Memórias sem pergunta registrada são indexadas pelo próprio texto.
    A coleção antiga não é apagada. Retorna quantas memórias foram copiadas.
    """
    if nova.count() > 0:
        return 0
    if COLECAO_ANTIGA not in [c.name for c in client.list_collections()]:
        return 0
    antiga = client.get_collection(COLECAO_ANTIGA)
    dados = antiga.get(include=["documents", "metadatas"])
    if not dados["ids"]:
        return 0
    documentos, metadados = [], []
    for texto, meta in zip(dados["documents"], dados["metadatas"]):
        meta = dict(meta or {})
        meta["resposta"] = texto
        documentos.append(meta.get("pergunta") or texto)
        metadados.append(meta)
    nova.add(ids=dados["ids"], documents=documentos, metadatas=metadados)
    return len(dados["ids"])


def remember(text: str, metadata: dict = None, doc_id: str = None, pergunta: str = None):
    """
    Guarda um conhecimento na memória do Zane.

    text: o conhecimento em si (a resposta que será devolvida depois).
    pergunta: a pergunta que levou a esse conhecimento. Quando informada, é
        ela que é indexada; sem ela, o próprio texto é indexado.
    """
    collection = get_collection()
    doc_id = doc_id or f"mem_{uuid.uuid4().hex}"
    meta = dict(metadata or {})
    meta["resposta"] = text
    if pergunta:
        meta["pergunta"] = pergunta
    collection.add(documents=[pergunta or text], metadatas=[meta], ids=[doc_id])
    return doc_id


def recall(query: str, n_results: int = 3) -> list[dict]:
    """
    Busca conhecimento já armazenado, pelo significado do texto.
    Cada item traz "text" (o conhecimento), "pergunta" (o que foi indexado,
    se houver) e "distance" (distância de cosseno: quanto menor, mais parecido).
    """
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
        meta = meta or {}
        memories.append({
            "id": doc_id,
            "text": meta.get("resposta", doc),
            "pergunta": meta.get("pergunta"),
            "metadata": meta,
            "distance": dist,
        })
    return memories


def ids_da_pergunta(pergunta: str, origem: str = None) -> list[str]:
    """Ids das memórias guardadas para exatamente esta pergunta (e origem, se informada)."""
    filtro = {"pergunta": pergunta}
    if origem:
        filtro = {"$and": [{"pergunta": pergunta}, {"origem": origem}]}
    return list(get_collection().get(where=filtro).get("ids") or [])


def metadados(doc_id: str) -> dict | None:
    """Metadados de uma memória (ex.: "origem"), ou None se ela não existe."""
    existente = get_collection().get(ids=[doc_id])
    if not existente or not existente.get("ids"):
        return None
    return dict(existente["metadatas"][0] or {})


def esquecer(doc_id: str) -> bool:
    """Apaga uma memória na hora. Devolve False se ela já não existia."""
    collection = get_collection()
    existente = collection.get(ids=[doc_id])
    if not existente or not existente.get("ids"):
        return False
    collection.delete(ids=[doc_id])
    return True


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
