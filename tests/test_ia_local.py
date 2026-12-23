"""
Testes do cliente do Ollama (app/ia_local.py).

O Ollama nunca é chamado de verdade: requests.post e requests.get são
simulados, para a suíte continuar rodando offline.
"""
import json

import pytest
import requests

from app import config, ia_local


class RespostaFalsa:
    def __init__(self, status_code=200, corpo=None, linhas=None, erro_no_meio=None):
        self.status_code = status_code
        self._corpo = corpo if corpo is not None else {}
        self.text = json.dumps(self._corpo)
        self._linhas = linhas or []
        self._erro_no_meio = erro_no_meio

    def json(self):
        return self._corpo

    def iter_lines(self):
        for i, linha in enumerate(self._linhas):
            if self._erro_no_meio is not None and i == 1:
                raise self._erro_no_meio
            yield json.dumps(linha).encode("utf-8")

    def close(self):
        pass


@pytest.fixture(autouse=True)
def estado_limpo(banco_temporario, monkeypatch):
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    monkeypatch.setattr(ia_local, "_download", {"ativo": False, "baixado": 0, "total": 0, "erro": None})


def _post_que_captura(monkeypatch, resposta):
    capturado = {}

    def fake_post(url, json=None, timeout=None, **kwargs):
        capturado.update(url=url, json=json, timeout=timeout)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    monkeypatch.setattr(ia_local.requests, "post", fake_post)
    return capturado


def _get_com_tags(monkeypatch, nomes, versao="0.5.0"):
    def fake_get(url, timeout=None, **kwargs):
        if url.endswith("/api/tags"):
            return RespostaFalsa(corpo={"models": [{"name": n} for n in nomes]})
        if url.endswith("/api/version"):
            return RespostaFalsa(corpo={"version": versao})
        raise AssertionError(f"URL inesperada: {url}")

    monkeypatch.setattr(ia_local.requests, "get", fake_get)


# ---------- perguntar ----------

def test_perguntar_envia_chat_com_opcoes_e_devolve_conteudo(monkeypatch):
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": " resposta "}}))

    assert ia_local.perguntar("P", "S") == "resposta"

    assert capturado["url"] == "http://localhost:11434/api/chat"
    corpo = capturado["json"]
    assert corpo["model"] == "qwen3:4b-instruct"
    assert corpo["stream"] is False
    assert corpo["messages"] == [{"role": "system", "content": "S"}, {"role": "user", "content": "P"}]
    assert corpo["options"] == {"num_predict": 1024, "num_ctx": 8192}
    assert capturado["timeout"] == (5, 300)


def test_ollama_url_customizada_sem_barra_final(monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "http://x:1/")
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": "ok"}}))
    ia_local.perguntar("P", "S")
    assert capturado["url"] == "http://x:1/api/chat"


def test_usa_o_modelo_configurado(monkeypatch):
    config.set_setting("modelo_ollama", "qwen2.5:1.5b")
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": "ok"}}))
    ia_local.perguntar("P", "S")
    assert capturado["json"]["model"] == "qwen2.5:1.5b"


def test_conexao_recusada_vira_ollama_indisponivel(monkeypatch):
    _post_que_captura(monkeypatch, requests.ConnectionError("recusada"))
    with pytest.raises(ia_local.OllamaIndisponivel):
        ia_local.perguntar("P", "S")


def test_tempo_esgotado_vira_tempo_esgotado(monkeypatch):
    _post_que_captura(monkeypatch, requests.Timeout("demorou"))
    with pytest.raises(ia_local.TempoEsgotado):
        ia_local.perguntar("P", "S")


def test_404_modelo_ausente_vira_modelo_nao_baixado(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(status_code=404, corpo={"error": "model 'x' not found"}))
    with pytest.raises(ia_local.ModeloNaoBaixado):
        ia_local.perguntar("P", "S")


def test_corpo_inesperado_vira_erro_motor(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(corpo={"foo": 1}))
    with pytest.raises(ia_local.ErroMotorIA):
        ia_local.perguntar("P", "S")


def test_erro_http_generico_vira_erro_motor(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(status_code=500, corpo={"error": "falhou"}))
    with pytest.raises(ia_local.ErroMotorIA):
        ia_local.perguntar("P", "S")


