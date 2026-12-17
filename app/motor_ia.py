"""
Motor de IA do Zane: escolhe quem responde.

Lê a configuração `motor_ia` e manda o pedido para o Ollama (IA local,
padrão), para um servidor compatível com OpenAI ou para o Claude (opcional).
Com motor local, nunca chama o Claude, nem quando o motor falha: o erro sobe
para quem chamou.
"""
from app import config, i18n, ia_local, motor_claude, motor_openai

MOTORES_LOCAIS = ("ollama", "openai_compativel")
MOTORES = MOTORES_LOCAIS + ("claude",)


def motor_atual() -> str:
    return config.get_setting("motor_ia", "ollama")


def adaptador(motor: str | None = None):
    """Módulo que fala com o motor (o configurado, se `motor` for omitido)."""
    motor = motor or motor_atual()
    if motor == "claude":
        return motor_claude
    if motor == "openai_compativel":
        return motor_openai
    return ia_local


def e_local(motor: str | None = None) -> bool:
    """True se o motor roda na máquina do usuário (nada vai para o Claude)."""
    return (motor or motor_atual()) in MOTORES_LOCAIS


def adaptador_para_emails():
    """E-mails só vão ao Claude com o aceite de privacidade; senão ficam no motor local."""
    motor = motor_atual()
    if motor == "claude" and config.get_setting("privacidade_claude_aceita", "false") != "true":
        return ia_local
    return adaptador(motor)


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
    return adaptador().perguntar(prompt_montado, system)
