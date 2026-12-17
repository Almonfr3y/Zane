"""
Roteamento de intenção mais inteligente (fallback sobre a regex).

As expressões regulares (SET_PATTERN/GET_PATTERN no orquestrador) cobrem
bem comandos de configuração ditos de forma direta ("configure X para
Y"), mas falham com variações naturais de fala ("pode trocar o nome para
Jarvis?", "desativa a pesquisa web por favor"). Esta camada serve de
FALLBACK: só é chamada quando a regex não reconheceu nada, usa uma
chamada (cacheada, para não pesar no custo a cada repetição) à IA externa
para classificar a intenção, e só age se a chave identificada for uma
configuração de fato existente - senão, segue o fluxo normal
(memória/IA externa), sem arriscar uma ação errada.

Desativável via configuração ('roteamento_inteligente_ativo': 'false'),
para quem preferir não pagar o custo extra de classificação.
"""
import json
import hashlib
from datetime import datetime, timedelta
from app.database import get_connection
from app import config, i18n, motor_ia
from app.relogio import agora_utc

# Configurações que o roteador nunca pode mudar: o motor e o endereço do
# servidor "local" decidem se as conversas saem do PC, e o aceite de
# privacidade libera os e-mails para o Claude. Isso só pode vir de uma
# escolha explícita do usuário.
CHAVES_PROTEGIDAS = {"motor_ia", "openai_url", "privacidade_claude_aceita"}


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS intent_cache (
                hash TEXT PRIMARY KEY,
                resultado TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()


def _hash(texto: str) -> str:
    return hashlib.sha256(texto.strip().lower().encode("utf-8")).hexdigest()


def _ttl_minutos() -> int:
    # Reaproveita o mesmo TTL do cache de respostas - mesma lógica de
    # "por quanto tempo vale a pena confiar numa classificação repetida".
    return int(config.get_setting("cache_ttl_minutos", "60"))


def _get_cache(texto: str) -> dict | None:
    ttl = _ttl_minutos()
    if ttl <= 0:
        return None  # cache desativado

    init_table()
    chave_hash = _hash(texto)
    with get_connection() as conn:
        row = conn.execute(
            "SELECT resultado, created_at FROM intent_cache WHERE hash = ?", (chave_hash,)
        ).fetchone()
    if not row:
        return None

    criado_em = datetime.fromisoformat(row["created_at"])
    if agora_utc() - criado_em > timedelta(minutes=ttl):
        return None
    try:
        return json.loads(row["resultado"])
    except (json.JSONDecodeError, TypeError):
        return None


def _set_cache(texto: str, resultado: dict):
    if _ttl_minutos() <= 0:
        return  # cache desativado, não guarda nada

    init_table()
    chave_hash = _hash(texto)
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO intent_cache (hash, resultado, created_at) VALUES (?, ?, ?)
            ON CONFLICT(hash) DO UPDATE SET resultado = excluded.resultado, created_at = excluded.created_at
            """,
            (chave_hash, json.dumps(resultado, ensure_ascii=False), agora_utc().isoformat()),
        )
        conn.commit()


def classificar_intencao(texto: str) -> dict:
    """
    Classifica se a mensagem é um comando de configuração disfarçado de
    frase natural. Retorna sempre um dict (nunca lança exceção) - em caso
    de qualquer falha, classifica como 'pergunta', o caminho mais seguro
    (segue o fluxo normal em vez de arriscar uma ação de configuração
    incorreta).

    Retorno: {"intencao": "config_set"|"config_get"|"pergunta",
              "chave": str|None, "valor": str|None}
    """
    cache = _get_cache(texto)
    if cache is not None:
        return cache

    chaves_validas = sorted(k for k in config.DEFAULT_SETTINGS if k not in CHAVES_PROTEGIDAS)
    prompt = i18n.t("intent_classifier_prompt", mensagem=texto, chaves=", ".join(chaves_validas))

    resultado = {"intencao": "pergunta", "chave": None, "valor": None}
    try:
        resposta_bruta = motor_ia.perguntar(
            prompt, system=i18n.t("intent_classifier_system_prompt")
        )
        bruto = json.loads(resposta_bruta)
        intencao = bruto.get("intencao")
        chave_apontada = bruto.get("chave")
        if intencao in ("config_set", "config_get") and chave_apontada in chaves_validas:
            resultado = {
                "intencao": intencao,
                "chave": chave_apontada,
                "valor": bruto.get("valor"),
            }
    except Exception:
        # Rede fora do ar, JSON inválido, etc. - cai no padrão seguro
        # ('pergunta'), sem registrar erro de diagnóstico aqui porque o
        # fluxo normal (orquestrador) já vai tentar a IA externa de
        # qualquer forma e registrar lá se for o caso.
        pass

    _set_cache(texto, resultado)
    return resultado
