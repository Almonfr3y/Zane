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
from urllib3.exceptions import ReadTimeoutError

from app import config
from app.erros_motor import (ChaveInvalida, ErroMotorIA, ModeloNaoBaixado, MotorIndisponivel, RespostaVazia,  # noqa: F401
                             TempoEsgotado)

MODELO_PADRAO = "qwen3:4b-instruct"
TIMEOUT_CHAT = (5, 300)  # conectar, responder: um modelo de 4B no processador é lento
TIMEOUT_STATUS = (2, 2)  # o painel consulta o status com frequência; não pode travar
OPCOES_CHAT = {"num_predict": 1024, "num_ctx": 8192}


OllamaIndisponivel = MotorIndisponivel  # nome antigo, usado em outros módulos e testes


class _ModeloSemTools(ErroMotorIA):
    """O modelo configurado não aceita ferramentas (o Ollama responde 400)."""


_lock = threading.Lock()
_download = {"ativo": False, "baixado": 0, "total": 0, "erro": None}


def url_base() -> str:
    return os.getenv("OLLAMA_URL", "http://localhost:11434").strip().rstrip("/")


def modelo() -> str:
    return config.get_setting("modelo_ollama", MODELO_PADRAO)


def keep_alive():
    """Quanto tempo o Ollama mantém o modelo na RAM depois do último uso.

    Sem isso o Ollama descarrega o modelo após 5 min, e a próxima pergunta
    paga ~20 s só para carregá-lo de novo (medido num i3 sem GPU, dez/2026).
    None = deixa o padrão do Ollama (configuração 0).
    """
    try:
        minutos = int(config.get_setting("ollama_manter_carregado_min", "30"))
    except ValueError:
        minutos = 30
    if minutos < 0:
        return -1
    if minutos == 0:
        return None
    return f"{minutos}m"


def _corpo(prompt: str, system: str, tools: list[dict] | None, opcoes: dict, historico: list[dict] = None) -> dict:
    corpo = {
        "model": modelo(),
        "stream": False,
        # Modelos que "pensam" antes de responder ficariam lentos demais sem GPU
        # e gastariam o num_predict pensando. Os que não pensam aceitam False.
        "think": False,
        # O histórico vai como turnos de conversa (user/assistant), o formato
        # em que o modelo foi treinado: colado como texto no pedido, o 3B se
        # confundia e chegava a chamar a ferramenta errada.
        "messages": [{"role": "system", "content": system}, *(historico or []),
                     {"role": "user", "content": prompt}],
        "options": opcoes,
    }
    if tools is not None:
        corpo["tools"] = tools
    manter = keep_alive()
    if manter is not None:
        corpo["keep_alive"] = manter
    return corpo


def _chat(prompt: str, system: str, tools: list[dict] | None = None, historico: list[dict] = None,
          opcoes: dict = None, formato: dict = None) -> dict:
    """POST /api/chat (sem streaming) e devolve a `message` da resposta, já mapeando os erros."""
    corpo = _corpo(prompt, system, tools, opcoes or OPCOES_CHAT, historico)
    if formato is not None:
        corpo["format"] = formato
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


def perguntar(prompt: str, system: str, historico: list[dict] = None) -> str:
    """Envia o prompt (já com o contexto montado) ao modelo local e devolve a resposta."""
    conteudo = (_chat(prompt, system, historico=historico)["content"] or "").strip()
    if not conteudo:
        raise RespostaVazia("O modelo devolveu uma resposta vazia.")
    return conteudo


def perguntar_json(prompt: str, system: str, esquema: dict, opcoes: dict, historico: list[dict] = None) -> dict:
    """Como `perguntar`, mas obriga o modelo a responder no `esquema` (JSON Schema)."""
    conteudo = _chat(prompt, system, historico=historico, opcoes=opcoes, formato=esquema)["content"]
    try:
        dados = json.loads(conteudo or "")
    except ValueError as e:
        raise ErroMotorIA("O modelo devolveu um JSON incompleto.") from e
    if not isinstance(dados, dict):
        raise ErroMotorIA("O modelo devolveu um JSON inesperado.")
    return dados


def _argumentos(bruto) -> dict:
    """O Ollama costuma mandar um dict, mas alguns modelos mandam texto JSON."""
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except ValueError:
            return {}
    return bruto if isinstance(bruto, dict) else {}


def conversar(prompt: str, system: str, tools: list[dict], historico: list[dict] = None) -> dict:
    """Como `perguntar`, mas oferece ferramentas ao modelo.

    Devolve {"conteudo": str, "chamadas": [{"nome": str, "argumentos": dict}]}.
    Sem texto e sem chamadas, levanta ErroMotorIA. Se o modelo não suporta
    ferramentas, responde como `perguntar` (sem chamadas).
    """
    try:
        mensagem = _chat(prompt, system, tools, historico)
    except _ModeloSemTools:
        return {"conteudo": perguntar(prompt, system, historico), "chamadas": []}
    conteudo = (mensagem["content"] or "").strip()
    chamadas = _ler_chamadas(mensagem)
    if not conteudo and not chamadas:
        raise RespostaVazia("O modelo devolveu uma resposta vazia.")
    return {"conteudo": conteudo, "chamadas": chamadas}


