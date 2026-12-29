"""
Banco de dados estruturado do Zane.
Roda 100% no seu servidor (SQLite local) - guarda configurações,
histórico de comandos e logs de decisão (local vs IA externa).
"""
import json
import sqlite3
import os
from contextlib import contextmanager
from datetime import timedelta
from app.relogio import agora_utc

DB_PATH = os.getenv("ZANE_DB_PATH", "./data/zane.db")

# Tempo (ms) que uma conexão espera por um lock antes de desistir, em vez
# de falhar imediatamente com "database is locked" - suaviza picos de
# concorrência sem precisar trocar de banco de dados.
BUSY_TIMEOUT_MS = int(os.getenv("ZANE_SQLITE_BUSY_TIMEOUT_MS", "5000"))


def init_db():
    """Cria as tabelas do Zane se ainda não existirem."""
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS command_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                input_text TEXT NOT NULL,
                route TEXT NOT NULL,           -- 'local' ou 'external'
                source TEXT,                   -- 'config_set' | 'config_get' | 'memory_hit' | 'external' | 'no_route'
                memory_id TEXT,                -- id da memória usada/criada, quando aplicável
                response_text TEXT,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                command_log_id INTEGER NOT NULL,
                rating INTEGER NOT NULL,       -- 1 (bom), -1 (ruim), 0 (neutro)
                created_at TEXT NOT NULL,
                FOREIGN KEY (command_log_id) REFERENCES command_log(id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS strategy_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                parametro TEXT NOT NULL,
                valor_anterior TEXT,
                valor_novo TEXT,
                motivo TEXT,
                created_at TEXT NOT NULL
            )
        """)
        _migrar_command_log(conn)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS error_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                endpoint TEXT,
                tipo TEXT,
                mensagem TEXT,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()


# Colunas acrescentadas depois da criação da tabela (instalações antigas
# ganham as colunas no próximo boot).
COLUNAS_NOVAS_COMMAND_LOG = {
    "usou_historico": "INTEGER NOT NULL DEFAULT 0",  # o turno mandou o histórico da conversa ao modelo
    "modelo": "TEXT",                                 # modelo local que respondeu (para o fine-tuning)
    "memoria_pendente": "INTEGER NOT NULL DEFAULT 0",  # a resposta entra na memória quando ela ficar disponível
    "fonte": "TEXT",                                  # JSON {titulo, url, tipo} da Wikipédia usada na resposta
}


def adicionar_colunas(conn, tabela: str, colunas: dict[str, str]) -> None:
    """Põe as colunas que faltam numa tabela que já existia.

    Na primeira abertura depois de atualizar, o painel pede várias coisas de uma
    vez e duas requisições chegam aqui juntas: a que perde encontra a coluna já criada.
    """
    existentes = {linha[1] for linha in conn.execute(f"PRAGMA table_info({tabela})").fetchall()}
    for coluna, definicao in colunas.items():
        if coluna in existentes:
            continue
        try:
            conn.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {definicao}")
        except sqlite3.OperationalError as e:
            if "duplicate column name" not in str(e):
                raise


def _migrar_command_log(conn):
    adicionar_colunas(conn, "command_log", COLUNAS_NOVAS_COMMAND_LOG)


@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # WAL permite leituras concorrentes enquanto uma escrita está em
    # andamento (em vez de bloquear tudo, como o modo padrão do SQLite).
    # Fica gravado no próprio arquivo do banco - "set it and forget it".
    conn.execute("PRAGMA journal_mode=WAL")
    # Se o banco estiver momentaneamente ocupado, espera até este tempo em
    # vez de falhar na hora com "database is locked".
    conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    # NORMAL é o ponto de equilíbrio recomendado pela própria documentação
    # do SQLite quando se usa WAL - mais rápido que FULL, sem abrir mão de
    # durabilidade nas escritas já confirmadas.
    conn.execute("PRAGMA synchronous=NORMAL")
    try:
        yield conn
    finally:
        conn.close()


def log_command(input_text: str, route: str, response_text: str = "", source: str = "", memory_id: str = None,
                usou_historico: bool = False, modelo: str = None, memoria_pendente: bool = False,
                fonte: dict | None = None) -> int:
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO command_log (input_text, route, source, memory_id, response_text, created_at,
                                     usou_historico, modelo, memoria_pendente, fonte)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (input_text, route, source, memory_id, response_text, agora_utc().isoformat(),
             1 if usou_historico else 0, modelo, 1 if memoria_pendente else 0,
             json.dumps(fonte, ensure_ascii=False) if fonte else None),
        )
        conn.commit()
        return cursor.lastrowid


def set_command_memory_id(command_log_id: int, memory_id: str | None):
    with get_connection() as conn:
        conn.execute("UPDATE command_log SET memory_id = ?, memoria_pendente = 0 WHERE id = ?",
                     (memory_id, command_log_id))
        conn.commit()


def marcar_memoria_pendente(command_log_id: int):
    with get_connection() as conn:
        conn.execute("UPDATE command_log SET memoria_pendente = 1 WHERE id = ?", (command_log_id,))
        conn.commit()


def ids_com_memoria_pendente() -> list[int]:
    with get_connection() as conn:
        return [r["id"] for r in conn.execute("SELECT id FROM command_log WHERE memoria_pendente = 1 ORDER BY id")]


def log_feedback(command_log_id: int, rating: int):
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO feedback (command_log_id, rating, created_at) VALUES (?, ?, ?)",
            (command_log_id, rating, agora_utc().isoformat()),
        )
        conn.commit()


def get_command_log(command_log_id: int):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM command_log WHERE id = ?", (command_log_id,)
        ).fetchone()
        return dict(row) if row else None


def get_recent_feedback_for_source(source: str, limit: int = 20) -> list[int]:
    """Retorna as últimas avaliações (ratings) de comandos de uma determinada origem."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT f.rating FROM feedback f
            JOIN command_log c ON c.id = f.command_log_id
            WHERE c.source = ?
            ORDER BY f.id DESC
            LIMIT ?
            """,
            (source, limit),
        ).fetchall()
        return [r["rating"] for r in rows]


def log_strategy_change(parametro: str, valor_anterior: str, valor_novo: str, motivo: str) -> int:
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO strategy_log (parametro, valor_anterior, valor_novo, motivo, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (parametro, valor_anterior, valor_novo, motivo, agora_utc().isoformat()),
        )
        conn.commit()
        return cursor.lastrowid


def get_strategy_log(limit: int = 20) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM strategy_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def contar_chamadas_externas_hoje() -> int:
    """
    Conta quantas vezes o Zane já recorreu à IA externa hoje (UTC).
    Usado para aplicar um limite diário de custo, protegendo o cliente
    contra um bug, loop ou uso indevido que dispare a conta dele.
    """
    hoje = agora_utc().date().isoformat()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) as total FROM command_log WHERE source = 'external' AND date(created_at) = ?",
            (hoje,),
        ).fetchone()
        return row["total"] if row else 0


def log_error(endpoint: str, tipo: str, mensagem: str):
    """Registra um erro (tratado ou não) para diagnóstico - observabilidade básica."""
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO error_log (endpoint, tipo, mensagem, created_at) VALUES (?, ?, ?, ?)",
            (endpoint, tipo, (mensagem or "")[:2000], agora_utc().isoformat()),
        )
        conn.commit()


def contar_erros_24h() -> int:
    limite = (agora_utc() - timedelta(hours=24)).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) as total FROM error_log WHERE created_at >= ?", (limite,)
        ).fetchone()
        return row["total"] if row else 0


def get_recent_errors(limit: int = 20) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM error_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
