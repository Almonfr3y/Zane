"""
Auto-aprimoramento do Zane (camada 1: feedback + ajuste de confiança).

Como funciona:
  1. Toda resposta do Zane gera um registro em command_log (com um id).
  2. Você (ou um processo externo) avalia essa resposta com record_feedback().
  3. Se a resposta veio de uma memória (source='memory_hit'):
       - a memória específica usada ganha/perde "confiança"
       - memórias com feedback negativo repetido são esquecidas automaticamente
       - o limiar de similaridade exigido para usar memória (limiar_memoria)
         é recalculado com base na taxa de acerto recente
  4. Tudo isso roda local, no seu servidor - nenhuma chamada externa é feita
     para o Zane "aprender" com o próprio feedback.
"""
import json
import logging
import re
import threading
import unicodedata

from app import config, fonte_consulta, memory, response_cache, strategy
from app.database import (log_error, log_feedback, get_command_log, get_recent_feedback_for_source,
                          ids_com_memoria_pendente, marcar_memoria_pendente, set_command_memory_id)
from app.modelo_memoria import MemoriaPreparando

logger = logging.getLogger("zane.self_improvement")

# O painel manda os cliques de 👍/👎 sem esperar a resposta, e o FastAPI os
# atende em paralelo: sem esta trava, dois cliques seguidos liam o mesmo
# estado e criavam memórias duplicadas (visto no teste com o navegador).
_trava_aprovacao = threading.Lock()

MIN_AMOSTRAS_PARA_AJUSTE = 5
# Distância de cosseno com o modelo multilíngue (ver app/memory.py): perguntas
# equivalentes ficam abaixo de ~0.15; perguntas diferentes mas parecidas
# ("capital da França" x "capital da Alemanha") ficam acima de ~0.3.
LIMIAR_MIN = 0.10
LIMIAR_MAX = 0.30
PASSO_AJUSTE = 0.02


def record_feedback(command_log_id: int, rating: int) -> dict:
    """
    rating: 1 (bom), -1 (ruim), 0 (neutro)
    Registra o feedback e dispara o ajuste de confiança correspondente.
    """
    rating = max(-1, min(1, rating))
    log_feedback(command_log_id, rating)

    entry = get_command_log(command_log_id)
    if not entry:
        return {"status": "comando_nao_encontrado"}

    result = {"status": "feedback_registrado", "source": entry.get("source")}

    with _trava_aprovacao:
        memoria = _aplicar_avaliacao(command_log_id, entry.get("source"), rating)
    if memoria is not None:
        result["memoria"] = memoria

    threshold_result = adjust_memory_threshold()
    if threshold_result:
        result["limiar_memoria"] = threshold_result

    estrategia_result = strategy.analyze_and_adjust()
    if estrategia_result:
        result["ajustes_de_estrategia"] = estrategia_result

    return result


# Perguntas cuja resposta muda com o tempo: uma resposta aprovada hoje
# estaria errada amanhã, então não viram memória (comparação sem acento).
_PALAVRAS_DE_MOMENTO = re.compile(
    r"\b(hoje|agora|amanha|ontem|que horas|que dia|esta semana|essa semana|semana que vem|este mes|esse mes|"
    r"mes que vem|este ano|esse ano|neste momento|atualmente|ultim[oa]s?|today|tomorrow|yesterday|now|"
    r"what time|what day|this week|next week|this month|this year|currently|latest)\b"
)


def depende_do_momento(texto: str) -> bool:
    normal = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode("ascii")
    return bool(_PALAVRAS_DE_MOMENTO.search(normal))


# Perguntas que apontam para algo dito antes ("e a do Canadá?", "quando ele
# nasceu?"): a memória usa só a pergunta como chave, então guardada sozinha
# ela responderia sobre outro assunto. Aqui os acentos contam: sem eles,
# "É verdade que…" viraria "e …" e "La Paz" viraria "lá".
_APONTA_PARA_A_ANTERIOR = re.compile(
    r"^\W*(?:e|and)[\s,]|"
    r"\b(?:[dn]?el[ea]s?|(?:[dn]?ess|[dn]?aquel)[ea]s?|[dn]?(?:isso|isto|aquilo)|[àa]quel[ea]s?|[àa]quilo|"
    r"lá|tamb[ée]m|o mesmo|it|he|she|they|him|her|his|them|their)\b|"
    r"\bla\W*$"  # "lá" digitado sem acento, só no fim da frase
)


