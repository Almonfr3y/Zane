"""
Testes do adaptador compatível com OpenAI (app/motor_openai.py).

Nenhum servidor é chamado de verdade: requests.post e requests.get são simulados.
"""
import json

import pytest
import requests

from app import config, motor_openai
from app.erros_motor import (ChaveInvalida, ErroMotorIA, ModeloNaoBaixado, MotorIndisponivel, RespostaVazia,
                             TempoEsgotado)

URL = "http://localhost:1234/v1"
FERRAMENTA = {"type": "function", "function": {"name": "criar_evento", "description": "d",
                                               "parameters": {"type": "object", "properties": {}}}}


class RespostaFalsa:
    def __init__(self, status_code=200, corpo=None, linhas=None):
        self.status_code = status_code
        self._corpo = corpo if corpo is not None else {}
        self.text = json.dumps(self._corpo)
        self._linhas = linhas or []

    def json(self):
        return self._corpo

    def iter_lines(self):
        for linha in self._linhas:
            yield linha.encode("utf-8") if isinstance(linha, str) else json.dumps(linha).encode("utf-8")

    def close(self):
        pass


def _completion(content=None, tool_calls=None):
    mensagem = {"role": "assistant", "content": content}
    if tool_calls is not None:
        mensagem["tool_calls"] = tool_calls
    return {"choices": [{"message": mensagem}]}


def _chamada(nome, argumentos):
    return {"id": "c1", "type": "function", "function": {"name": nome, "arguments": argumentos}}


@pytest.fixture(autouse=True)
def estado_limpo(banco_temporario, monkeypatch):
    monkeypatch.delenv("OPENAI_COMPAT_API_KEY", raising=False)
    config.set_setting("openai_modelo", "modelo-x")


def _post_que_captura(monkeypatch, resposta):
    capturado = {}

    def fake_post(url, json=None, timeout=None, **kwargs):
        capturado.update(url=url, json=json, timeout=timeout, **kwargs)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    monkeypatch.setattr(motor_openai.requests, "post", fake_post)
    return capturado


def test_perguntar_devolve_texto(monkeypatch):
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo=_completion(" oi ")))

    assert motor_openai.perguntar("P", "S", [{"role": "user", "content": "antes"}]) == "oi"

    assert capturado["url"] == URL + "/chat/completions"
    corpo = capturado["json"]
    assert corpo["model"] == "modelo-x"
    assert corpo["max_tokens"] == 1024
    assert "tools" not in corpo
    assert corpo["messages"] == [{"role": "system", "content": "S"}, {"role": "user", "content": "antes"},
                                 {"role": "user", "content": "P"}]
    assert capturado["timeout"] == (5, 300)


def test_perguntar_vazio_levanta_resposta_vazia(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(corpo=_completion("  ")))
    with pytest.raises(RespostaVazia):
        motor_openai.perguntar("P", "S")


def test_perguntar_json_manda_response_format_e_le_json(monkeypatch):
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo=_completion('{"a": 1}')))
    esquema = {"type": "object", "properties": {"a": {"type": "integer"}}}

    assert motor_openai.perguntar_json("P", "S", esquema, {"num_predict": 5}) == {"a": 1}

    assert capturado["json"]["response_format"] == {"type": "json_schema",
                                                    "json_schema": {"name": "resposta", "schema": esquema}}


def test_perguntar_json_invalido_levanta_erro(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(corpo=_completion('{"a": ')))
    with pytest.raises(ErroMotorIA):
        motor_openai.perguntar_json("P", "S", {}, {})


def test_conversar_le_tool_calls_com_argumentos_em_texto(monkeypatch):
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(
        corpo=_completion(None, [_chamada("criar_evento", '{"titulo": "Dentista"}')])))

    resultado = motor_openai.conversar("P", "S", [FERRAMENTA])

    assert resultado == {"conteudo": "", "chamadas": [{"nome": "criar_evento", "argumentos": {"titulo": "Dentista"}}]}
    assert capturado["json"]["tools"] == [FERRAMENTA]


