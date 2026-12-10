"""
IA local do Zane, via Ollama.

Fala com o servidor do Ollama que roda no próprio PC (por padrão em
http://localhost:11434). Nada sai da máquina. Este módulo só conversa com o
Ollama: quem decide entre ele e o Claude é o motor_ia.py.

Também informa se o Ollama está rodando e se o modelo já foi baixado, e
baixa o modelo em segundo plano, guardando o progresso para o painel.
"""
import json
import os
import threading

import requests

from app import config

MODELO_PADRAO = "qwen2.5:3b"
TIMEOUT_CHAT = (5, 300)  # conectar, responder: um modelo de 3B no processador é lento
TIMEOUT_STATUS = (2, 2)  # o painel consulta o status com frequência; não pode travar
OPCOES_CHAT = {"num_predict": 1024, "num_ctx": 8192}


class ErroMotorIA(Exception):
    """Falha do motor de IA local. As subclasses dizem o que o usuário deve fazer."""


class OllamaIndisponivel(ErroMotorIA):
    """O Ollama não está rodando (ou não está no endereço configurado)."""


class ModeloNaoBaixado(ErroMotorIA):
    """O Ollama está rodando, mas o modelo configurado ainda não foi baixado."""


class TempoEsgotado(ErroMotorIA):
    """O modelo demorou mais que o limite para responder."""


class _ModeloSemTools(ErroMotorIA):
    """O modelo configurado não aceita ferramentas (o Ollama responde 400)."""


_lock = threading.Lock()
_download = {"ativo": False, "baixado": 0, "total": 0, "erro": None}


def url_base() -> str:
    return os.getenv("OLLAMA_URL", "http://localhost:11434").strip().rstrip("/")


def modelo() -> str:
    return config.get_setting("modelo_ollama", MODELO_PADRAO)


def _chat(prompt: str, system: str, tools: list[dict] | None = None) -> dict:
    """POST /api/chat (sem streaming) e devolve a `message` da resposta, já mapeando os erros."""
    corpo = {
        "model": modelo(),
        "stream": False,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "options": OPCOES_CHAT,
    }
    if tools is not None:
        corpo["tools"] = tools
    try:
        resposta = requests.post(url_base() + "/api/chat", json=corpo, timeout=TIMEOUT_CHAT)
    except requests.Timeout as e:
        raise TempoEsgotado(str(e)) from e
    except requests.ConnectionError as e:
        raise OllamaIndisponivel(str(e)) from e

    if resposta.status_code == 404:
        raise ModeloNaoBaixado(resposta.text)
    if tools is not None and resposta.status_code == 400 and "does not support tools" in resposta.text:
        raise _ModeloSemTools(resposta.text[:300])
    if resposta.status_code != 200:
        raise ErroMotorIA(f"Ollama respondeu {resposta.status_code}: {resposta.text[:300]}")

    try:
        mensagem = resposta.json()["message"]
        if not isinstance(mensagem, dict) or "content" not in mensagem:
            raise KeyError("content")
    except (ValueError, KeyError, TypeError) as e:
        raise ErroMotorIA(f"Resposta inesperada do Ollama: {resposta.text[:300]}") from e
    return mensagem


def perguntar(prompt: str, system: str) -> str:
    """Envia o prompt (já com o contexto montado) ao modelo local e devolve a resposta."""
    conteudo = (_chat(prompt, system)["content"] or "").strip()
    if not conteudo:
        raise ErroMotorIA("O modelo devolveu uma resposta vazia.")
    return conteudo


def _argumentos(bruto) -> dict:
    """O Ollama costuma mandar um dict, mas alguns modelos mandam texto JSON."""
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except ValueError:
            return {}
    return bruto if isinstance(bruto, dict) else {}


def conversar(prompt: str, system: str, tools: list[dict]) -> dict:
    """Como `perguntar`, mas oferece ferramentas ao modelo.

    Devolve {"conteudo": str, "chamadas": [{"nome": str, "argumentos": dict}]}.
    Sem texto e sem chamadas, levanta ErroMotorIA. Se o modelo não suporta
    ferramentas, responde como `perguntar` (sem chamadas).
    """
    try:
        mensagem = _chat(prompt, system, tools)
    except _ModeloSemTools:
        return {"conteudo": perguntar(prompt, system), "chamadas": []}
    conteudo = (mensagem["content"] or "").strip()
    chamadas = []
    for chamada in mensagem.get("tool_calls") or []:
        funcao = chamada.get("function") if isinstance(chamada, dict) else None
        if not isinstance(funcao, dict) or not funcao.get("name"):
            continue
        chamadas.append({"nome": funcao["name"], "argumentos": _argumentos(funcao.get("arguments"))})
    if not conteudo and not chamadas:
        raise ErroMotorIA("O modelo devolveu uma resposta vazia.")
    return {"conteudo": conteudo, "chamadas": chamadas}


def _com_tag(nome: str) -> str:
    return nome if ":" in nome else f"{nome}:latest"


def status() -> dict:
    """Estado do Ollama, do modelo configurado e do download. Nunca lança exceção."""
    nome_modelo = modelo()
    rodando, baixado, versao = False, False, None
    try:
        tags = requests.get(url_base() + "/api/tags", timeout=TIMEOUT_STATUS).json()
        rodando = True
        nomes = {_com_tag(m.get("name", "")) for m in tags.get("models", [])}
        baixado = _com_tag(nome_modelo) in nomes
        versao = requests.get(url_base() + "/api/version", timeout=TIMEOUT_STATUS).json().get("version")
    except Exception:
        pass

    with _lock:
        download = dict(_download)
    return {
        "rodando": rodando,
        "modelo": nome_modelo,
        "modelo_baixado": baixado,
        "versao": versao,
        "download": download,
    }


def baixar_modelo() -> dict:
    """Começa a baixar o modelo em segundo plano. Não abre um segundo download."""
    with _lock:
        if _download["ativo"]:
            return {"iniciado": False}
        _download.update(ativo=True, baixado=0, total=0, erro=None)
    threading.Thread(target=_executar_download, daemon=True).start()
    return {"iniciado": True}


def _executar_download():
    erro = None
    try:
        resposta = requests.post(
            url_base() + "/api/pull",
            json={"model": modelo(), "stream": True},
            stream=True,
            timeout=(5, None),
        )
        if resposta.status_code != 200:
            raise ErroMotorIA(f"Ollama respondeu {resposta.status_code} ao baixar o modelo.")
        concluido = False
        for linha in resposta.iter_lines():
            if not linha:
                continue
            dados = json.loads(linha)
            if dados.get("error"):
                erro = dados["error"]
                break
            if dados.get("status") == "success":
                concluido = True
            if "total" in dados:
                with _lock:
                    _download.update(baixado=dados.get("completed", 0), total=dados["total"])
        if not erro and not concluido:
            # O Ollama só confirma o fim com {"status": "success"}: sem ela, o
            # stream foi cortado e o painel precisa saber, senão fica parado.
            erro = "O download terminou sem ser concluído. Tente de novo."
    except Exception as e:
        erro = str(e) or type(e).__name__
    finally:
        with _lock:
            _download.update(ativo=False, erro=erro)
