"""
Motor de IA para servidores locais compatíveis com a API da OpenAI.

Fala com LM Studio, llama.cpp (llama-server), Jan e parecidos, que rodam no
próprio PC (por padrão em http://localhost:1234/v1). Nada sai da máquina. Tem
as mesmas funções de `ia_local`, para o `motor_ia` poder trocar de motor.

A chave de API é opcional: se `OPENAI_COMPAT_API_KEY` existir no ambiente,
vai no cabeçalho Authorization.
"""
import json
import os

import requests
from urllib3.exceptions import ReadTimeoutError

from app import config
from app.erros_motor import (ChaveInvalida, ErroMotorIA, ModeloNaoBaixado, MotorIndisponivel, RespostaVazia,
                             TempoEsgotado)
from app.ia_local import TIMEOUT_CHAT, TIMEOUT_STATUS, _argumentos

MAX_TOKENS = 1024

FERRAMENTA_TESTE = {"type": "function", "function": {
    "name": "teste_zane",
    "description": "Ferramenta de teste. Chame-a agora.",
    "parameters": {"type": "object", "properties": {}},
}}


class _ServidorSemTools(ErroMotorIA):
    """O servidor recusou o pedido com ferramentas (responde 400)."""


class SemModeloEscolhido(ErroMotorIA):
    """Ainda não há `openai_modelo`: não dá para testar as ferramentas."""


def _url_base() -> str:
    return config.get_setting("openai_url", "http://localhost:1234/v1")


def _modelo() -> str:
    return config.get_setting("openai_modelo", "") or ""


def _cabecalhos() -> dict:
    chave = os.getenv("OPENAI_COMPAT_API_KEY", "").strip()
    return {"Authorization": f"Bearer {chave}"} if chave else {}


def _usa_ferramentas() -> bool:
    return config.get_setting("openai_ferramentas", "") != "nao"


def _corpo(prompt: str, system: str, tools: list[dict] | None, historico: list[dict] = None) -> dict:
    corpo = {
        "model": _modelo(),
        "messages": [{"role": "system", "content": system}, *(historico or []),
                     {"role": "user", "content": prompt}],
        "max_tokens": MAX_TOKENS,
    }
    if tools:
        corpo["tools"] = tools
    return corpo


def _verificar_status(resposta, com_tools: bool):
    if resposta.status_code == 200:
        return
    if resposta.status_code in (401, 403):
        raise ChaveInvalida(f"O servidor recusou a chave ({resposta.status_code}).")
    if resposta.status_code == 404:
        raise ModeloNaoBaixado(resposta.text[:300])
    if com_tools and resposta.status_code == 400:
        raise _ServidorSemTools(resposta.text[:300])
    raise ErroMotorIA(f"O servidor respondeu {resposta.status_code}: {resposta.text[:300]}")


def _enviar(corpo: dict, stream: bool = False):
    try:
        return requests.post(_url_base() + "/chat/completions", json=corpo, headers=_cabecalhos(),
                             timeout=TIMEOUT_CHAT, **({"stream": True} if stream else {}))
    except requests.Timeout as e:
        raise TempoEsgotado(str(e)) from e
    except requests.ConnectionError as e:
        raise MotorIndisponivel(str(e)) from e


def _chat(prompt: str, system: str, tools: list[dict] | None = None, historico: list[dict] = None,
          esquema: dict = None) -> dict:
    """POST /chat/completions (sem streaming) e devolve a `message` da resposta."""
    corpo = _corpo(prompt, system, tools, historico)
    if esquema is not None:
        corpo["response_format"] = {"type": "json_schema", "json_schema": {"name": "resposta", "schema": esquema}}
    resposta = _enviar(corpo)
    _verificar_status(resposta, bool(tools))
    try:
        mensagem = resposta.json()["choices"][0]["message"]
        if not isinstance(mensagem, dict):
            raise TypeError("message")
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise ErroMotorIA(f"Resposta inesperada do servidor: {resposta.text[:300]}") from e
    return mensagem


