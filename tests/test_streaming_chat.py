"""
Streaming do chat: o texto chega ao painel aos pedaços enquanto o modelo
escreve (rota /command/stream, NDJSON), em qualquer motor. Atalhos,
ferramentas e auto-crítica entregam só o pedaço final. Motores sempre
simulados.
"""
import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import config, external_ai, google_agenda, ia_local, licensing, memory, motor_claude, orchestrator, rate_limit

HEADERS = {"X-API-Key": "chave-stream-teste"}


@pytest.fixture(autouse=True)
def ambiente(banco_temporario, monkeypatch):
    monkeypatch.setattr(memory, "recall", lambda *a, **k: [])
    monkeypatch.setattr(memory, "remember", lambda *a, **k: "m1")
    monkeypatch.setattr(external_ai, "ask_external_ai", lambda *a, **k: pytest.fail("o Claude não pode ser chamado"))
    monkeypatch.setattr(motor_claude, "perguntar", lambda *a, **k: pytest.fail("o Claude não pode ser chamado"))
    monkeypatch.setattr(ia_local, "conversar", lambda *a, **k: pytest.fail("com streaming o chat usa conversar_stream"))
    config.set_setting("autocritica_ativa", "false")
    config.set_setting("roteamento_inteligente_ativo", "false")


@pytest.fixture
def modelo(monkeypatch):
    """`estado["pedacos"]`: texto em pedaços; `estado["chamadas"]`: tool calls."""
    estado = {"pedacos": ["Machado ", "de Assis."], "chamadas": [], "prompts": []}

    def conversar_stream(prompt, system, tools, ao_receber, historico=None):
        estado["prompts"].append(prompt)
        for p in estado["pedacos"]:
            ao_receber(p)
        return {"conteudo": "".join(estado["pedacos"]), "chamadas": estado["chamadas"]}

    monkeypatch.setattr(ia_local, "conversar_stream", conversar_stream)
    return estado


@pytest.fixture
def cliente(monkeypatch):
    monkeypatch.setattr(licensing, "verificar_licenca_do_ambiente",
                        lambda: {"valida": True, "motivo": "ok", "cliente": "t", "expira_em": None})
    monkeypatch.setenv("API_KEY", HEADERS["X-API-Key"])
    from app import main
    rate_limit._historico.clear()
    with TestClient(main.app) as c:
        yield c
    rate_limit._historico.clear()


def _linhas(resposta):
    return [json.loads(l) for l in resposta.text.splitlines() if l.strip()]


# ---------- orquestrador ----------

def test_orquestrador_entrega_os_pedacos_ao_callback(modelo):
    recebidos = []
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?", ao_receber=recebidos.append)
    assert recebidos == ["Machado ", "de Assis."]
    assert r["source"] == "ia_local" and r["response"] == "Machado de Assis."


def test_sem_callback_continua_sem_streaming(monkeypatch):
    monkeypatch.setattr(ia_local, "conversar", lambda p, s, t, historico=None: {"conteudo": "ok", "chamadas": []})
    monkeypatch.setattr(ia_local, "conversar_stream", lambda *a, **k: pytest.fail("sem callback não transmite"))
    assert orchestrator.handle_command("oi")["response"] == "ok"


def test_com_autocritica_ligada_nao_transmite_o_rascunho(monkeypatch):
    config.set_setting("autocritica_ativa", "true")
    monkeypatch.setattr(ia_local, "conversar", lambda p, s, t, historico=None: {"conteudo": "rascunho", "chamadas": []})
    monkeypatch.setattr(ia_local, "conversar_stream", lambda *a, **k: pytest.fail("rascunho não pode aparecer"))
    from app import self_critique
    monkeypatch.setattr(self_critique, "review_response",
                        lambda *a, **k: {"final_response": "revisada", "revisado": True})
    recebidos = []
    r = orchestrator.handle_command("oi", ao_receber=recebidos.append)
    assert recebidos == [] and r["response"] == "revisada"


# ---------- rota /command/stream ----------