# "confirma", "sim, pode": sozinhas não são perguntas, e guardadas responderiam
# a próxima confirmação com um "feito" falso.
_SO_CONFIRMACAO = re.compile(
    r"^\W*(?:(?:sim|n[ãa]o|ok|pode|confirm[ao]r?|cancel[ae]r?|isso|certo|yes|no|confirm|cancel)\W*)+$")


def depende_da_anterior(texto: str) -> bool:
    if _SO_CONFIRMACAO.search(unicodedata.normalize("NFC", texto.lower())):
        return True
    return bool(_APONTA_PARA_A_ANTERIOR.search(unicodedata.normalize("NFC", texto.lower())))


def _origem_da_memoria(doc_id: str) -> str | None:
    try:
        return (memory.metadados(doc_id) or {}).get("origem")
    except Exception:
        return None


def _esquecer(memory_id: str, pergunta: str) -> dict:
    # O cache sai primeiro: ele não depende da memória vetorial, que pode
    # estar indisponível (sem internet para o modelo de embeddings).
    response_cache.remover(pergunta)
    try:
        memory.esquecer(memory_id)
        # Cópias aprovadas da mesma pergunta (versões antigas, outra conversa) saem junto.
        for outro in memory.ids_da_pergunta(pergunta, origem="ia_local"):
            memory.esquecer(outro)
    except Exception as e:
        logger.warning(f"Não foi possível apagar a memória {memory_id}: {e}")
        log_error("self_improvement.esquecer", type(e).__name__, str(e))
        return {"status": "esquecida", "id": memory_id, "aviso": "memoria_indisponivel"}
    return {"status": "esquecida", "id": memory_id}


def _aplicar_avaliacao(command_log_id: int, source: str, rating: int) -> dict | None:
    """Efeito do 👍/👎 na memória e no cache. Roda sob _trava_aprovacao e relê
    o comando, para enxergar o que um clique anterior acabou de gravar."""
    entry = get_command_log(command_log_id)
    if source == "ia_local":
        return _aprovar_resposta_local(entry, rating)
    if source == "cache_hit" and rating < 0:
        # 👎 numa resposta repetida do cache: ela não volta mais (e a memória gêmea, se houver, sai junto).
        if entry.get("memory_id"):
            return _esquecer(entry["memory_id"], entry["input_text"])
        response_cache.remover(entry["input_text"])
        return {"status": "esquecida", "id": None}
    if source == "memory_hit" and entry.get("memory_id"):
        if rating < 0 and _origem_da_memoria(entry["memory_id"]) == "ia_local":
            return _esquecer(entry["memory_id"], entry["input_text"])
        return memory.adjust_trust(entry["memory_id"], rating)
    return None


