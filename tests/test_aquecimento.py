"""
Aquecimento do modelo local: o orquestrador pede ao Ollama para carregar o
modelo e ler o prefixo fixo (system + ferramentas) em segundo plano, no boot
do backend e quando o motor ou o modelo mudam.
"""
import threading

import pytest

from app import config, ferramentas, ia_local, orchestrator


@pytest.fixture(autouse=True)
def _banco(banco_temporario, monkeypatch):
    monkeypatch.delenv("ZANE_AQUECER_MODELO", raising=False)


def _capturar_aquecer(monkeypatch):
    chamadas = []
    feito = threading.Event()

    def fake(system, tools):
        chamadas.append((system, tools))
        feito.set()
        return True

    monkeypatch.setattr(ia_local, "aquecer", fake)
    return chamadas, feito


def test_aquece_com_ollama_usando_o_mesmo_prefixo_do_chat(monkeypatch):
    chamadas, feito = _capturar_aquecer(monkeypatch)
    orchestrator.aquecer_motor_em_segundo_plano()
    assert feito.wait(2)
    system, tools = chamadas[0]
    assert tools == orchestrator.ferramentas_do_chat()
    assert system == orchestrator.system_chat()


def test_nao_aquece_com_claude(monkeypatch):
    config.set_setting("motor_ia", "claude")
    chamadas, feito = _capturar_aquecer(monkeypatch)
    orchestrator.aquecer_motor_em_segundo_plano()
    assert not feito.wait(0.3)
    assert chamadas == []


def test_desligado_pela_variavel_de_ambiente(monkeypatch):
    monkeypatch.setenv("ZANE_AQUECER_MODELO", "0")
    chamadas, feito = _capturar_aquecer(monkeypatch)
    orchestrator.aquecer_motor_em_segundo_plano()
    assert not feito.wait(0.3)


def test_erro_no_aquecimento_nao_propaga(monkeypatch):
    feito = threading.Event()

    def explode(system, tools):
        feito.set()
        raise RuntimeError("boom")

    monkeypatch.setattr(ia_local, "aquecer", explode)
    orchestrator.aquecer_motor_em_segundo_plano()  # não levanta
    assert feito.wait(2)


@pytest.mark.parametrize("chave,valor", [("motor_ia", "ollama"), ("modelo_ollama", "qwen2.5:1.5b"), ("nome", "Jarvis")])
def test_trocar_motor_ou_modelo_pelo_chat_aquece_de_novo(monkeypatch, chave, valor):
    chamadas, feito = _capturar_aquecer(monkeypatch)
    orchestrator.handle_command(f"configure {chave} para {valor}")
    assert feito.wait(2)


def test_outra_configuracao_nao_aquece(monkeypatch):
    chamadas, feito = _capturar_aquecer(monkeypatch)
    orchestrator.handle_command("configure cache_ttl_minutos para 30")
    assert not feito.wait(0.3)
