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
from app import config, memory, strategy
from app.database import log_feedback, get_command_log, get_recent_feedback_for_source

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

    if entry.get("source") == "memory_hit" and entry.get("memory_id"):
        trust_result = memory.adjust_trust(entry["memory_id"], rating)
        result["memoria"] = trust_result

    threshold_result = adjust_memory_threshold()
    if threshold_result:
        result["limiar_memoria"] = threshold_result

    estrategia_result = strategy.analyze_and_adjust()
    if estrategia_result:
        result["ajustes_de_estrategia"] = estrategia_result

    return result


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
