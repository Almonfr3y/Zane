"""Fonte de consulta no chat: trecho na mensagem, linha da fonte, cache e memória."""
import json

import pytest

from app import (config, external_ai, fonte_consulta, ia_local, memory, motor_claude, motor_ia, orchestrator,
                 response_cache, self_critique, self_improvement)
from app.database import get_command_log

PERGUNTA = "Quem escreveu Dom Casmurro?"
TRECHO = {"titulo": "Dom Casmurro", "texto": "Dom Casmurro é um romance de Machado de Assis, publicado em 1899.",
          "url": "/fonte/artigo/Dom_Casmurro", "tipo": "offline"}
FONTE = {"titulo": "Dom Casmurro", "url": "/fonte/artigo/Dom_Casmurro", "tipo": "offline"}


@pytest.fixture(autouse=True)
def ambiente(banco_temporario, monkeypatch):
    guardadas = []
    monkeypatch.setattr(memory, "recall", lambda *a, **k: [])
    monkeypatch.setattr(memory, "ids_da_pergunta", lambda *a, **k: [])
    monkeypatch.setattr(memory, "remember",
                        lambda texto, metadata=None, pergunta=None: guardadas.append((texto, metadata)) or "m1")
    monkeypatch.setattr(external_ai, "get_client", lambda: pytest.fail("o Claude não pode ser chamado"))
    monkeypatch.setattr(motor_ia, "perguntar", lambda *a, **k: pytest.fail("o chat usa conversar"))
    monkeypatch.setattr(fonte_consulta, "consultar", lambda texto: [TRECHO])
    config.set_setting("autocritica_ativa", "false")
    config.set_setting("roteamento_inteligente_ativo", "false")
    return guardadas


@pytest.fixture
def modelo(monkeypatch):
    estado = {"resposta": {"conteudo": "Foi Machado de Assis.", "chamadas": []}, "chamadas": []}

    def conversar(prompt, system, tools, historico=None):
        estado["chamadas"].append({"prompt": prompt, "system": system})
        return estado["resposta"]

    monkeypatch.setattr(ia_local, "conversar", conversar)
    return estado


def test_trecho_entra_na_mensagem_e_nao_no_system(modelo):
    orchestrator.handle_command(PERGUNTA)
    chamada = modelo["chamadas"][0]
    assert "Machado de Assis" in chamada["prompt"] and "[Dom Casmurro]" in chamada["prompt"]
    assert chamada["system"] == orchestrator.system_chat()
    assert "Machado" not in chamada["system"]


def test_resposta_que_usou_o_trecho_tem_fonte(modelo):
    assert orchestrator.handle_command(PERGUNTA)["fonte"] == FONTE


def test_resposta_que_ignorou_o_trecho_nao_tem_fonte(modelo):
    modelo["resposta"] = {"conteudo": "Não sei.", "chamadas": []}
    assert orchestrator.handle_command(PERGUNTA).get("fonte") is None


def test_criterio_roda_depois_da_autocritica(modelo, monkeypatch):
    config.set_setting("autocritica_ativa", "true")
    monkeypatch.setattr(self_critique, "review_response",
                        lambda *a, **k: {"final_response": "Não sei.", "revisado": True})
    assert orchestrator.handle_command(PERGUNTA).get("fonte") is None


def test_ferramenta_continua_funcionando_com_trecho(modelo):
    modelo["resposta"] = {"conteudo": "", "chamadas": [{"nome": "ver_resumo_emails", "argumentos": {}}]}
    resultado = orchestrator.handle_command(PERGUNTA)
    assert resultado["source"] != "erro_externo"
    assert resultado.get("fonte") is None


def test_modelo_local_com_fonte_nao_vai_para_cache_nem_memoria(modelo, ambiente):
    orchestrator.handle_command(PERGUNTA)
    assert ambiente == []
    assert response_cache.get_cached(PERGUNTA) is None


def test_fonte_fica_no_registro_do_comando(modelo):
    resultado = orchestrator.handle_command(PERGUNTA)
    assert json.loads(get_command_log(resultado["command_id"])["fonte"]) == FONTE


def test_claude_grava_fonte_no_cache_e_na_memoria(ambiente, monkeypatch):
    config.set_setting("motor_ia", "claude")
    monkeypatch.setattr(external_ai, "chave_configurada", lambda: True)
    monkeypatch.setattr(motor_claude, "conversar",
                        lambda prompt, system, tools, historico=None: {"conteudo": "Foi Machado de Assis.",
                                                                        "chamadas": []})
    resultado = orchestrator.handle_command(PERGUNTA)
    assert resultado["fonte"] == FONTE
    assert response_cache.get_cached(PERGUNTA)["metadata"]["fonte"] == FONTE
    _, metadados = ambiente[0]
    assert (metadados["fonte_titulo"], metadados["fonte_url"], metadados["fonte_tipo"]) == (
        "Dom Casmurro", "/fonte/artigo/Dom_Casmurro", "offline")


def test_cache_devolve_a_fonte():
    response_cache.set_cached(PERGUNTA, "Foi Machado de Assis.", metadata={"fonte": FONTE})
    assert orchestrator.handle_command(PERGUNTA)["fonte"] == FONTE


def test_memoria_devolve_a_fonte(monkeypatch):
    monkeypatch.setattr(memory, "recall", lambda *a, **k: [{
        "id": "m9", "text": "Foi Machado de Assis.", "pergunta": PERGUNTA, "distance": 0.01,
        "metadata": {"fonte_titulo": "Dom Casmurro", "fonte_url": "/fonte/artigo/Dom_Casmurro",
                     "fonte_tipo": "offline"}}])
    resultado = orchestrator.handle_command(PERGUNTA)
    assert resultado["source"] == "memory_hit"
    assert resultado["fonte"] == FONTE


def test_feedback_positivo_grava_fonte(modelo, ambiente):
    resultado = orchestrator.handle_command(PERGUNTA)
    self_improvement.record_feedback(resultado["command_id"], 1)
    _, metadados = ambiente[0]
    assert metadados["fonte_titulo"] == "Dom Casmurro"
    assert response_cache.get_cached(PERGUNTA)["metadata"]["fonte"] == FONTE
