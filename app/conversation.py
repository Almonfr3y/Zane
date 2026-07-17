"""
Memória de curto prazo (contexto da conversa atual).

Diferente da memória de longo prazo (busca por similaridade, entre
QUALQUER interação já tida) e do cache (correspondência exata, sem
noção de conversa), esta camada guarda as ÚLTIMAS mensagens de UMA
conversa específica - é o que faz "e sobre isso, o que você acha?" fazer
sentido para o Zane, em vez de cada comando ser tratado como se fosse a
primeira vez que ele vê a pessoa.

Cada conversa é identificada por um conversation_id (enviado pelo
cliente, ou gerado automaticamente pelo Zane se nenhum vier). O histórico
usado como contexto é limitado a um número configurável de mensagens
(`memoria_curto_prazo_qtd_mensagens`, 0 = desativado) - o prompt enviado
à IA externa não cresce sem limite, mesmo numa conversa muito longa.
"""
import uuid
from datetime import datetime
from app.database import get_connection
from app import config


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversation_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,        -- 'usuario' | 'zane'
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_conversation_history_conv ON conversation_history(conversation_id)"
        )
        conn.commit()


def novo_conversation_id() -> str:
    return uuid.uuid4().hex[:16]


def _limite_mensagens() -> int:
    return int(config.get_setting("memoria_curto_prazo_qtd_mensagens", "6"))


def adicionar_mensagem(conversation_id: str, role: str, content: str):
    if not conversation_id or not content:
        return
    init_table()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO conversation_history (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (conversation_id, role, content, datetime.utcnow().isoformat()),
        )
        conn.commit()
    _podar_historico_antigo(conversation_id)


def _podar_historico_antigo(conversation_id: str, manter_no_maximo: int = 200):
    """Evita que uma conversa muito longa cresça sem limite no banco - mantém só as últimas N linhas."""
    with get_connection() as conn:
        conn.execute(
            """
            DELETE FROM conversation_history
            WHERE conversation_id = ? AND id NOT IN (
                SELECT id FROM conversation_history WHERE conversation_id = ?
                ORDER BY id DESC LIMIT ?
            )
            """,
            (conversation_id, conversation_id, manter_no_maximo),
        )
        conn.commit()


def obter_historico_recente(conversation_id: str) -> list[dict]:
    """Últimas mensagens da conversa, em ordem cronológica (mais antiga primeiro)."""
    limite = _limite_mensagens()
    if not conversation_id or limite <= 0:
        return []
    init_table()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT role, content FROM conversation_history WHERE conversation_id = ? "
            "ORDER BY id DESC LIMIT ?",
            (conversation_id, limite),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def montar_contexto(conversation_id: str) -> str:
    """Formata o histórico recente como texto, para incluir no prompt da IA externa."""
    historico = obter_historico_recente(conversation_id)
    if not historico:
        return ""
    linhas = [f"{'Usuário' if m['role'] == 'usuario' else 'Zane'}: {m['content']}" for m in historico]
    return "\n".join(linhas)


def limpar_conversa(conversation_id: str) -> int:
    """Remove todo o histórico de uma conversa específica (ex: botão 'Nova conversa')."""
    init_table()
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM conversation_history WHERE conversation_id = ?", (conversation_id,)
        )
        conn.commit()
        return cursor.rowcount