def test_resposta_vazia_vira_erro_motor(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": "  "}}))
    with pytest.raises(ia_local.ErroMotorIA):
        ia_local.perguntar("P", "S")


def test_subclasses_sao_erro_motor():
    for classe in (ia_local.OllamaIndisponivel, ia_local.ModeloNaoBaixado, ia_local.TempoEsgotado):
        assert issubclass(classe, ia_local.ErroMotorIA)


# ---------- status ----------

def test_status_com_modelo_baixado(monkeypatch):
    _get_com_tags(monkeypatch, ["qwen3:4b-instruct"])
    assert ia_local.status() == {
        "rodando": True,
        "modelo": "qwen3:4b-instruct",
        "modelo_baixado": True,
        "versao": "0.5.0",
        "download": {"ativo": False, "baixado": 0, "total": 0, "erro": None},
    }


def test_status_modelo_sem_tag_casa_com_latest(monkeypatch):
    config.set_setting("modelo_ollama", "llama3")
    _get_com_tags(monkeypatch, ["llama3:latest"])
    assert ia_local.status()["modelo_baixado"] is True


def test_status_modelo_trocado_nao_baixado(monkeypatch):
    config.set_setting("modelo_ollama", "qwen2.5:1.5b")
    _get_com_tags(monkeypatch, ["qwen3:4b-instruct"])
    resultado = ia_local.status()
    assert resultado["rodando"] is True
    assert resultado["modelo_baixado"] is False


def test_status_ollama_fora_do_ar(monkeypatch):
    def fake_get(url, timeout=None, **kwargs):
        raise requests.ConnectionError("recusada")

    monkeypatch.setattr(ia_local.requests, "get", fake_get)
    resultado = ia_local.status()
    assert resultado["rodando"] is False
    assert resultado["modelo_baixado"] is False
    assert resultado["versao"] is None


# ---------- download ----------

def test_download_reporta_progresso_e_termina(monkeypatch):
    linhas = [{"total": 100, "completed": 40}, {"total": 100, "completed": 100}, {"status": "success"}]
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(linhas=linhas))
    _get_com_tags(monkeypatch, [])

    ia_local._executar_download()

    assert capturado["url"] == "http://localhost:11434/api/pull"
    assert capturado["json"] == {"model": "qwen3:4b-instruct", "stream": True}
    assert ia_local.status()["download"] == {"ativo": False, "baixado": 100, "total": 100, "erro": None}


def test_baixar_modelo_inicia_thread(monkeypatch):
    iniciadas = []

    class ThreadFalsa:
        def __init__(self, target=None, daemon=None):
            iniciadas.append(target)

        def start(self):
            pass

    monkeypatch.setattr(ia_local.threading, "Thread", ThreadFalsa)
    assert ia_local.baixar_modelo() == {"iniciado": True}
    assert iniciadas == [ia_local._executar_download]


def test_download_duplicado_nao_inicia_outro(monkeypatch):
    iniciadas = []

    class ThreadFalsa:
        def __init__(self, target=None, daemon=None):
            iniciadas.append(target)

        def start(self):
            pass

    monkeypatch.setattr(ia_local.threading, "Thread", ThreadFalsa)
    assert ia_local.baixar_modelo() == {"iniciado": True}
    assert ia_local.baixar_modelo() == {"iniciado": False}
    assert len(iniciadas) == 1


def test_download_cai_no_meio_registra_erro_e_permite_recomecar(monkeypatch):
    linhas = [{"total": 100, "completed": 40}, {"total": 100, "completed": 80}]
    _post_que_captura(monkeypatch, RespostaFalsa(linhas=linhas, erro_no_meio=requests.ConnectionError("caiu")))
    _get_com_tags(monkeypatch, [])

    ia_local._executar_download()

    download = ia_local.status()["download"]
    assert download["ativo"] is False
    assert download["erro"]

    monkeypatch.setattr(ia_local.threading, "Thread", lambda target=None, daemon=None: type("T", (), {"start": lambda self: None})())
    assert ia_local.baixar_modelo() == {"iniciado": True}


def test_download_com_linha_de_erro_do_ollama(monkeypatch):
    linhas = [{"error": "pull model manifest: file does not exist"}]
    _post_que_captura(monkeypatch, RespostaFalsa(linhas=linhas))
    _get_com_tags(monkeypatch, [])

    ia_local._executar_download()

    download = ia_local.status()["download"]
    assert download["ativo"] is False
    assert "file does not exist" in download["erro"]