def perguntar(prompt: str, system: str, historico: list[dict] = None) -> str:
    """Envia o prompt (já com o contexto montado) ao modelo e devolve a resposta."""
    conteudo = (_chat(prompt, system, historico=historico).get("content") or "").strip()
    if not conteudo:
        raise RespostaVazia("O modelo devolveu uma resposta vazia.")
    return conteudo


def perguntar_json(prompt: str, system: str, esquema: dict, opcoes: dict, historico: list[dict] = None) -> dict:
    """Como `perguntar`, mas pede ao servidor uma resposta no `esquema` (JSON Schema).

    `opcoes` existe só para manter a assinatura do Ollama: aqui não se aplica.
    """
    conteudo = _chat(prompt, system, historico=historico, esquema=esquema).get("content")
    try:
        dados = json.loads(conteudo or "")
    except ValueError as e:
        raise ErroMotorIA("O modelo devolveu um JSON incompleto.") from e
    if not isinstance(dados, dict):
        raise ErroMotorIA("O modelo devolveu um JSON inesperado.")
    return dados


def _ler_chamadas(mensagem: dict) -> list[dict]:
    chamadas = []
    for chamada in mensagem.get("tool_calls") or []:
        funcao = chamada.get("function") if isinstance(chamada, dict) else None
        if not isinstance(funcao, dict) or not funcao.get("name"):
            continue
        chamadas.append({"nome": funcao["name"], "argumentos": _argumentos(funcao.get("arguments"))})
    return chamadas


def _conversar(prompt: str, system: str, tools: list[dict], historico: list[dict] = None) -> dict:
    """Uma chamada com ferramentas, sem olhar a configuração `openai_ferramentas`."""
    mensagem = _chat(prompt, system, tools, historico)
    conteudo = (mensagem.get("content") or "").strip()
    chamadas = _ler_chamadas(mensagem)
    if not conteudo and not chamadas:
        raise RespostaVazia("O modelo devolveu uma resposta vazia.")
    return {"conteudo": conteudo, "chamadas": chamadas}


def conversar(prompt: str, system: str, tools: list[dict], historico: list[dict] = None) -> dict:
    """Como `perguntar`, mas oferece ferramentas ao modelo.

    Devolve {"conteudo": str, "chamadas": [{"nome": str, "argumentos": dict}]}.
    Se `openai_ferramentas` é "nao", ou o servidor recusa o pedido com
    ferramentas (400), responde como `perguntar`, sem chamadas.
    """
    if not _usa_ferramentas():
        return {"conteudo": perguntar(prompt, system, historico), "chamadas": []}
    try:
        return _conversar(prompt, system, tools, historico)
    except _ServidorSemTools:
        return {"conteudo": perguntar(prompt, system, historico), "chamadas": []}