def test_rota_manda_pedacos_e_o_final_com_o_mesmo_json_do_command(cliente, modelo):
    r = cliente.post("/command/stream", headers=HEADERS, json={"text": "Quem escreveu Dom Casmurro?"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/x-ndjson")
    linhas = _linhas(r)
    assert linhas[:2] == [{"tipo": "pedaco", "texto": "Machado "}, {"tipo": "pedaco", "texto": "de Assis."}]
    fim = linhas[-1]
    assert fim["tipo"] == "fim"
    assert fim["resultado"]["response"] == "Machado de Assis."
    assert fim["resultado"]["source"] == "ia_local"
    assert fim["resultado"]["command_id"] > 0
    assert fim["resultado"]["conversation_id"]
    assert len(linhas) == 3


def test_atalho_de_configuracao_so_manda_o_final(cliente, modelo):
    linhas = _linhas(cliente.post("/command/stream", headers=HEADERS, json={"text": "configure nome para Jarvis"}))
    assert [l["tipo"] for l in linhas] == ["fim"]
    assert linhas[0]["resultado"]["source"] == "config_set"


def test_ferramenta_so_manda_o_final_com_a_acao_pendente(cliente, modelo, monkeypatch):
    monkeypatch.setattr(google_agenda, "criar_evento", lambda ev: {"id": "g1", "link": "x"})
    inicio = (datetime.now().astimezone() + timedelta(days=2)).replace(hour=15, minute=0, second=0, microsecond=0)
    modelo["pedacos"] = []
    modelo["chamadas"] = [{"nome": "criar_evento", "argumentos": {"titulo": "Dentista", "inicio": inicio.isoformat()}}]
    linhas = _linhas(cliente.post("/command/stream", headers=HEADERS,
                                  json={"text": "marca dentista daqui a 2 dias às 15h", "conversation_id": "c1"}))
    assert [l["tipo"] for l in linhas] == ["fim"]
    assert linhas[0]["resultado"]["source"] == "acao_proposta"
    assert linhas[0]["resultado"]["acao_pendente"]["id"]


def test_erro_do_motor_vira_resposta_final_de_erro(cliente, monkeypatch):
    def falha(*a, **k):
        raise ia_local.OllamaIndisponivel("recusada")

    monkeypatch.setattr(ia_local, "conversar_stream", falha)
    linhas = _linhas(cliente.post("/command/stream", headers=HEADERS, json={"text": "oi"}))
    assert [l["tipo"] for l in linhas] == ["fim"]
    assert linhas[0]["resultado"]["source"] == "erro_motor"


def test_excecao_inesperada_vira_linha_de_erro(cliente, monkeypatch):
    monkeypatch.setattr(orchestrator, "handle_command", lambda *a, **k: 1 / 0)
    linhas = _linhas(cliente.post("/command/stream", headers=HEADERS, json={"text": "oi"}))
    assert linhas[-1]["tipo"] == "erro"
    assert "ZeroDivisionError" not in linhas[-1]["detail"]  # sem detalhe interno para o painel


def test_texto_vazio_responde_400(cliente):
    assert cliente.post("/command/stream", headers=HEADERS, json={"text": "  "}).status_code == 400


def test_exige_a_chave_da_api(cliente):
    assert cliente.post("/command/stream", json={"text": "oi"}).status_code == 401


def test_com_claude_tambem_transmite_aos_pedacos(cliente, monkeypatch):
    config.set_setting("motor_ia", "claude")
    monkeypatch.setattr(external_ai, "chave_configurada", lambda: True)
    monkeypatch.setattr(ia_local, "conversar_stream", lambda *a, **k: pytest.fail("o motor escolhido é o Claude"))

    def conversar_stream(prompt, system, tools, ao_receber, historico=None):
        ao_receber("do ")
        ao_receber("claude")
        return {"conteudo": "do claude", "chamadas": []}

    monkeypatch.setattr(motor_claude, "conversar_stream", conversar_stream)
    linhas = _linhas(cliente.post("/command/stream", headers=HEADERS, json={"text": "oi"}))
    assert [l["tipo"] for l in linhas] == ["pedaco", "pedaco", "fim"]
    assert linhas[-1]["resultado"]["response"] == "do claude"
    assert linhas[-1]["resultado"]["source"] == "external"


def test_trabalho_que_nunca_termina_vira_erro_em_vez_de_pendurar(cliente, monkeypatch):
    import threading
    from app import main
    trava = threading.Event()
    monkeypatch.setattr(main, "TIMEOUT_STREAM_S", 0.3)
    monkeypatch.setattr(orchestrator, "handle_command", lambda *a, **k: trava.wait(5))
    linhas = _linhas(cliente.post("/command/stream", headers=HEADERS, json={"text": "oi"}))
    trava.set()
    assert linhas[-1]["tipo"] == "erro"
