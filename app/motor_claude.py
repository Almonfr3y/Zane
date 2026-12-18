"""
Motor de IA Claude (API da Anthropic), opcional.

Tem as mesmas funções de `ia_local` e `motor_openai`, para o `motor_ia`
poder trocar de motor. Usa `client.beta.messages` com o fallback do lado do
servidor, nunca força `tool_choice` e pede JSON por `output_config`.

Atenção: com este motor o texto do usuário sai da máquina e vai para a
Anthropic. A tela de configurações avisa isso antes de o usuário escolher.
"""
import json
import os

import anthropic

from app import external_ai
from app.erros_motor import (ChaveInvalida, ErroMotorIA, ModeloNaoBaixado, MotorIndisponivel, RespostaVazia,
                             TempoEsgotado)

MODELO_PADRAO = "claude-opus-5-5"
BETAS = ["server-side-fallback-2026-07-01"]
MAX_TOKENS = 16000
MAX_TOKENS_STREAM = 64000


def _modelo() -> str:
    return os.getenv("ANTHROPIC_MODEL", MODELO_PADRAO)


def converter_ferramentas(tools: list[dict], streaming: bool = False) -> list[dict]:
    """Converte as ferramentas do formato OpenAI/Ollama para o da Anthropic."""
    convertidas = []
    for ferramenta in tools:
        funcao = ferramenta["function"]
        convertida = {
            "name": funcao["name"],
            "description": funcao.get("description", ""),
            "input_schema": funcao.get("parameters") or {"type": "object", "properties": {}},
        }
        if streaming:
            convertida["eager_input_streaming"] = True
        convertidas.append(convertida)
    return convertidas


def _mensagens(prompt: str, historico: list[dict] = None) -> list[dict]:
    # A API exige que a primeira mensagem seja do usuário e recusa conteúdo vazio.
    turnos = [{"role": t["role"], "content": t["content"]} for t in (historico or [])
              if t.get("role") in ("user", "assistant") and (t.get("content") or "").strip()]
    while turnos and turnos[0]["role"] == "assistant":
        turnos.pop(0)
    return [*turnos, {"role": "user", "content": prompt}]


def _cliente():
    try:
        return external_ai.get_client()
    except RuntimeError as e:
        raise ChaveInvalida(str(e)) from e