def _aprovar_resposta_local(entry: dict, rating: int) -> dict:
    """👍 guarda a resposta do modelo local; 👎 apaga o que um 👍 anterior guardou."""
    memory_id = entry.get("memory_id")
    pergunta, resposta = entry["input_text"], entry.get("response_text") or ""
    if rating < 0:
        if not memory_id:
            # Um 👍 com a memória fora do ar guarda só no cache e fica pendente.
            set_command_memory_id(entry["id"], None)
            return {"status": "esquecida", "id": None} if response_cache.remover(pergunta) else {"status": "nao_guardada"}
        resultado = _esquecer(memory_id, pergunta)
        set_command_memory_id(entry["id"], None)
        return resultado
    if rating == 0:
        return {"status": "sem_mudanca"}
    if memory_id:
        return {"status": "aprendida", "id": memory_id}
    if depende_da_anterior(pergunta):
        return {"status": "nao_guardada", "motivo": "depende_da_anterior"}
    if depende_do_momento(pergunta):
        return {"status": "nao_guardada", "motivo": "depende_do_momento"}

    fonte = json.loads(entry["fonte"]) if entry.get("fonte") else None
    metadata = {"origem": "ia_local", "pergunta": pergunta, "aprovada_por_feedback": True,
                "modelo": entry.get("modelo") or "", **fonte_consulta.para_memoria(fonte)}
    meta_cache = {"origem": "ia_local", **({"fonte": fonte} if fonte else {})}
    try:
        # Uma resposta aprovada por pergunta: a aprovação mais recente substitui as anteriores.
        # Grava antes de apagar: se a gravação falhar, a anterior continua.
        antigas = memory.ids_da_pergunta(pergunta, origem="ia_local")
        novo_id = memory.remember(resposta, metadata=metadata, pergunta=pergunta)
        for antiga in antigas:
            memory.esquecer(antiga)
    except Exception as e:
        # Sem a memória vetorial a resposta aprovada ainda vale para o cache e
        # entra na memória no próximo preparo (concluir_preparo_da_memoria).
        if not isinstance(e, MemoriaPreparando):
            logger.warning(f"Não foi possível guardar a resposta aprovada na memória: {e}")
            log_error("self_improvement.remember", type(e).__name__, str(e))
        marcar_memoria_pendente(entry["id"])
        response_cache.set_cached(pergunta, resposta, metadata=meta_cache)
        return {"status": "aprendida", "id": None, "aviso": "memoria_indisponivel"}
    response_cache.set_cached(pergunta, resposta, metadata={**meta_cache, "memory_id": novo_id})
    set_command_memory_id(entry["id"], novo_id)
    return {"status": "aprendida", "id": novo_id}


def concluir_preparo_da_memoria() -> None:
    """Roda quando o modelo da memória fica pronto: migra as memórias da versão
    antiga e guarda o que ficou pendente enquanto ele não estava disponível."""
    memory.get_collection()
    for command_log_id in ids_com_memoria_pendente():
        with _trava_aprovacao:
            entry = get_command_log(command_log_id)
            if not entry["memoria_pendente"]:
                continue  # um 👎 chegou enquanto isso
            if entry["source"] == "ia_local":
                _aprovar_resposta_local(entry, 1)
                continue
            fonte = json.loads(entry["fonte"]) if entry.get("fonte") else None
            metadata = {"origem": "ia_externa", "pergunta": entry["input_text"], **fonte_consulta.para_memoria(fonte)}
            novo_id = memory.remember(entry["response_text"], metadata=metadata, pergunta=entry["input_text"])
            set_command_memory_id(command_log_id, novo_id)


def adjust_memory_threshold() -> dict | None:
    """
    Olha o histórico recente de feedback para respostas vindas de memória
    e decide se o Zane deve ficar mais exigente (menos respostas de memória,
    mais chamadas externas) ou mais confiante (mais respostas de memória).
    """
    ratings = get_recent_feedback_for_source("memory_hit", limit=20)
    if len(ratings) < MIN_AMOSTRAS_PARA_AJUSTE:
        return None

    negativos = sum(1 for r in ratings if r < 0)
    taxa_negativa = negativos / len(ratings)

    atual = float(config.get_setting("limiar_memoria", "0.2"))
    novo = atual

    if taxa_negativa > 0.3:
        # Muitas respostas de memória saindo erradas -> exigir mais similaridade (mais estrito)
        novo = max(LIMIAR_MIN, atual - PASSO_AJUSTE)
    elif taxa_negativa < 0.1:
        # Respostas de memória quase sempre boas -> pode confiar em correspondências mais distantes
        novo = min(LIMIAR_MAX, atual + PASSO_AJUSTE)

    if novo != atual:
        config.set_setting("limiar_memoria", str(round(novo, 2)))
        return {"anterior": atual, "novo": novo, "taxa_negativa": round(taxa_negativa, 2)}

    return {"anterior": atual, "novo": atual, "taxa_negativa": round(taxa_negativa, 2)}
