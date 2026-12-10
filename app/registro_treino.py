"""
Registro das decisões de ferramenta do modelo local, para um futuro
fine-tuning. Guarda só o pedido da pessoa, o histórico curto enviado ao
modelo e a chamada de ferramenta feita; nunca conteúdo de e-mail.
"""
import json

from app import config, relogio
from app.database import get_connection


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS registro_treino (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                criado_em TEXT NOT NULL,
                modelo TEXT,
                texto_usuario TEXT NOT NULL,
                historico TEXT,
                ferramenta TEXT NOT NULL,
                argumentos TEXT NOT NULL DEFAULT '{}',  -- JSON
                valido INTEGER NOT NULL,
                motivo_invalido TEXT,
                desfecho TEXT NOT NULL  -- pendente|confirmado|cancelado|expirado|substituido|falhou|invalido|executado
            )
        """)
        conn.commit()


def registrar(texto_usuario: str, historico: str, ferramenta: str, argumentos: dict,
              valido: bool, motivo_invalido: str | None, desfecho: str) -> int:
    init_table()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO registro_treino (criado_em, modelo, texto_usuario, historico, ferramenta, "
            "argumentos, valido, motivo_invalido, desfecho) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (relogio.agora_utc().isoformat(), config.get_setting("modelo_ollama"), texto_usuario, historico,
             ferramenta, json.dumps(argumentos, ensure_ascii=False, default=str), 1 if valido else 0,
             motivo_invalido, desfecho),
        )
        conn.commit()
        return cur.lastrowid


def atualizar_desfecho(registro_id: int, desfecho: str) -> None:
    init_table()
    with get_connection() as conn:
        conn.execute("UPDATE registro_treino SET desfecho = ? WHERE id = ?", (desfecho, registro_id))
        conn.commit()