def _traduzir(e: Exception) -> ErroMotorIA:
    # Do mais específico ao mais geral: APITimeoutError é filha de APIConnectionError,
    # e as três primeiras de APIStatusError.
    if isinstance(e, anthropic.APITimeoutError):
        return TempoEsgotado(str(e))
    if isinstance(e, anthropic.APIConnectionError):
        return MotorIndisponivel(str(e))
    if isinstance(e, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return ChaveInvalida(str(e))
    if isinstance(e, anthropic.NotFoundError):
        return ModeloNaoBaixado(str(e))
    return ErroMotorIA(str(e))


def _parametros(prompt: str, system: str, historico, tools, max_tokens: int, streaming: bool = False) -> dict:
    parametros = {
        "model": _modelo(),
        "max_tokens": max_tokens,
        "system": system,
        "messages": _mensagens(prompt, historico),
        "betas": BETAS,
        "fallbacks": "default",
    }
    if tools:
        parametros["tools"] = converter_ferramentas(tools, streaming)
    return parametros


def _verificar_recusa(mensagem):
    if getattr(mensagem, "stop_reason", None) == "refusal":
        raise ErroMotorIA("O Claude recusou o pedido.")


def _texto(mensagem) -> str:
    return "\n".join(b.text for b in mensagem.content if b.type == "text").strip()


def _chamadas(mensagem) -> list[dict]:
    return [{"nome": b.name, "argumentos": b.input if isinstance(b.input, dict) else {}}
            for b in mensagem.content if b.type == "tool_use"]


def _criar(prompt: str, system: str, historico=None, tools=None, esquema: dict = None):
    parametros = _parametros(prompt, system, historico, tools, MAX_TOKENS)
    if esquema is not None:
        # Structured outputs exige additionalProperties: false em todo objeto;
        # o transform_schema do SDK acrescenta isso numa cópia do esquema.
        parametros["output_config"] = {"format": {"type": "json_schema", "schema": anthropic.transform_schema(esquema)}}
    try:
        mensagem = _cliente().beta.messages.create(**parametros)
    except anthropic.APIError as e:
        raise _traduzir(e) from e
    _verificar_recusa(mensagem)
    return mensagem


def perguntar(prompt: str, system: str, historico: list[dict] = None) -> str:
    """Envia o prompt (já com o contexto montado) ao Claude e devolve a resposta."""
    texto = _texto(_criar(prompt, system, historico))
    if not texto:
        raise RespostaVazia("O Claude devolveu uma resposta vazia.")
    return texto


def perguntar_json(prompt: str, system: str, esquema: dict, opcoes: dict, historico: list[dict] = None) -> dict:
    """Como `perguntar`, mas pede ao Claude uma resposta no `esquema` (JSON Schema).

    `opcoes` existe só para manter a assinatura do Ollama: aqui não se aplica.
    """
    mensagem = _criar(prompt, system, historico, esquema=esquema)
    texto = next((b.text for b in mensagem.content if b.type == "text"), "")
    try:
        dados = json.loads(texto)
    except ValueError as e:
        raise ErroMotorIA("O Claude devolveu um JSON incompleto.") from e
    if not isinstance(dados, dict):
        raise ErroMotorIA("O Claude devolveu um JSON inesperado.")
    return dados


def conversar(prompt: str, system: str, tools: list[dict], historico: list[dict] = None) -> dict:
    """Como `perguntar`, mas oferece ferramentas ao Claude.

    Devolve {"conteudo": str, "chamadas": [{"nome": str, "argumentos": dict}]}.
    """
    mensagem = _criar(prompt, system, historico, tools)
    conteudo, chamadas = _texto(mensagem), _chamadas(mensagem)
    if not conteudo and not chamadas:
        raise RespostaVazia("O Claude devolveu uma resposta vazia.")
    return {"conteudo": conteudo, "chamadas": chamadas}


def conversar_stream(prompt: str, system: str, tools: list[dict], ao_receber, historico: list[dict] = None) -> dict:
    """Como `conversar`, mas entrega o texto aos pedaços enquanto o Claude escreve.

    `ao_receber(texto)` é chamado a cada pedaço de texto. Assim que começa um
    bloco de chamada de ferramenta, nenhum texto a mais é entregue.
    """
    parametros = _parametros(prompt, system, historico, tools, MAX_TOKENS_STREAM, streaming=True)
    partes, em_ferramenta = [], False
    try:
        with _cliente().beta.messages.stream(**parametros) as fluxo:
            for evento in fluxo:
                if evento.type == "content_block_start":
                    if evento.content_block.type == "tool_use":
                        em_ferramenta = True
                elif evento.type == "content_block_delta" and evento.delta.type == "text_delta":
                    if not em_ferramenta and evento.delta.text:
                        partes.append(evento.delta.text)
                        ao_receber(evento.delta.text)
            mensagem = fluxo.get_final_message()
    except anthropic.APIError as e:
        raise _traduzir(e) from e
    except ValueError as e:
        # O SDK monta o JSON da ferramenta aos pedaços (eager_input_streaming)
        # e levanta ValueError se ele não fechar.
        raise ErroMotorIA(f"O Claude devolveu uma chamada de ferramenta incompleta: {e}") from e
    _verificar_recusa(mensagem)
    conteudo, chamadas = "".join(partes).strip(), _chamadas(mensagem)
    if not conteudo and not chamadas:
        raise RespostaVazia("O Claude devolveu uma resposta vazia.")
    return {"conteudo": conteudo, "chamadas": chamadas}


def aquecer(system: str, tools: list[dict]) -> bool:
    """O Claude não precisa de aquecimento: não faz nada."""
    return False


def listar_modelos() -> list[str]:
    return [_modelo()]


def estado() -> dict:
    """Estado do motor. Nunca lança exceção nem chama a API."""
    return {"pronto": external_ai.chave_configurada(), "modelo": _modelo(), "ferramentas": "sim"}
