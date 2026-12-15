"""
Testes do roteamento de intenção mais inteligente (app/intent_router.py)
e sua integração como fallback no orquestrador, quando a regex não
reconhece o comando.
"""
import json
import pytest

from app import intent_router, config, ia_local, orchestrator, motor_ia, memory


@pytest.fixture(autouse=True)
def memoria_vetorial_isolada(monkeypatch, banco_temporario):
    monkeypatch.setattr(memory, "recall", lambda *a, **k: [])
    monkeypatch.setattr(memory, "remember", lambda *a, **k: None)
    # Os testes deste arquivo exercitam o roteador; no padrão "auto" ele
    # fica desligado com o Ollama (ver test_motor_ia).
    config.set_setting("roteamento_inteligente_ativo", "true")


def _mock_classificacao(monkeypatch, retorno_json: str):
    chamadas = []

    def fake_ask(prompt, system=None, context=""):
        chamadas.append(prompt)
        return retorno_json

    monkeypatch.setattr(motor_ia, "perguntar", fake_ask)
    return chamadas


# ---------- Unitários: classificar_intencao ----------

def test_classifica_config_set_com_chave_valida(banco_temporario, monkeypatch):
    _mock_classificacao(monkeypatch, json.dumps({"intencao": "config_set", "chave": "nome", "valor": "Jarvis"}))
    resultado = intent_router.classificar_intencao("pode trocar o nome pra Jarvis?")
    assert resultado == {"intencao": "config_set", "chave": "nome", "valor": "Jarvis"}


def test_classifica_config_get_com_chave_valida(banco_temporario, monkeypatch):
    _mock_classificacao(monkeypatch, json.dumps({"intencao": "config_get", "chave": "idioma", "valor": None}))
    resultado = intent_router.classificar_intencao("em que lingua voce ta configurado?")
    assert resultado["intencao"] == "config_get"
    assert resultado["chave"] == "idioma"


def test_chave_inexistente_e_tratada_como_pergunta(banco_temporario, monkeypatch):
    """Mesmo que a IA hallucine uma chave que não existe, o Zane não age sobre ela."""
    _mock_classificacao(monkeypatch, json.dumps({"intencao": "config_set", "chave": "chave_que_nao_existe", "valor": "x"}))
    resultado = intent_router.classificar_intencao("algo ambíguo")
    assert resultado == {"intencao": "pergunta", "chave": None, "valor": None}


def test_resposta_nao_json_e_tratada_como_pergunta_sem_quebrar(banco_temporario, monkeypatch):
    _mock_classificacao(monkeypatch, "isso não é JSON de forma alguma")
    resultado = intent_router.classificar_intencao("qualquer coisa")
    assert resultado == {"intencao": "pergunta", "chave": None, "valor": None}


def test_falha_de_rede_e_tratada_como_pergunta_sem_quebrar(banco_temporario, monkeypatch):
    def fake_ask_com_erro(*a, **k):
        raise ConnectionError("rede fora do ar")
    monkeypatch.setattr(motor_ia, "perguntar", fake_ask_com_erro)
    resultado = intent_router.classificar_intencao("qualquer coisa")
    assert resultado == {"intencao": "pergunta", "chave": None, "valor": None}


def test_classificacao_e_cacheada_sem_repetir_chamada(banco_temporario, monkeypatch):
    chamadas = _mock_classificacao(monkeypatch, json.dumps({"intencao": "config_set", "chave": "nome", "valor": "Jarvis"}))
    intent_router.classificar_intencao("pode trocar o nome pra Jarvis?")
    intent_router.classificar_intencao("pode trocar o nome pra Jarvis?")
    assert len(chamadas) == 1  # a segunda veio do cache, não chamou a IA de novo


def test_cache_e_por_texto_normalizado(banco_temporario, monkeypatch):
    chamadas = _mock_classificacao(monkeypatch, json.dumps({"intencao": "config_set", "chave": "nome", "valor": "Jarvis"}))
    intent_router.classificar_intencao("Pode trocar o nome pra Jarvis?")
    intent_router.classificar_intencao("pode trocar o nome pra jarvis?")
    assert len(chamadas) == 1


def test_cache_desativado_quando_ttl_zero(banco_temporario, monkeypatch):
    config.set_setting("cache_ttl_minutos", "0")
    chamadas = _mock_classificacao(monkeypatch, json.dumps({"intencao": "pergunta", "chave": None, "valor": None}))
    intent_router.classificar_intencao("mesma pergunta")
    intent_router.classificar_intencao("mesma pergunta")
    assert len(chamadas) == 2  # sem cache, chamou duas vezes


# ---------- Integração com o orquestrador ----------

def test_orquestrador_aplica_config_set_via_classificacao(banco_temporario, monkeypatch):
    """'pode trocar o nome pra Jarvis?' não bate com a regex, mas a IA reconhece a intenção."""
    _mock_classificacao(monkeypatch, json.dumps({"intencao": "config_set", "chave": "nome", "valor": "Jarvis"}))
    resultado = orchestrator.handle_command("pode trocar o nome pra Jarvis?")
    assert resultado["source"] == "config_set_ia"
    assert config.get_setting("nome") == "Jarvis"


def test_orquestrador_aplica_config_get_via_classificacao(banco_temporario, monkeypatch):
    config.set_setting("idioma", "en")
    _mock_classificacao(monkeypatch, json.dumps({"intencao": "config_get", "chave": "idioma", "valor": None}))
    resultado = orchestrator.handle_command("em que idioma voce esta configurado?")
    assert resultado["source"] == "config_get_ia"
    assert "en" in resultado["response"]


def test_pergunta_normal_nao_e_afetada_pela_classificacao(banco_temporario, monkeypatch):
    """Uma pergunta real (não comando de config) classificada como 'pergunta' segue o fluxo normal."""
    chamadas_externas = []

    def fake_ask(prompt, system=None, context=""):
        if "intencao" in (system or ""):
            return json.dumps({"intencao": "pergunta", "chave": None, "valor": None})
        chamadas_externas.append(prompt)
        return "resposta normal da IA externa"

    monkeypatch.setattr(motor_ia, "perguntar", fake_ask)
    # Com o Ollama a pergunta normal vai por ia_local.conversar (com ferramentas).
    monkeypatch.setattr(
        ia_local, "conversar",
        lambda prompt, system, tools, historico=None: chamadas_externas.append(prompt) or {"conteudo": "resposta normal", "chamadas": []},
    )
    config.set_setting("autocritica_ativa", "false")
    config.set_setting("pesquisa_web_ativa", "false")

    resultado = orchestrator.handle_command("qual é a capital da França?")
    assert resultado["source"] == "ia_local"
    assert len(chamadas_externas) == 1


def test_roteamento_desativado_nunca_chama_classificacao(banco_temporario, monkeypatch):
    config.set_setting("roteamento_inteligente_ativo", "false")
    config.set_setting("usar_ia_externa", "false")

    chamou = {"valor": False}

    def fake_ask(*a, **k):
        chamou["valor"] = True
        return json.dumps({"intencao": "pergunta", "chave": None, "valor": None})

    monkeypatch.setattr(motor_ia, "perguntar", fake_ask)
    orchestrator.handle_command("frase qualquer que nao bate com a regex")
    assert chamou["valor"] is False
