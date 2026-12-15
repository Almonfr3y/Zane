"""
Cache de respostas repetidas.

Perguntas idênticas (depois de normalizadas) não precisam disparar de
novo toda a pesquisa web + chamada à IA externa + auto-crítica - é
desperdício de tempo e dinheiro repetir o mesmo trabalho. Este cache
guarda a resposta final por um tempo configurável (`cache_ttl_minutos`),
usando o texto normalizado como chave.

Diferente da memória vetorial (que busca por SIMILARIDADE semântica e
pode considerar perguntas parecidas, mas não idênticas), este cache é por
correspondência EXATA após normalização - mais barato e instantâneo para
o caso comum de alguém repetir literalmente a mesma pergunta pouco tempo
depois. As duas camadas se complementam: cache primeiro (grátis e exato),
memória depois (paga embedding, mas entende parecido), IA externa por
último (mais cara, só quando as outras duas não resolvem).
"""
import hashlib
import json
import re
import unicodedata
from datetime import datetime, timedelta
from app.database import get_connection
from app import config
from app.relogio import agora_utc


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS response_cache (
                hash TEXT PRIMARY KEY,
                pergunta_original TEXT NOT NULL,
                resposta TEXT NOT NULL,
                metadata TEXT,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()


def _normalizar(texto: str) -> str:
    """minúsculas, sem acento, sem pontuação, espaços colapsados - pra
    'Qual é a capital do Brasil?' e 'qual e a capital do brasil' caírem
    no mesmo hash."""
    texto = texto.strip().lower()
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    texto = re.sub(r"[^\w\s]", "", texto)
    texto = re.sub(r"\s+", " ", texto)
    return texto.strip()


def _hash(texto: str) -> str:
    return hashlib.sha256(_normalizar(texto).encode("utf-8")).hexdigest()


def _ttl_minutos() -> int:
    return int(config.get_setting("cache_ttl_minutos", "60"))


def get_cached(texto: str) -> dict | None:
    """Retorna {"resposta": ..., "metadata": {...}} se houver cache válido, senão None."""
    ttl = _ttl_minutos()
    if ttl <= 0:
        return None  # cache desativado

    init_table()
    chave = _hash(texto)
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM response_cache WHERE hash = ?", (chave,)).fetchone()
        if not row:
            return None

        criado_em = datetime.fromisoformat(row["created_at"])
        if agora_utc() - criado_em > timedelta(minutes=ttl):
            conn.execute("DELETE FROM response_cache WHERE hash = ?", (chave,))
            conn.commit()
            return None

        metadata = json.loads(row["metadata"]) if row["metadata"] else {}
        return {"resposta": row["resposta"], "metadata": metadata}


def set_cached(texto: str, resposta: str, metadata: dict = None):
    ttl = _ttl_minutos()
    if ttl <= 0:
        return  # cache desativado, não guarda nada

    init_table()
    chave = _hash(texto)
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO response_cache (hash, pergunta_original, resposta, metadata, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(hash) DO UPDATE SET
                resposta = excluded.resposta,
                metadata = excluded.metadata,
                created_at = excluded.created_at
            """,
            (chave, texto, resposta, json.dumps(metadata or {}, ensure_ascii=False), agora_utc().isoformat()),
        )
        conn.commit()


def remover(texto: str) -> bool:
    """Tira do cache a resposta desta pergunta (mesma normalização do get/set)."""
    init_table()
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM response_cache WHERE hash = ?", (_hash(texto),))
        conn.commit()
        return cursor.rowcount > 0


def limpar_cache_expirado() -> int:
    """Remove entradas vencidas (ou tudo, se o cache estiver desativado). Retorna quantas saíram."""
    ttl = _ttl_minutos()
    init_table()
    with get_connection() as conn:
        if ttl <= 0:
            cursor = conn.execute("DELETE FROM response_cache")
        else:
            limite = (agora_utc() - timedelta(minutes=ttl)).isoformat()
            cursor = conn.execute("DELETE FROM response_cache WHERE created_at < ?", (limite,))
        conn.commit()
        return cursor.rowcount


def estatisticas() -> dict:
    init_table()
    with get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) as c FROM response_cache").fetchone()["c"]
    return {"entradas_em_cache": total, "ttl_minutos": _ttl_minutos()}
