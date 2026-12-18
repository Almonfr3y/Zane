"""
Testes do adaptador do Claude (app/motor_claude.py).

Nenhuma chamada real: o cliente da Anthropic é substituído por um falso em
`external_ai.get_client`.
"""
import json
from types import SimpleNamespace as NS

import anthropic
import httpx
import pytest

from app import external_ai, motor_claude
from app.erros_motor import (ChaveInvalida, ErroMotorIA, ModeloNaoBaixado, MotorIndisponivel, RespostaVazia,
                             TempoEsgotado)

FERRAMENTA = {"type": "function", "function": {"name": "criar_evento", "description": "Cria um evento",
                                               "parameters": {"type": "object", "properties": {"titulo": {"type": "string"}}}}}


def _texto(t):
    return NS(type="text", text=t)


def _uso(nome, entrada):
    return NS(type="tool_use", name=nome, input=entrada)


def _mensagem(*blocos, stop_reason="end_turn"):
    return NS(content=list(blocos), stop_reason=stop_reason)


class FluxoFalso:
    def __init__(self, eventos, final):
        self._eventos, self._final = eventos, final

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        return iter(self._eventos)

    def get_final_message(self):
        return self._final


class ClienteFalso:
    def __init__(self, resposta=None, fluxo=None, erro=None):
        self.chamadas = []
        self._resposta, self._fluxo, self._erro = resposta, fluxo, erro
        self.beta = NS(messages=NS(create=self._create, stream=self._stream))

    def _create(self, **kwargs):
        self.chamadas.append(kwargs)
        if self._erro:
            raise self._erro
        return self._resposta

    def _stream(self, **kwargs):
        self.chamadas.append(kwargs)
        if self._erro:
            raise self._erro
        return self._fluxo


@pytest.fixture
def usar_cliente(monkeypatch):
    def usar(cliente):
        monkeypatch.setattr(external_ai, "get_client", lambda: cliente)
        return cliente
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    return usar


def _inicio(tipo):
    return NS(type="content_block_start", content_block=NS(type=tipo))


def _delta(texto):
    return NS(type="content_block_delta", delta=NS(type="text_delta", text=texto))


def test_converter_ferramentas():
    assert motor_claude.converter_ferramentas([FERRAMENTA]) == [{
        "name": "criar_evento", "description": "Cria um evento",
        "input_schema": {"type": "object", "properties": {"titulo": {"type": "string"}}},
    }]
    assert motor_claude.converter_ferramentas([FERRAMENTA], streaming=True)[0]["eager_input_streaming"] is True


def test_conversar_devolve_chamada_de_ferramenta(usar_cliente):
    cliente = usar_cliente(ClienteFalso(_mensagem(
        NS(type="thinking", thinking="hmm"), _texto("Vou criar."), _uso("criar_evento", {"titulo": "X"}))))
    r = motor_claude.conversar("crie X", "sys", [FERRAMENTA])
    assert r == {"conteudo": "Vou criar.", "chamadas": [{"nome": "criar_evento", "argumentos": {"titulo": "X"}}]}
    assert cliente.chamadas[0]["tools"][0]["name"] == "criar_evento"
    assert "eager_input_streaming" not in cliente.chamadas[0]["tools"][0]


def test_argumentos_que_nao_sao_dict_viram_vazio(usar_cliente):
    usar_cliente(ClienteFalso(_mensagem(_uso("criar_evento", "lixo"))))
    assert motor_claude.conversar("p", "s", [FERRAMENTA])["chamadas"] == [{"nome": "criar_evento", "argumentos": {}}]


def test_conversar_sem_tool_choice_forcado(usar_cliente):
    cliente = usar_cliente(ClienteFalso(_mensagem(_texto("ok"))))
    motor_claude.conversar("p", "s", [FERRAMENTA])
    corpo = cliente.chamadas[0]
    assert "tool_choice" not in corpo and "thinking" not in corpo and "temperature" not in corpo


def test_manda_fallbacks_default(usar_cliente):
    cliente = usar_cliente(ClienteFalso(_mensagem(_texto("ok"))))
    motor_claude.perguntar("p", "s")
    corpo = cliente.chamadas[0]
    assert corpo["betas"] == ["server-side-fallback-2026-07-01"]
    assert corpo["fallbacks"] == "default"
    assert corpo["max_tokens"] == 16000