def test_argumentos_invalidos_viram_dict_vazio(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(
        corpo=_completion(None, [_chamada("criar_evento", "{quebrado"), _chamada("outra", "[1]")])))

    resultado = motor_openai.conversar("P", "S", [FERRAMENTA])

    assert resultado["chamadas"] == [{"nome": "criar_evento", "argumentos": {}}, {"nome": "outra", "argumentos": {}}]


def test_sem_ferramentas_nao_manda_tools(monkeypatch):
    config.set_setting("openai_ferramentas", "nao")
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo=_completion("texto")))

    assert motor_openai.conversar("P", "S", [FERRAMENTA]) == {"conteudo": "texto", "chamadas": []}
    assert "tools" not in capturado["json"]


def test_400_com_tools_repete_sem_ferramentas_e_nao_grava(monkeypatch):
    corpos = []

    def fake_post(url, json=None, timeout=None, **kwargs):
        corpos.append(json)
        if "tools" in json:
            return RespostaFalsa(400, {"error": "tools not supported"})
        return RespostaFalsa(corpo=_completion("texto"))

    monkeypatch.setattr(motor_openai.requests, "post", fake_post)

    assert motor_openai.conversar("P", "S", [FERRAMENTA]) == {"conteudo": "texto", "chamadas": []}
    assert len(corpos) == 2 and "tools" not in corpos[1]
    assert config.get_setting("openai_ferramentas", "") == ""


def test_stream_entrega_texto_e_junta_tool_call_em_pedacos(monkeypatch):
    def delta(**d):
        return "data: " + json.dumps({"choices": [{"delta": d}]})

    linhas = [
        delta(content="Olá "),
        "",
        delta(content="mundo"),
        delta(tool_calls=[{"index": 0, "id": "c1", "function": {"name": "criar_evento", "arguments": '{"titu'}}]),
        delta(content="ignorado"),
        delta(tool_calls=[{"index": 0, "function": {"arguments": 'lo": "X"}'}}]),
        "data: [DONE]",
    ]
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(linhas=linhas))
    recebido = []

    resultado = motor_openai.conversar_stream("P", "S", [FERRAMENTA], recebido.append)

    assert recebido == ["Olá ", "mundo"]
    assert resultado == {"conteudo": "Olá mundo",
                         "chamadas": [{"nome": "criar_evento", "argumentos": {"titulo": "X"}}]}
    assert capturado["json"]["stream"] is True
    assert capturado["stream"] is True


def test_stream_vazio_levanta_resposta_vazia(monkeypatch):
    _post_que_captura(monkeypatch, RespostaFalsa(linhas=["data: [DONE]"]))
    with pytest.raises(RespostaVazia):
        motor_openai.conversar_stream("P", "S", [FERRAMENTA], lambda t: None)


def test_chave_vai_no_cabecalho_so_se_existir(monkeypatch):
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(corpo=_completion("ok")))
    motor_openai.perguntar("P", "S")
    assert "Authorization" not in (capturado["headers"] or {})

    monkeypatch.setenv("OPENAI_COMPAT_API_KEY", "segredo")
    motor_openai.perguntar("P", "S")
    assert capturado["headers"]["Authorization"] == "Bearer segredo"


@pytest.mark.parametrize("falha, esperado", [
    (requests.ConnectionError("fora"), MotorIndisponivel),
    (requests.Timeout("lento"), TempoEsgotado),
    (RespostaFalsa(401, {"error": "x"}), ChaveInvalida),
    (RespostaFalsa(403, {"error": "x"}), ChaveInvalida),
    (RespostaFalsa(404, {"error": "x"}), ModeloNaoBaixado),
    (RespostaFalsa(500, {"error": "x"}), ErroMotorIA),
])
def test_erros_mapeados(monkeypatch, falha, esperado):
    _post_que_captura(monkeypatch, falha)
    with pytest.raises(esperado):
        motor_openai.perguntar("P", "S")
    with pytest.raises(esperado):
        motor_openai.conversar_stream("P", "S", [FERRAMENTA], lambda t: None)