def test_download_com_ollama_fora_do_ar(monkeypatch):
    _post_que_captura(monkeypatch, requests.ConnectionError("recusada"))
    _get_com_tags(monkeypatch, [])

    ia_local._executar_download()

    download = ia_local.status()["download"]
    assert download["ativo"] is False
    assert download["erro"]


def test_progresso_aparece_enquanto_o_download_acontece(monkeypatch):
    """
    Com um servidor HTTP de verdade (local, sem internet) enviando o progresso
    em chunks, como o Ollama faz: a primeira linha precisa aparecer no status
    antes de o servidor mandar a próxima, senão a barra do painel fica parada
    até o fim do download.
    """
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    liberar_resto = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _chunk(self, dados: dict):
            corpo = (json.dumps(dados) + "\n").encode()
            self.wfile.write(f"{len(corpo):x}\r\n".encode() + corpo + b"\r\n")
            self.wfile.flush()

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self._chunk({"total": 1000, "completed": 250})
            liberar_resto.wait(5)
            self._chunk({"total": 1000, "completed": 1000})
            self._chunk({"status": "success"})
            self.wfile.write(b"0\r\n\r\n")

        def log_message(self, *a):
            pass

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    monkeypatch.setenv("OLLAMA_URL", f"http://127.0.0.1:{servidor.server_address[1]}")

    download = threading.Thread(target=ia_local._executar_download)
    download.start()
    try:
        prazo = time.time() + 3
        while time.time() < prazo and ia_local._download["baixado"] != 250:
            time.sleep(0.05)
        assert ia_local._download["baixado"] == 250
    finally:
        liberar_resto.set()
        download.join(5)
        servidor.shutdown()
    assert ia_local._download["baixado"] == 1000


def test_download_que_termina_sem_success_registra_erro(monkeypatch):
    linhas = [{"total": 100, "completed": 40}]
    _post_que_captura(monkeypatch, RespostaFalsa(linhas=linhas))
    ia_local._executar_download()
    download = ia_local.status()["download"]
    assert download["ativo"] is False
    assert download["erro"]


def test_download_com_status_http_de_erro_registra_erro(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(status_code=500, linhas=[]))
    ia_local._executar_download()
    assert ia_local.status()["download"]["erro"]


# ---------- conversar (com ferramentas) ----------

FERRAMENTAS = [{"type": "function", "function": {"name": "f", "description": "d", "parameters": {"type": "object", "properties": {}}}}]


def test_conversar_envia_tools_e_le_tool_calls(monkeypatch):
    corpo_resp = {"message": {"content": "", "tool_calls": [
        {"function": {"name": "criar_evento", "arguments": {"titulo": "X"}}}]}}
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo=corpo_resp))

    r = ia_local.conversar("P", "S", FERRAMENTAS)

    assert r == {"conteudo": "", "chamadas": [{"nome": "criar_evento", "argumentos": {"titulo": "X"}}]}
    corpo = capturado["json"]
    assert corpo["tools"] == FERRAMENTAS
    assert corpo["stream"] is False
    assert corpo["messages"] == [{"role": "system", "content": "S"}, {"role": "user", "content": "P"}]
    assert corpo["options"] == {"num_predict": 1024, "num_ctx": 8192}
    assert capturado["url"] == "http://localhost:11434/api/chat"
    assert capturado["timeout"] == (5, 300)