def test_historico_vai_sem_system_em_messages(usar_cliente):
    cliente = usar_cliente(ClienteFalso(_mensagem(_texto("ok"))))
    historico = [{"role": "system", "content": "não"}, {"role": "user", "content": "oi"},
                 {"role": "assistant", "content": "olá"}]
    motor_claude.perguntar("e agora?", "SYS", historico)
    corpo = cliente.chamadas[0]
    assert corpo["system"] == "SYS"
    assert corpo["messages"] == [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "olá"},
                                 {"role": "user", "content": "e agora?"}]


def test_perguntar_json_usa_output_config(usar_cliente):
    cliente = usar_cliente(ClienteFalso(_mensagem(_texto('{"a": 1}'))))
    esquema = {"type": "object", "properties": {"a": {"type": "integer"}}}
    assert motor_claude.perguntar_json("p", "s", esquema, {"temperature": 0}) == {"a": 1}
    assert cliente.chamadas[0]["output_config"] == {"format": {"type": "json_schema", "schema": {
        **esquema, "additionalProperties": False}}}


def test_perguntar_json_manda_esquema_estrito_em_todo_objeto(usar_cliente):
    from app import redator_email
    cliente = usar_cliente(ClienteFalso(_mensagem(_texto('{"assunto": "a", "corpo": "b"}'))))
    motor_claude.perguntar_json("p", "s", redator_email.ESQUEMA, {})
    esquema = cliente.chamadas[0]["output_config"]["format"]["schema"]
    assert esquema["additionalProperties"] is False
    assert "additionalProperties" not in redator_email.ESQUEMA  # o original não muda

    aninhado = {"type": "object", "properties": {"x": {"type": "object", "properties": {"y": {"type": "string"}}}}}
    motor_claude.perguntar_json("p", "s", aninhado, {})
    enviado = cliente.chamadas[1]["output_config"]["format"]["schema"]
    assert enviado["properties"]["x"]["additionalProperties"] is False


def test_perguntar_json_invalido_vira_erro(usar_cliente):
    usar_cliente(ClienteFalso(_mensagem(_texto("{incompleto"))))
    with pytest.raises(ErroMotorIA):
        motor_claude.perguntar_json("p", "s", {"type": "object", "properties": {}}, {})


def test_perguntar_vazio_levanta_resposta_vazia(usar_cliente):
    usar_cliente(ClienteFalso(_mensagem(NS(type="thinking", thinking="x"))))
    with pytest.raises(RespostaVazia):
        motor_claude.perguntar("p", "s")


def test_stream_para_de_entregar_texto_quando_chega_ferramenta(usar_cliente):
    final = _mensagem(_texto("Vou criar."), _uso("criar_evento", {"titulo": "X"}))
    eventos = [_inicio("text"), _delta("Vou "), _delta("criar."), _inicio("tool_use"),
               NS(type="content_block_delta", delta=NS(type="input_json_delta", partial_json="{}")),
               _delta("texto depois da ferramenta")]
    cliente = usar_cliente(ClienteFalso(fluxo=FluxoFalso(eventos, final)))
    recebidos = []
    r = motor_claude.conversar_stream("p", "s", [FERRAMENTA], recebidos.append)
    assert recebidos == ["Vou ", "criar."]
    assert r == {"conteudo": "Vou criar.", "chamadas": [{"nome": "criar_evento", "argumentos": {"titulo": "X"}}]}
    assert cliente.chamadas[0]["max_tokens"] == 64000
    assert cliente.chamadas[0]["tools"][0]["eager_input_streaming"] is True
    assert "tool_choice" not in cliente.chamadas[0]


def test_recusa_vira_erro(usar_cliente):
    usar_cliente(ClienteFalso(_mensagem(_texto("não"), stop_reason="refusal")))
    with pytest.raises(ErroMotorIA, match="recusou"):
        motor_claude.perguntar("p", "s")
    usar_cliente(ClienteFalso(fluxo=FluxoFalso([], _mensagem(stop_reason="refusal"))))
    with pytest.raises(ErroMotorIA, match="recusou"):
        motor_claude.conversar_stream("p", "s", [], lambda t: None)


