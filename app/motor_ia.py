"""
Motor de IA do Zane: escolhe quem responde.

Lê a configuração `motor_ia` e manda o pedido para o Ollama (IA local,
padrão) ou para o Claude (opcional). Com `motor_ia=ollama`, nunca chama o
Claude, nem quando o Ollama falha: o erro sobe para quem chamou.
"""
from app import config, external_ai, i18n, ia_local


def motor_atual() -> str:
    return config.get_setting("motor_ia", "ollama")


def montar_prompt(prompt: str, context: str = "") -> str:
    if not context:
        return prompt
    return (
        f"{i18n.t('external_ai_contexto_label')}:\n{context}\n\n"
        f"{i18n.t('external_ai_tarefa_label')}:\n{prompt}"
    )


def perguntar(prompt: str, system: str | None = None, context: str = "") -> str:
    """Envia o pedido ao motor configurado e devolve a resposta em texto."""
    system = system or i18n.t("external_ai_system_padrao")
    prompt_montado = montar_prompt(prompt, context)
    if motor_atual() == "claude":
        return external_ai.ask_external_ai(prompt_montado, system=system)
    return ia_local.perguntar(prompt_montado, system)
