"""
Configurações do Zane.

Atende ao requisito: "Zane deve poder alterar as próprias configurações
diretamente por comando de voz". Qualquer configuração lida ou escrita aqui
fica no banco local (SQLite) - nenhuma chamada externa é necessária para
ler ou alterar settings.
"""
from datetime import datetime
from app.database import get_connection

# Configurações padrão do Zane. Adicione novas chaves aqui conforme o
# projeto evoluir (ex: volume_voz, idioma, modo_economia, etc).
DEFAULT_SETTINGS = {
    "nome": "Zane",
    "idioma": "pt-BR",
    "modo_resposta": "voz_e_texto",   # voz_e_texto | apenas_texto | apenas_voz
    "usar_ia_externa": "true",        # permite desligar a delegação externa
    "limite_confianca_local": "0.6",  # reservado para decisões futuras de delegação
    "limiar_memoria": "0.4",          # distância máxima p/ aceitar resposta de memória (ajustado por feedback)
    "autocritica_ativa": "true",      # se "true", revisa a resposta da IA externa antes de entregar
    "memoria_contexto_qtd": "3",      # qtd de memórias enviadas como contexto p/ IA externa (ajustado por estratégia)
    "pesquisa_web_ativa": "false",    # se "true", usa busca na web + síntese de fontes em vez de só a IA externa
    "limite_chamadas_externas_dia": "0",  # 0 = sem limite; protege o CLIENTE contra custo descontrolado de API
    "cache_ttl_minutos": "60",        # cache de respostas exatas repetidas (0 = desativado)
    "memoria_curto_prazo_qtd_mensagens": "6",  # mensagens recentes da conversa atual incluídas como contexto (0 = desativado)
    "roteamento_inteligente_ativo": "true",  # classifica via IA (cacheado) comandos de config que a regex não reconheceu
}


def ensure_defaults():
    """Garante que toda configuração padrão exista no banco."""
    with get_connection() as conn:
        for key, value in DEFAULT_SETTINGS.items():
            row = conn.execute("SELECT 1 FROM settings WHERE key = ?", (key,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (key, value, datetime.utcnow().isoformat()),
                )
        conn.commit()


def get_setting(key: str, default: str = None) -> str:
    with get_connection() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def get_all_settings() -> dict:
    with get_connection() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}


def set_setting(key: str, value: str) -> dict:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, str(value), datetime.utcnow().isoformat()),
        )
        conn.commit()
    return {"key": key, "value": value}
