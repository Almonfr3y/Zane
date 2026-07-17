"""
Ajuste automático da própria estratégia (camada 4 de auto-aprimoramento).

Diferente do self_improvement.py (que ajusta a confiança de UMA memória e
o limiar de similaridade), este módulo olha o panorama geral dos logs e
decide mudanças de comportamento maiores - como religar a IA externa
sozinho, ou mandar mais/menos contexto de memória pra ela.

Toda mudança automática é registrada em strategy_log, para você conseguir
auditar "por que o Zane decidiu mudar isso por conta própria".
"""
from app import config
from app.database import get_recent_feedback_for_source, log_strategy_change

MIN_AMOSTRAS = 5
QTD_CONTEXTO_MIN = 1
QTD_CONTEXTO_MAX = 8


def analyze_and_adjust() -> list[dict]:
    """Roda a análise completa e aplica os ajustes necessários. Retorna as mudanças feitas."""
    mudancas = []

    mudanca = _ajustar_uso_ia_externa()
    if mudanca:
        mudancas.append(mudanca)

    mudanca = _ajustar_contexto_externo()
    if mudanca:
        mudancas.append(mudanca)

    return mudancas


def _ajustar_uso_ia_externa() -> dict | None:
    """
    Se o Zane está recusando responder (source='no_route', porque a IA
    externa está desativada) e isso está gerando feedback negativo, ele
    religa a IA externa sozinho - não faz sentido ficar "mudo" se isso
    frustra quem está usando.
    """
    if config.get_setting("usar_ia_externa") != "false":
        return None

    ratings = get_recent_feedback_for_source("no_route", limit=10)
    negativos = sum(1 for r in ratings if r < 0)

    if negativos >= 2:
        config.set_setting("usar_ia_externa", "true")
        motivo = f"{negativos} feedback(s) negativo(s) ao recusar responder com a IA externa desativada"
        log_strategy_change("usar_ia_externa", "false", "true", motivo)
        return {"parametro": "usar_ia_externa", "novo_valor": "true", "motivo": motivo}

    return None


def _ajustar_contexto_externo() -> dict | None:
    """
    Se as respostas vindas da IA externa estão recebendo muito feedback
    negativo, o Zane passa a mandar MAIS contexto de memória pra ela (ajuda
    a acertar mais). Se estão quase sempre boas, reduz o contexto - mais
    rápido e mais barato, sem perder qualidade.
    """
    ratings = get_recent_feedback_for_source("external", limit=20)
    if len(ratings) < MIN_AMOSTRAS:
        return None

    negativos = sum(1 for r in ratings if r < 0)
    taxa_negativa = negativos / len(ratings)

    atual = int(config.get_setting("memoria_contexto_qtd", "3"))
    novo = atual

    if taxa_negativa > 0.3:
        novo = min(QTD_CONTEXTO_MAX, atual + 1)
    elif taxa_negativa < 0.1:
        novo = max(QTD_CONTEXTO_MIN, atual - 1)

    if novo != atual:
        motivo = f"taxa de feedback negativo em respostas externas = {round(taxa_negativa, 2)}"
        config.set_setting("memoria_contexto_qtd", str(novo))
        log_strategy_change("memoria_contexto_qtd", str(atual), str(novo), motivo)
        return {"parametro": "memoria_contexto_qtd", "novo_valor": novo, "motivo": motivo}

    return None
