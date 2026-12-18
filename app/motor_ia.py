"""
Motor de IA do Zane: escolhe quem responde.

Lê a configuração `motor_ia` e manda o pedido para o Ollama (IA local,
padrão), para um servidor compatível com OpenAI ou para o Claude (opcional).
Com motor local, nunca chama o Claude, nem quando o motor falha: o erro sobe
para quem chamou.
"""
from app import config, i18n, ia_local, motor_claude, motor_openai
from app.erros_motor import ChaveInvalida, ErroMotorIA, ModeloNaoBaixado, MotorIndisponivel, TempoEsgotado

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


def motor_para_emails() -> str:
    """Motor que atende os e-mails (resumo e redator).

    E-mails só vão ao Claude com o aceite de privacidade; sem ele, ficam no
    Ollama. Os motores locais atendem os e-mails como atendem o chat.
    """
    motor = motor_atual()
    if motor == "claude" and config.get_setting("privacidade_claude_aceita", "false") != "true":
        return "ollama"
    return motor


def adaptador_para_emails():
    return adaptador(motor_para_emails())


# Mensagem de cada falha do motor, por motor: diz ao usuário o que fazer.
# ChaveInvalida tem o mesmo texto em todos; o Ollama nunca pede chave.
_MENSAGENS_ERRO = {
    "ollama": {
        MotorIndisponivel: "erro_motor_ollama_indisponivel",
        ModeloNaoBaixado: "erro_motor_modelo_nao_baixado",
        TempoEsgotado: "erro_motor_tempo_esgotado",
        ErroMotorIA: "erro_motor_generico",
    },
    "openai_compativel": {
        MotorIndisponivel: "erro_motor_servidor_indisponivel",
        ModeloNaoBaixado: "erro_motor_modelo_nao_encontrado_servidor",
        TempoEsgotado: "erro_motor_tempo_esgotado_servidor",
        ErroMotorIA: "erro_motor_generico_servidor",
    },
    "claude": {
        MotorIndisponivel: "erro_motor_claude_indisponivel",
        ModeloNaoBaixado: "erro_motor_modelo_claude_invalido",
        TempoEsgotado: "erro_motor_tempo_esgotado_claude",
        ErroMotorIA: "erro_motor_generico_claude",
    },
}


def mensagem_erro_motor(erro: ErroMotorIA, motor: str | None = None) -> str:
    """Texto para o usuário sobre a falha `erro` do `motor` (o configurado, se omitido).

    Quem chama passa o motor que de fato atendeu: nos e-mails, `motor_para_emails()`.
    """
    if isinstance(erro, ChaveInvalida):
        return i18n.t("erro_motor_chave_invalida")
    mensagens = _MENSAGENS_ERRO.get(motor or motor_atual(), _MENSAGENS_ERRO["ollama"])
    for classe in (MotorIndisponivel, ModeloNaoBaixado, TempoEsgotado):
        if isinstance(erro, classe):
            return i18n.t(mensagens[classe])
    return i18n.t(mensagens[ErroMotorIA])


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
