"""
A última lista numerada que o Zane mostrou em cada conversa ("achei 2: …"), para
a pessoa responder "o 2" ou pedir "move o 1". `acao` diz o que falta fazer com o
item escolhido; None é só uma busca. Fica no banco local e vale 10 minutos.
"""
import json
import time

from app.database import get_connection

VALIDADE_S = 600


def _agora() -> float:
    return time.time()


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pc_listas (
                conversation_id TEXT PRIMARY KEY,
                acao TEXT,
                itens TEXT NOT NULL,    -- JSON
                extra TEXT NOT NULL,    -- JSON
                criada_em REAL NOT NULL
            )
        """)
        conn.commit()


def guardar(conversation_id: str, acao: str | None, itens: list[str], extra: dict | None = None) -> None:
    init_table()
    with get_connection() as conn:
        conn.execute("DELETE FROM pc_listas WHERE criada_em < ?", (_agora() - VALIDADE_S,))
        conn.execute("INSERT OR REPLACE INTO pc_listas VALUES (?, ?, ?, ?, ?)",
                     (conversation_id, acao, json.dumps(itens), json.dumps(extra or {}), _agora()))
        conn.commit()


def ultima(conversation_id: str) -> dict | None:
    init_table()
    with get_connection() as conn:
        linha = conn.execute("SELECT * FROM pc_listas WHERE conversation_id = ? AND criada_em >= ?",
                             (conversation_id, _agora() - VALIDADE_S)).fetchone()
    return linha and {"acao": linha["acao"], "itens": json.loads(linha["itens"]), "extra": json.loads(linha["extra"])}


def esquecer(conversation_id: str) -> None:
    init_table()
    with get_connection() as conn:
        conn.execute("DELETE FROM pc_listas WHERE conversation_id = ?", (conversation_id,))
        conn.commit()