def test_aquecer_nao_faz_requisicao(monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("não deveria chamar a rede")

    monkeypatch.setattr(motor_openai.requests, "post", proibido)
    monkeypatch.setattr(motor_openai.requests, "get", proibido)
    assert motor_openai.aquecer("S", [FERRAMENTA]) is False


def _get_com_modelos(monkeypatch, ids, status=200):
    capturado = {}

    def fake_get(url, timeout=None, **kwargs):
        capturado.update(url=url, timeout=timeout, **kwargs)
        return RespostaFalsa(status, {"data": [{"id": i} for i in ids]})

    monkeypatch.setattr(motor_openai.requests, "get", fake_get)
    return capturado


def test_listar_modelos(monkeypatch):
    capturado = _get_com_modelos(monkeypatch, ["a", "b"])
    assert motor_openai.listar_modelos() == ["a", "b"]
    assert capturado["url"] == URL + "/models"
    assert capturado["timeout"] == (2, 2)


def test_estado_pronto_e_nao_pronto(monkeypatch):
    config.set_setting("openai_ferramentas", "sim")
    _get_com_modelos(monkeypatch, ["modelo-x"])
    assert motor_openai.estado() == {"pronto": True, "rodando": True, "modelo": "modelo-x", "ferramentas": "sim"}

    _get_com_modelos(monkeypatch, ["outro"])
    assert motor_openai.estado()["pronto"] is False
    assert motor_openai.estado()["rodando"] is True

    config.set_setting("openai_modelo", "")
    _get_com_modelos(monkeypatch, [""])
    assert motor_openai.estado()["pronto"] is False


def test_estado_nunca_lanca(monkeypatch):
    def fora(*a, **k):
        raise requests.ConnectionError("fora")

    monkeypatch.setattr(motor_openai.requests, "get", fora)
    assert motor_openai.estado() == {"pronto": False, "rodando": False, "modelo": "modelo-x", "ferramentas": ""}


def test_testar_ferramentas_grava_sim_e_nao(monkeypatch):
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(
        corpo=_completion(None, [_chamada("teste_zane", "{}")])))
    assert motor_openai.testar_ferramentas() is True
    assert config.get_setting("openai_ferramentas") == "sim"
    assert capturado["json"]["tools"][0]["function"]["name"] == "teste_zane"
    assert capturado["json"]["messages"][-1]["content"] == "Chame a ferramenta teste_zane."

    _post_que_captura(monkeypatch, RespostaFalsa(corpo=_completion("não sei")))
    assert motor_openai.testar_ferramentas() is False
    assert config.get_setting("openai_ferramentas") == "nao"


def test_testar_ferramentas_testa_mesmo_com_nao_gravado(monkeypatch):
    config.set_setting("openai_ferramentas", "nao")
    capturado = _post_que_captura(monkeypatch, RespostaFalsa(
        corpo=_completion(None, [_chamada("teste_zane", "{}")])))
    assert motor_openai.testar_ferramentas() is True
    assert "tools" in capturado["json"]


def test_testar_ferramentas_servidor_fora_nao_grava(monkeypatch):
    config.set_setting("openai_ferramentas", "sim")
    _post_que_captura(monkeypatch, requests.ConnectionError("fora"))
    with pytest.raises(MotorIndisponivel):
        motor_openai.testar_ferramentas()
    assert config.get_setting("openai_ferramentas") == "sim"


def test_testar_ferramentas_sem_modelo_escolhido_nao_grava(monkeypatch):
    config.set_setting("openai_modelo", "")
    config.set_setting("openai_ferramentas", "sim")
    monkeypatch.setattr(motor_openai.requests, "post", lambda *a, **k: pytest.fail("não testa sem modelo"))
    with pytest.raises(motor_openai.SemModeloEscolhido):
        motor_openai.testar_ferramentas()
    assert config.get_setting("openai_ferramentas") == "sim"