def _ler_chamadas(mensagem: dict) -> list[dict]:
    chamadas = []
    for chamada in mensagem.get("tool_calls") or []:
        funcao = chamada.get("function") if isinstance(chamada, dict) else None
        if not isinstance(funcao, dict) or not funcao.get("name"):
            continue
        chamadas.append({"nome": funcao["name"], "argumentos": _argumentos(funcao.get("arguments"))})
    return chamadas


def conversar_stream(prompt: str, system: str, tools: list[dict], ao_receber, historico: list[dict] = None) -> dict:
    """Como `conversar`, mas entrega o texto aos pedaços enquanto o modelo escreve.

    `ao_receber(texto)` é chamado a cada pedaço de texto. Assim que aparece
    uma chamada de ferramenta, nenhum texto a mais é entregue (quem chamou
    mostra o resultado da ferramenta). Devolve o mesmo dict de `conversar`.
    """
    corpo = _corpo(prompt, system, tools, OPCOES_CHAT, historico)
    corpo["stream"] = True
    try:
        resposta = requests.post(url_base() + "/api/chat", json=corpo, timeout=TIMEOUT_CHAT, stream=True)
    except requests.Timeout as e:
        raise TempoEsgotado(str(e)) from e
    except requests.ConnectionError as e:
        raise OllamaIndisponivel(str(e)) from e

    try:
        if resposta.status_code == 404:
            raise ModeloNaoBaixado(resposta.text)
        if tools and resposta.status_code == 400 and "does not support tools" in resposta.text:
            return conversar_stream(prompt, system, None, ao_receber, historico)
        if resposta.status_code != 200:
            raise ErroMotorIA(f"Ollama respondeu {resposta.status_code}: {resposta.text[:300]}")

        partes, chamadas = [], []
        try:
            for linha in resposta.iter_lines():
                if not linha:
                    continue
                dados = json.loads(linha)
                if dados.get("error"):
                    raise ErroMotorIA(f"Ollama: {dados['error']}")
                mensagem = dados.get("message") or {}
                chamadas += _ler_chamadas(mensagem)
                texto = mensagem.get("content") or ""
                if texto and not chamadas:
                    partes.append(texto)
                    ao_receber(texto)
                if dados.get("done"):
                    break
        except requests.Timeout as e:
            raise TempoEsgotado(str(e)) from e
        except requests.RequestException as e:
            # Durante a leitura do stream o requests entrega o timeout do
            # urllib3 embrulhado num ConnectionError.
            if any(isinstance(a, ReadTimeoutError) for a in e.args):
                raise TempoEsgotado(str(e)) from e
            raise OllamaIndisponivel(str(e)) from e
        except ValueError as e:
            raise ErroMotorIA(f"Resposta inesperada do Ollama: {e}") from e
    finally:
        resposta.close()

    conteudo = "".join(partes).strip()
    if not conteudo and not chamadas:
        raise RespostaVazia("O modelo devolveu uma resposta vazia.")
    return {"conteudo": conteudo, "chamadas": chamadas}


def aquecer(system: str, tools: list[dict]) -> bool:
    """Carrega o modelo e já faz o Ollama ler o prefixo fixo (system + ferramentas).

    Gera um único token. A próxima pergunta com o mesmo prefixo reaproveita
    a leitura (cache de prompt do Ollama). Nunca levanta exceção: o
    aquecimento é um extra, e o Ollama pode nem estar rodando.
    """
    corpo = _corpo(".", system, tools, {**OPCOES_CHAT, "num_predict": 1})
    try:
        resposta = requests.post(url_base() + "/api/chat", json=corpo, timeout=TIMEOUT_CHAT)
        return resposta.status_code == 200
    except Exception:
        return False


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


def listar_modelos() -> list[str]:
    """Nomes dos modelos já baixados (GET /api/tags). Lista vazia se o Ollama não responder; nunca lança."""
    try:
        tags = requests.get(url_base() + "/api/tags", timeout=TIMEOUT_STATUS).json()
        return [m["name"] for m in tags.get("models", []) if isinstance(m, dict) and m.get("name")]
    except Exception:
        return []


def estado() -> dict:
    """Estado no formato comum aos motores (status() continua para o painel). Nunca lança exceção."""
    atual = status()
    return {"pronto": atual["rodando"] and atual["modelo_baixado"], "rodando": atual["rodando"],
            "modelo": atual["modelo"], "ferramentas": "sim"}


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
