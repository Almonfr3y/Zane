"""
Auto-crítica do Zane (camada 3 de auto-aprimoramento).

Antes de entregar uma resposta que veio da IA externa, o Zane pede uma
segunda passada de revisão: "essa resposta está correta e completa?".
Se a revisão encontrar problema, a resposta final já vem corrigida -
o usuário só vê o resultado já revisado.

Isso custa uma chamada extra à IA externa (mais lento, com custo
adicional de API), então pode ser desativado via configuração
('autocritica_ativa': 'false').
"""
from app import external_ai, i18n


def review_response(question: str, draft_response: str, context: str = "") -> dict:
    """
    Revisa uma resposta de rascunho. Retorna a resposta final (revisada ou
    não) e um indicador se houve correção.
    """
    critique_prompt = (
        f"{i18n.t('critique_pergunta_label')}: {question}\n\n"
        f"{i18n.t('critique_rascunho_label')}:\n{draft_response}\n"
    )
    if context:
        critique_prompt += f"\n{i18n.t('critique_contexto_label')}: {context}\n"

    final_response = external_ai.ask_external_ai(
        critique_prompt, system=i18n.t("critique_system_prompt")
    )

    revisado = final_response.strip() != draft_response.strip()
    return {"final_response": final_response.strip(), "revisado": revisado}
