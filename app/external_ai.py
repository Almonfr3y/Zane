"""
Conexão com IA externa.

O Zane só chama este módulo quando decide, por conta própria, que precisa
de ajuda (orchestrator.py). Nenhum dado é armazenado do lado de fora -
a resposta volta e é o Zane (no seu servidor) quem decide o que fazer
com ela, incluindo se guarda na memória local.
"""
import os
from anthropic import Anthropic
from app import i18n

_client = None


def chave_configurada() -> bool:
    # O formato importa: até a 1.0.2, o setup gravava a chave de acesso do
    # próprio Zane em ANTHROPIC_API_KEY, e esse valor continua nos .env antigos.
    return os.getenv("ANTHROPIC_API_KEY", "").strip().startswith("sk-")


def get_client() -> Anthropic:
    global _client
    if _client is None:
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY não configurada. Defina no .env do servidor."
            )
        _client = Anthropic(api_key=api_key)
    return _client


def ask_external_ai(prompt: str, system: str = None, context: str = "") -> str:
    """Envia uma pergunta/tarefa para a IA externa e retorna a resposta em texto."""
    client = get_client()
    model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")

    full_prompt = prompt if not context else (
        f"{i18n.t('external_ai_contexto_label')}:\n{context}\n\n{i18n.t('external_ai_tarefa_label')}:\n{prompt}"
    )

    message = client.messages.create(
        model=model,
        max_tokens=1024,
        system=system or i18n.t("external_ai_system_padrao"),
        messages=[{"role": "user", "content": full_prompt}],
    )

    parts = [block.text for block in message.content if block.type == "text"]
    return "\n".join(parts).strip()