_REQ = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def _status(classe, codigo):
    return classe("erro", response=httpx.Response(codigo, request=_REQ), body=None)


@pytest.mark.parametrize("erro, esperado", [
    (anthropic.APIConnectionError(request=_REQ), MotorIndisponivel),
    (anthropic.APITimeoutError(request=_REQ), TempoEsgotado),
    (_status(anthropic.AuthenticationError, 401), ChaveInvalida),
    (_status(anthropic.PermissionDeniedError, 403), ChaveInvalida),
    (_status(anthropic.NotFoundError, 404), ModeloNaoBaixado),
    (_status(anthropic.InternalServerError, 500), ErroMotorIA),
])
def test_erros_mapeados(usar_cliente, erro, esperado):
    usar_cliente(ClienteFalso(erro=erro))
    with pytest.raises(esperado) as e:
        motor_claude.perguntar("p", "s")
    assert type(e.value) is esperado
    with pytest.raises(esperado) as e:
        motor_claude.conversar_stream("p", "s", [], lambda t: None)
    assert type(e.value) is esperado


def test_modelo_padrao_e_opus_5_5_e_respeita_env(usar_cliente, monkeypatch):
    cliente = usar_cliente(ClienteFalso(_mensagem(_texto("ok"))))
    motor_claude.perguntar("p", "s")
    assert cliente.chamadas[0]["model"] == "claude-opus-5-5"
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-outro")
    motor_claude.perguntar("p", "s")
    assert cliente.chamadas[1]["model"] == "claude-outro"
    assert motor_claude.listar_modelos() == ["claude-outro"]


def test_estado_aquecer_e_chave_ausente(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    monkeypatch.setattr(external_ai, "chave_configurada", lambda: True)
    assert motor_claude.estado() == {"pronto": True, "modelo": "claude-opus-5-5", "ferramentas": "sim"}
    assert motor_claude.aquecer("s", []) is False

    def sem_chave():
        raise RuntimeError("ANTHROPIC_API_KEY não configurada")

    monkeypatch.setattr(external_ai, "get_client", sem_chave)
    with pytest.raises(ChaveInvalida):
        motor_claude.perguntar("p", "s")


def test_historico_comeca_pelo_usuario_e_sem_turnos_vazios(usar_cliente):
    # A API da Anthropic exige que a primeira mensagem seja do usuário.
    cliente = usar_cliente(ClienteFalso(_mensagem(_texto("ok"))))
    historico = [{"role": "assistant", "content": "Olá! Em que posso ajudar?"}, {"role": "assistant", "content": "?"},
                 {"role": "user", "content": "oi"}, {"role": "assistant", "content": ""},
                 {"role": "user", "content": "  "}, {"role": "assistant", "content": "olá"}]
    motor_claude.perguntar("e agora?", "SYS", historico)
    assert cliente.chamadas[0]["messages"] == [{"role": "user", "content": "oi"},
                                               {"role": "assistant", "content": "olá"},
                                               {"role": "user", "content": "e agora?"}]


class FluxoQueQuebra(FluxoFalso):
    """O SDK levanta ValueError quando o JSON parcial de uma ferramenta não fecha."""

    def __iter__(self):
        yield _inicio("tool_use")
        raise ValueError("Unable to parse tool parameter JSON from model")


def test_stream_json_de_ferramenta_quebrado_vira_erro_do_motor(usar_cliente):
    cliente = usar_cliente(ClienteFalso(fluxo=FluxoQueQuebra([], None)))
    with pytest.raises(ErroMotorIA):
        motor_claude.conversar_stream("p", "s", [FERRAMENTA], lambda t: None)
    assert cliente.chamadas[0]["tools"][0]["eager_input_streaming"] is True


def test_cliente_da_anthropic_tem_timeout_de_300s(monkeypatch):
    criados = []
    monkeypatch.setattr(external_ai, "_client", None)
    monkeypatch.setattr(external_ai, "Anthropic", lambda **k: criados.append(k) or object())
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-teste")
    external_ai.get_client()
    assert criados == [{"api_key": "sk-teste", "timeout": 300}]