def conversar_stream(prompt: str, system: str, tools: list[dict], ao_receber, historico: list[dict] = None) -> dict:
    """Como `conversar`, mas entrega o texto aos pedaços (SSE) enquanto o modelo escreve.

    `ao_receber(texto)` é chamado a cada pedaço de texto. Assim que aparece
    uma chamada de ferramenta, nenhum texto a mais é entregue. Devolve o mesmo
    dict de `conversar`.
    """
    if not _usa_ferramentas():
        tools = None
    corpo = _corpo(prompt, system, tools, historico)
    corpo["stream"] = True
    resposta = _enviar(corpo, stream=True)

    try:
        try:
            _verificar_status(resposta, bool(tools))
        except _ServidorSemTools:
            return conversar_stream(prompt, system, None, ao_receber, historico)

        partes, por_indice = [], {}
        try:
            for linha in resposta.iter_lines():
                if isinstance(linha, bytes):
                    linha = linha.decode("utf-8")
                if not linha.startswith("data:"):
                    continue
                dado = linha[5:].strip()
                if dado == "[DONE]":
                    break
                escolhas = json.loads(dado).get("choices") or [{}]
                delta = escolhas[0].get("delta") or {}
                for parcial in delta.get("tool_calls") or []:
                    acumulada = por_indice.setdefault(parcial.get("index", 0), {"nome": "", "argumentos": ""})
                    funcao = parcial.get("function") or {}
                    acumulada["nome"] += funcao.get("name") or ""
                    acumulada["argumentos"] += funcao.get("arguments") or ""
                texto = delta.get("content") or ""
                if texto and not por_indice:
                    partes.append(texto)
                    ao_receber(texto)
        except requests.Timeout as e:
            raise TempoEsgotado(str(e)) from e
        except requests.RequestException as e:
            # Durante a leitura do stream o requests entrega o timeout do
            # urllib3 embrulhado num ConnectionError.
            if any(isinstance(a, ReadTimeoutError) for a in e.args):
                raise TempoEsgotado(str(e)) from e
            raise MotorIndisponivel(str(e)) from e
        except (ValueError, AttributeError, TypeError) as e:
            raise ErroMotorIA(f"Resposta inesperada do servidor: {e}") from e
    finally:
        resposta.close()

    chamadas = [{"nome": c["nome"], "argumentos": _argumentos(c["argumentos"])}
                for _, c in sorted(por_indice.items()) if c["nome"]]
    conteudo = "".join(partes).strip()
    if not conteudo and not chamadas:
        raise RespostaVazia("O modelo devolveu uma resposta vazia.")
    return {"conteudo": conteudo, "chamadas": chamadas}


def aquecer(system: str, tools: list[dict]) -> bool:
    """Servidores compatíveis com OpenAI não precisam de aquecimento: não faz nada."""
    return False


def listar_modelos() -> list[str]:
    """Ids dos modelos que o servidor oferece (GET /models)."""
    try:
        resposta = requests.get(_url_base() + "/models", headers=_cabecalhos(), timeout=TIMEOUT_STATUS)
    except requests.Timeout as e:
        raise TempoEsgotado(str(e)) from e
    except requests.ConnectionError as e:
        raise MotorIndisponivel(str(e)) from e
    _verificar_status(resposta, False)
    try:
        return [m["id"] for m in resposta.json()["data"] if isinstance(m, dict) and m.get("id")]
    except (ValueError, KeyError, TypeError) as e:
        raise ErroMotorIA(f"Resposta inesperada do servidor: {resposta.text[:300]}") from e


def estado() -> dict:
    """Estado do servidor e do modelo escolhido. Nunca lança exceção."""
    modelo = _modelo()
    rodando, pronto = False, False
    try:
        resposta = requests.get(_url_base() + "/models", headers=_cabecalhos(), timeout=TIMEOUT_STATUS)
        rodando = resposta.status_code == 200
        if rodando:
            pronto = bool(modelo) and modelo in {m.get("id") for m in resposta.json()["data"]}
    except Exception:
        pass
    return {"pronto": pronto, "rodando": rodando, "modelo": modelo,
            "ferramentas": config.get_setting("openai_ferramentas", "") or ""}


def testar_ferramentas() -> bool:
    """Pergunta ao modelo se ele chama uma ferramenta de teste e grava o resultado.

    Grava `openai_ferramentas` = "sim" ou "nao". Se o servidor não responder,
    levanta o erro e não grava nada. Sem modelo escolhido, levanta
    `SemModeloEscolhido` sem chamar o servidor nem gravar: o resultado valeria
    para um modelo qualquer do servidor, não para o que o Zane vai usar.
    """
    if not _modelo():
        raise SemModeloEscolhido("Escolha o modelo do servidor em Configurações antes de testar as ferramentas.")
    try:
        resposta = _conversar("Chame a ferramenta teste_zane.", "Você é um assistente que usa ferramentas.",
                              [FERRAMENTA_TESTE])
        aceita = any(c["nome"] == "teste_zane" for c in resposta["chamadas"])
    except (_ServidorSemTools, RespostaVazia):
        aceita = False
    config.set_setting("openai_ferramentas", "sim" if aceita else "nao")
    return aceita