def test_conversar_so_conteudo(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": " oi "}}))
    assert ia_local.conversar("P", "S", FERRAMENTAS) == {"conteudo": "oi", "chamadas": []}


def test_modelo_sem_suporte_a_tools_cai_no_caminho_sem_ferramentas(monkeypatch):
    chamadas = []
    erro = RespostaFalsa(status_code=400, corpo={"error": "registry.ollama.ai/library/gemma:2b does not support tools"})
    ok = RespostaFalsa(corpo={"message": {"content": " oi "}})

    def fake_post(url, json=None, timeout=None, **kwargs):
        chamadas.append(json)
        return erro if "tools" in json else ok

    monkeypatch.setattr(ia_local.requests, "post", fake_post)
    assert ia_local.conversar("P", "S", FERRAMENTAS) == {"conteudo": "oi", "chamadas": []}
    assert "tools" in chamadas[0] and "tools" not in chamadas[1]
    assert chamadas[1]["messages"] == [{"role": "system", "content": "S"}, {"role": "user", "content": "P"}]


def test_400_sem_ser_de_tools_continua_sendo_erro(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(status_code=400, corpo={"error": "outra coisa"}))
    with pytest.raises(ia_local.ErroMotorIA):
        ia_local.conversar("P", "S", FERRAMENTAS)


def test_arguments_em_texto_json_vira_dict(monkeypatch):
    msg = {"content": "", "tool_calls": [
        {"function": {"name": "a", "arguments": '{"x": 1}'}},
        {"function": {"name": "b", "arguments": "{quebrado"}},
        {"function": {"name": "c"}},
    ]}
    _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": msg}))
    r = ia_local.conversar("P", "S", FERRAMENTAS)
    assert r["chamadas"] == [
        {"nome": "a", "argumentos": {"x": 1}},
        {"nome": "b", "argumentos": {}},
        {"nome": "c", "argumentos": {}},
    ]


def test_resposta_sem_conteudo_e_sem_chamadas_e_erro(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": " ", "tool_calls": []}}))
    with pytest.raises(ia_local.ErroMotorIA):
        ia_local.conversar("P", "S", FERRAMENTAS)


@pytest.mark.parametrize("resposta, erro", [
    (requests.ConnectionError("x"), ia_local.OllamaIndisponivel),
    (requests.Timeout("x"), ia_local.TempoEsgotado),
    (RespostaFalsa(status_code=404, corpo={"error": "x"}), ia_local.ModeloNaoBaixado),
    (RespostaFalsa(status_code=500, corpo={"error": "x"}), ia_local.ErroMotorIA),
    (RespostaFalsa(corpo={"foo": 1}), ia_local.ErroMotorIA),
])
def test_conversar_mapeia_os_mesmos_erros(monkeypatch, resposta, erro):
    _post_que_captura(monkeypatch, resposta)
    with pytest.raises(erro):
        ia_local.conversar("P", "S", FERRAMENTAS)


# ---------- modelo sempre carregado (keep_alive) e aquecimento ----------

def test_chat_manda_keep_alive_da_configuracao_padrao_30_min(monkeypatch):
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": "ok"}}))
    ia_local.perguntar("P", "S")
    assert capturado["json"]["keep_alive"] == "30m"


def test_keep_alive_configurado(monkeypatch):
    config.set_setting("ollama_manter_carregado_min", "90")
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": "ok"}}))
    ia_local.conversar("P", "S", [])
    assert capturado["json"]["keep_alive"] == "90m"


def test_keep_alive_menos_um_mantem_para_sempre(monkeypatch):
    config.set_setting("ollama_manter_carregado_min", "-1")
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": "ok"}}))
    ia_local.perguntar("P", "S")
    assert capturado["json"]["keep_alive"] == -1


def test_keep_alive_zero_usa_o_padrao_do_ollama(monkeypatch):
    config.set_setting("ollama_manter_carregado_min", "0")
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": "ok"}}))
    ia_local.perguntar("P", "S")
    assert "keep_alive" not in capturado["json"]


@pytest.mark.parametrize("valor", ["abc", "-2", "1.5", "1441", ""])
def test_manter_carregado_rejeita_valor_invalido(valor):
    with pytest.raises(ValueError):
        config.set_setting("ollama_manter_carregado_min", valor)


def test_aquecer_manda_o_prefixo_com_tools_e_gera_um_token(monkeypatch):
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": "o"}}))
    tools = [{"type": "function", "function": {"name": "x"}}]

    assert ia_local.aquecer("SYS", tools) is True

    corpo = capturado["json"]
    assert corpo["messages"][0] == {"role": "system", "content": "SYS"}
    assert corpo["tools"] == tools
    assert corpo["options"]["num_predict"] == 1
    assert corpo["options"]["num_ctx"] == 8192  # mesmo contexto do chat, senão o Ollama recarrega o modelo
    assert corpo["keep_alive"] == "30m"


@pytest.mark.parametrize("falha", [
    requests.ConnectionError("recusada"),
    requests.Timeout("lento"),
    RespostaFalsa(status_code=404, corpo={"error": "model not found"}),
    RespostaFalsa(status_code=500, corpo={"error": "x"}),
])
def test_aquecer_nunca_levanta_excecao(monkeypatch, falha):
    _post_que_captura(monkeypatch, falha)
    assert ia_local.aquecer("SYS", []) is False


# ---------- conversar_stream ----------

def _post_stream(monkeypatch, linhas, status_code=200, erro=None):
    capturado = {}

    def fake_post(url, json=None, timeout=None, stream=False, **kwargs):
        capturado.update(url=url, json=json, stream=stream)
        if erro is not None:
            raise erro
        return RespostaFalsa(status_code=status_code, corpo={"error": "x"}, linhas=linhas)

    monkeypatch.setattr(ia_local.requests, "post", fake_post)
    return capturado


def test_stream_entrega_os_pedacos_e_devolve_o_texto_inteiro(monkeypatch):
    capturado = _post_stream(monkeypatch, [
        {"message": {"role": "assistant", "content": "Machado "}, "done": False},
        {"message": {"role": "assistant", "content": "de Assis."}, "done": False},
        {"message": {"role": "assistant", "content": ""}, "done": True},
    ])
    pedacos = []
    r = ia_local.conversar_stream("P", "S", [{"type": "function"}], pedacos.append)

    assert pedacos == ["Machado ", "de Assis."]
    assert r == {"conteudo": "Machado de Assis.", "chamadas": []}
    assert capturado["json"]["stream"] is True and capturado["stream"] is True
    assert capturado["json"]["tools"] == [{"type": "function"}]
    assert capturado["json"]["keep_alive"] == "30m"


def test_stream_com_chamada_de_ferramenta_nao_entrega_texto(monkeypatch):
    _post_stream(monkeypatch, [
        {"message": {"role": "assistant", "content": "",
                     "tool_calls": [{"function": {"name": "criar_evento", "arguments": {"titulo": "Dentista"}}}]},
         "done": False},
        {"message": {"role": "assistant", "content": ""}, "done": True},
    ])
    pedacos = []
    r = ia_local.conversar_stream("P", "S", [], pedacos.append)
    assert pedacos == []
    assert r["chamadas"] == [{"nome": "criar_evento", "argumentos": {"titulo": "Dentista"}}]


def test_stream_que_vira_chamada_de_ferramenta_para_de_entregar_texto(monkeypatch):
    _post_stream(monkeypatch, [
        {"message": {"content": "Vou marcar. "}, "done": False},
        {"message": {"content": "", "tool_calls": [{"function": {"name": "criar_evento", "arguments": "{}"}}]},
         "done": False},
        {"message": {"content": "ignorado"}, "done": True},
    ])
    pedacos = []
    r = ia_local.conversar_stream("P", "S", [], pedacos.append)
    assert pedacos == ["Vou marcar. "]
    assert r["chamadas"][0]["nome"] == "criar_evento"


def test_stream_vazio_e_erro(monkeypatch):
    _post_stream(monkeypatch, [{"message": {"content": ""}, "done": True}])
    with pytest.raises(ia_local.ErroMotorIA):
        ia_local.conversar_stream("P", "S", [], lambda t: None)


def test_stream_com_linha_de_erro_do_ollama(monkeypatch):
    _post_stream(monkeypatch, [{"message": {"content": "a"}, "done": False}, {"error": "acabou a memória"}])
    with pytest.raises(ia_local.ErroMotorIA, match="acabou a memória"):
        ia_local.conversar_stream("P", "S", [], lambda t: None)


@pytest.mark.parametrize("status,erro", [(404, ia_local.ModeloNaoBaixado), (500, ia_local.ErroMotorIA)])
def test_stream_mapeia_status_http(monkeypatch, status, erro):
    _post_stream(monkeypatch, [], status_code=status)
    with pytest.raises(erro):
        ia_local.conversar_stream("P", "S", [], lambda t: None)


@pytest.mark.parametrize("falha,erro", [
    (requests.ConnectionError("x"), ia_local.OllamaIndisponivel),
    (requests.Timeout("x"), ia_local.TempoEsgotado),
])
def test_stream_mapeia_erros_de_rede(monkeypatch, falha, erro):
    _post_stream(monkeypatch, [], erro=falha)
    with pytest.raises(erro):
        ia_local.conversar_stream("P", "S", [], lambda t: None)


def test_stream_modelo_sem_tools_cai_no_caminho_sem_ferramentas(monkeypatch):
    chamadas = []

    def fake_post(url, json=None, timeout=None, stream=False, **kwargs):
        chamadas.append(json)
        if "tools" in json:
            return RespostaFalsa(status_code=400, corpo={"error": "qwen does not support tools"})
        return RespostaFalsa(linhas=[{"message": {"content": "oi"}, "done": True}])

    monkeypatch.setattr(ia_local.requests, "post", fake_post)
    pedacos = []
    r = ia_local.conversar_stream("P", "S", [{"type": "function"}], pedacos.append)
    assert r == {"conteudo": "oi", "chamadas": []}
    assert pedacos == ["oi"]
    assert "tools" not in chamadas[1]



def test_historico_vira_mensagens_entre_o_system_e_o_pedido(monkeypatch):
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": "ok"}}))
    historico = [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "olá"}]
    ia_local.conversar("P", "S", [], historico=historico)
    assert capturado["json"]["messages"] == [
        {"role": "system", "content": "S"},
        {"role": "user", "content": "oi"},
        {"role": "assistant", "content": "olá"},
        {"role": "user", "content": "P"},
    ]


def test_historico_no_stream_e_no_caminho_sem_tools(monkeypatch):
    enviados = []

    def fake_post(url, json=None, timeout=None, stream=False, **kwargs):
        enviados.append(json)
        if json.get("stream"):
            return RespostaFalsa(linhas=[{"message": {"content": "a"}, "done": True}])
        if "tools" in json:
            return RespostaFalsa(status_code=400, corpo={"error": "does not support tools"})
        return RespostaFalsa(corpo={"message": {"content": "b"}})

    monkeypatch.setattr(ia_local.requests, "post", fake_post)
    historico = [{"role": "user", "content": "oi"}]
    ia_local.conversar_stream("P", "S", [], lambda t: None, historico=historico)
    ia_local.conversar("P", "S", [{"type": "function"}], historico=historico)
    assert all(e["messages"][1] == {"role": "user", "content": "oi"} for e in enviados)


def test_stream_que_trava_no_meio_vira_tempo_esgotado(monkeypatch):
    from urllib3.exceptions import ReadTimeoutError
    erro = requests.ConnectionError(ReadTimeoutError(None, "/api/chat", "Read timed out."))
    _post_stream(monkeypatch, [{"message": {"content": "a"}, "done": False}, {}], erro=None)
    monkeypatch.setattr(RespostaFalsa, "iter_lines", lambda self: (_ for _ in ()).throw(erro))
    with pytest.raises(ia_local.TempoEsgotado):
        ia_local.conversar_stream("P", "S", [], lambda t: None)


def test_estado_resume_o_status_no_formato_da_camada(monkeypatch):
    _get_com_tags(monkeypatch, ["qwen3:4b-instruct"])
    assert ia_local.estado() == {"pronto": True, "rodando": True, "modelo": "qwen3:4b-instruct", "ferramentas": "sim"}
    config.set_setting("modelo_ollama", "qwen2.5:1.5b")
    assert ia_local.estado()["pronto"] is False

    monkeypatch.setattr(ia_local.requests, "get",
                        lambda url, timeout=None, **k: (_ for _ in ()).throw(requests.ConnectionError("recusada")))
    assert ia_local.estado() == {"pronto": False, "rodando": False, "modelo": "qwen2.5:1.5b", "ferramentas": "sim"}


# ---------- "pensar" desligado ----------

@pytest.mark.parametrize("chamar", [
    lambda: ia_local.perguntar("P", "S"),
    lambda: ia_local.conversar("P", "S", []),
    lambda: ia_local.perguntar_json("P", "S", {"type": "object"}, {"num_predict": 10}),
    lambda: ia_local.aquecer("S", []),
])
def test_toda_chamada_desliga_o_pensar(monkeypatch, chamar):
    """Sem GPU, um modelo que pensa gastaria a resposta inteira pensando."""
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo={"message": {"content": "{}"}}))
    chamar()
    assert capturado["json"]["think"] is False


def test_stream_desliga_o_pensar(monkeypatch):
    capturado = _post_stream(monkeypatch, [{"message": {"content": "oi"}, "done": True}])
    ia_local.conversar_stream("P", "S", [], lambda texto: None)
    assert capturado["json"]["think"] is False
