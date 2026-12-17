"""
Testes do módulo de i18n (app/i18n.py) e sua integração com o
orquestrador, IA externa, auto-crítica e pesquisa web.
"""
import pytest

from app import i18n, config, orchestrator, external_ai, ia_local, memory, motor_ia


# ---------- Normalização de locale ----------

@pytest.mark.parametrize("valor,esperado", [
    ("pt-BR", "pt-BR"),
    ("pt", "pt-BR"),
    ("PT-br", "pt-BR"),
    ("português", "pt-BR"),
    ("Portuguese", "pt-BR"),
    ("en", "en"),
    ("EN", "en"),
    ("english", "en"),
    ("inglês", "en"),
    ("", "pt-BR"),
    ("algo-nao-reconhecido", "pt-BR"),
])
def test_normalizar_locale(valor, esperado):
    assert i18n.normalizar_locale(valor) == esperado


def test_locale_atual_le_configuracao(banco_temporario):
    config.set_setting("idioma", "english")
    assert i18n.locale_atual() == "en"


def test_locale_atual_usa_padrao_se_nao_configurado(banco_temporario):
    # ensure_defaults já roda no banco_temporario e define 'pt-BR'
    assert i18n.locale_atual() == "pt-BR"


# ---------- Tradução de mensagens ----------

def test_traducao_pt_br():
    texto = i18n.t("config_set_resposta", locale="pt-BR", key="idioma", value="en")
    assert texto == "Configuração 'idioma' atualizada para 'en'."


def test_traducao_en():
    texto = i18n.t("config_set_resposta", locale="en", key="idioma", value="en")
    assert texto == "Setting 'idioma' updated to 'en'."


def test_chave_inexistente_nao_quebra():
    assert i18n.t("chave_que_nao_existe", locale="en") == "[chave_que_nao_existe]"


def test_locale_nao_suportado_cai_para_pt_br():
    # mesmo pedindo um locale "es" (não implementado), não deve lançar erro
    texto = i18n.t("no_route_resposta", locale="es")
    assert texto == i18n.MENSAGENS["pt-BR"]["no_route_resposta"]


# ---------- Integração com o orquestrador ----------

@pytest.fixture(autouse=True)
def memoria_vetorial_isolada(monkeypatch, banco_temporario):
    monkeypatch.setattr(memory, "recall", lambda *a, **k: [])
    monkeypatch.setattr(memory, "remember", lambda *a, **k: None)
    # Estes testes são sobre TRADUÇÃO de mensagens, não sobre o roteamento
    # de intenção (que tem sua própria suíte) - desativa para nenhum deles
    # depender de rede/chamada real à IA externa por acidente.
    config.set_setting("roteamento_inteligente_ativo", "false")


def test_resposta_de_configuracao_respeita_idioma_configurado(banco_temporario):
    config.set_setting("idioma", "en")
    resultado = orchestrator.handle_command("configure nome para Jarvis")
    assert "updated to" in resultado["response"]


def test_comando_de_configuracao_em_ingles_e_reconhecido(banco_temporario):
    """Antes desta funcionalidade, só comandos com verbos em português eram reconhecidos."""
    config.set_setting("idioma", "en")
    resultado = orchestrator.handle_command("set nome to JarvisEN")
    assert resultado["source"] == "config_set"
    assert "JarvisEN" in resultado["response"]


def test_pergunta_de_configuracao_em_ingles_e_reconhecida(banco_temporario):
    config.set_setting("idioma", "en")
    resultado = orchestrator.handle_command("what is the setting idioma")
    assert resultado["source"] == "config_get"


def test_no_route_respeita_idioma(banco_temporario):
    config.set_setting("idioma", "en")
    config.set_setting("usar_ia_externa", "false")
    resultado = orchestrator.handle_command("any question")
    assert resultado["response"] == i18n.MENSAGENS["en"]["no_route_resposta"]


def test_external_ai_usa_prompt_padrao_no_idioma_configurado(banco_temporario, monkeypatch):
    """
    O fallback 'system or i18n.t(...)' vive dentro de ask_external_ai - testamos
    aqui mockando só o cliente Anthropic, não a função inteira, para que essa
    lógica de fato execute.
    """
    capturado = {}

    class FakeBlock:
        type = "text"
        text = "resposta"

    class FakeMessage:
        content = [FakeBlock()]
        stop_reason = "end_turn"

    class FakeMessages:
        def create(self, **kwargs):
            capturado.update(kwargs)
            return FakeMessage()

    class FakeBeta:
        messages = FakeMessages()

    class FakeClient:
        beta = FakeBeta()

    monkeypatch.setattr(external_ai, "_client", FakeClient())
    monkeypatch.setattr(external_ai, "get_client", lambda: FakeClient())

    config.set_setting("idioma", "en")
    external_ai.ask_external_ai("alguma tarefa")
    assert capturado["system"] == i18n.MENSAGENS["en"]["external_ai_system_padrao"]

    config.set_setting("idioma", "pt-BR")
    external_ai.ask_external_ai("alguma tarefa")
    assert capturado["system"] == i18n.MENSAGENS["pt-BR"]["external_ai_system_padrao"]


def test_trocar_idioma_em_runtime_muda_resposta_imediatamente(banco_temporario):
    config.set_setting("idioma", "pt-BR")
    r1 = orchestrator.handle_command("configure nome para A")
    assert "atualizada para" in r1["response"]

    config.set_setting("idioma", "en")
    r2 = orchestrator.handle_command("configure nome para B")
    assert "updated to" in r2["response"]


def test_prompt_de_autocritica_respeita_idioma_via_orquestrador(banco_temporario, monkeypatch):
    """A auto-crítica passa o system prompt explicitamente, então pode ser
    verificada mesmo mockando ask_external_ai por completo."""
    chamadas = []

    def fake_ask(prompt, system=None, context=""):
        chamadas.append(system)
        return "resposta da IA externa"

    monkeypatch.setattr(motor_ia, "perguntar", fake_ask)
    # Com o Ollama o rascunho vai por ia_local.conversar; só a auto-crítica usa perguntar.
    monkeypatch.setattr(ia_local, "conversar",
                        lambda prompt, system, tools, historico=None: {"conteudo": "rascunho", "chamadas": []})
    config.set_setting("idioma", "en")
    config.set_setting("autocritica_ativa", "true")
    config.set_setting("pesquisa_web_ativa", "false")
    config.set_setting("roteamento_inteligente_ativo", "false")

    orchestrator.handle_command("pergunta que vai para a IA externa, com auto-critica")

    # o rascunho foi por conversar; a única chamada a perguntar é a da auto-crítica
    assert chamadas[0] == i18n.MENSAGENS["en"]["critique_system_prompt"]
