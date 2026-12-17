"""
Testes do orquestrador com o motor de IA local (Ollama) e o Claude opcional.
"""
import pytest

from app import (config, database, external_ai, i18n, ia_local, intent_router, memory, motor_claude, motor_ia, motor_openai,
                 orchestrator, self_critique)
from app.erros_motor import ChaveInvalida, ErroMotorIA, ModeloNaoBaixado, MotorIndisponivel, TempoEsgotado


@pytest.fixture(autouse=True)
def ambiente(banco_temporario, monkeypatch):
    guardadas = []
    monkeypatch.setattr(memory, "recall", lambda *a, **k: [])
    monkeypatch.setattr(memory, "remember", lambda texto, metadata=None, pergunta=None: guardadas.append(metadata) or "mem-1")
    monkeypatch.setattr(external_ai, "ask_external_ai", lambda *a, **k: pytest.fail("o Claude não pode ser chamado"))
    monkeypatch.setattr(motor_claude, "perguntar", lambda *a, **k: pytest.fail("o Claude não pode ser chamado"))
    config.set_setting("autocritica_ativa", "false")
    config.set_setting("roteamento_inteligente_ativo", "false")
    return guardadas


def _motor_responde(monkeypatch, texto="resposta do motor"):
    chamadas = []

    def fake(prompt, system=None, context=""):
        chamadas.append(prompt)
        return texto

    monkeypatch.setattr(motor_ia, "perguntar", fake)
    # O chat vai pelo conversar (com ferramentas) do adaptador do motor escolhido.
    for modulo in (ia_local, motor_openai, motor_claude):
        monkeypatch.setattr(modulo, "conversar",
                            lambda prompt, system, tools, historico=None: chamadas.append(prompt) or {"conteudo": texto, "chamadas": []})
    return chamadas


def _motor_falha(monkeypatch, erro):
    def fake(prompt, system=None, context=""):
        raise erro

    monkeypatch.setattr(motor_ia, "perguntar", fake)
    for modulo in (ia_local, motor_openai, motor_claude):
        monkeypatch.setattr(modulo, "conversar", lambda prompt, system, tools, historico=None: fake(prompt))


def test_resposta_do_ollama_e_local_com_source_ia_local(monkeypatch, ambiente):
    _motor_responde(monkeypatch)
    r = orchestrator.handle_command("quem descobriu o brasil?")
    assert (r["route"], r["source"]) == ("local", "ia_local")
    assert r["response"] == "resposta do motor"
    assert ambiente == []  # sem 👍, a resposta do modelo local não vai para a memória


def test_resposta_do_claude_continua_external(monkeypatch, ambiente):
    config.set_setting("motor_ia", "claude")
    _motor_responde(monkeypatch)
    r = orchestrator.handle_command("quem descobriu o brasil?")
    assert (r["route"], r["source"]) == ("external", "external")
    assert ambiente[0]["origem"] == "ia_externa"


def test_limite_diario_nao_bloqueia_ollama(monkeypatch):
    config.set_setting("limite_chamadas_externas_dia", "1")
    database.log_command("antes", "external", "r", source="external")
    _motor_responde(monkeypatch)
    r = orchestrator.handle_command("pergunta nova")
    assert r["source"] == "ia_local"


def test_limite_diario_continua_bloqueando_claude(monkeypatch):
    config.set_setting("motor_ia", "claude")
    config.set_setting("limite_chamadas_externas_dia", "1")
    database.log_command("antes", "external", "r", source="external")
    _motor_responde(monkeypatch)
    r = orchestrator.handle_command("pergunta nova")
    assert r["source"] == "limite_custo_atingido"


@pytest.mark.parametrize(
    "erro, chave",
    [
        (ia_local.OllamaIndisponivel("recusada"), "erro_motor_ollama_indisponivel"),
        (ia_local.ModeloNaoBaixado("404"), "erro_motor_modelo_nao_baixado"),
        (ia_local.TempoEsgotado("demorou"), "erro_motor_tempo_esgotado"),
        (ia_local.ErroMotorIA("vazio"), "erro_motor_generico"),
    ],
)
def test_erro_do_motor_tem_mensagem_propria_sem_chamar_claude(monkeypatch, erro, chave):
    _motor_falha(monkeypatch, erro)
    r = orchestrator.handle_command("pergunta qualquer")
    assert (r["route"], r["source"]) == ("local", "erro_motor")
    assert r["response"] == i18n.t(chave)
    assert any(e["endpoint"] == "orchestrator.motor" for e in database.get_recent_errors())


def test_falha_na_autocritica_entrega_rascunho(monkeypatch):
    config.set_setting("autocritica_ativa", "true")
    _motor_responde(monkeypatch, "rascunho")

    def critica_falha(*a, **k):
        raise ia_local.TempoEsgotado("demorou")

    monkeypatch.setattr(self_critique, "review_response", critica_falha)
    r = orchestrator.handle_command("pergunta qualquer")
    assert r["response"] == "rascunho"
    assert r["revisado_por_autocritica"] is False
    assert any(e["endpoint"] == "orchestrator.autocritica" for e in database.get_recent_errors())


def test_roteador_so_roda_depois_do_cache_e_da_memoria(monkeypatch):
    config.set_setting("roteamento_inteligente_ativo", "true")
    monkeypatch.setattr(memory, "recall", lambda *a, **k: [{"id": "m1", "text": "já sei", "distance": 0.01}])
    monkeypatch.setattr(intent_router, "classificar_intencao", lambda *a, **k: pytest.fail("o roteador rodou antes da memória"))
    r = orchestrator.handle_command("pergunta que a memória sabe")
    assert r["source"] == "memory_hit"


def test_roteador_ainda_roda_quando_memoria_nao_sabe(monkeypatch):
    config.set_setting("roteamento_inteligente_ativo", "true")
    monkeypatch.setattr(
        intent_router,
        "classificar_intencao",
        lambda texto: {"intencao": "config_set", "chave": "nome", "valor": "Jarvis"},
    )
    r = orchestrator.handle_command("pode trocar seu nome pra Jarvis?")
    assert r["source"] == "config_set_ia"
    assert config.get_setting("nome") == "Jarvis"


def test_regex_de_config_continua_antes_de_tudo(monkeypatch):
    monkeypatch.setattr(motor_ia, "perguntar", lambda *a, **k: pytest.fail("o motor não deveria ser chamado"))
    r = orchestrator.handle_command("configure nome para Jarvis")
    assert r["source"] == "config_set"


def test_comando_motor_ia_invalido_responde_sem_500(monkeypatch):
    r = orchestrator.handle_command("configure motor_ia para gpt")
    assert (r["route"], r["source"]) == ("local", "config_invalida")
    assert "ollama" in r["response"] and "claude" in r["response"]
    assert config.get_setting("motor_ia") == "ollama"


def test_comando_motor_ia_maiusculo_funciona(monkeypatch):
    r = orchestrator.handle_command("configure motor_ia para Claude")
    assert r["source"] == "config_set"
    assert config.get_setting("motor_ia") == "claude"


def _contextos_enviados(monkeypatch):
    # Com o Ollama o contexto vai montado dentro do prompt de ia_local.conversar.
    contextos = []

    def fake(prompt, system, tools, historico=None):
        contextos.append(prompt)
        return {"conteudo": "resposta do motor", "chamadas": []}

    monkeypatch.setattr(ia_local, "conversar", fake)
    return contextos


def _memorias(monkeypatch, *itens):
    monkeypatch.setattr(
        memory,
        "recall",
        lambda *a, **k: [{"id": f"m{i}", "text": t, "distance": d} for i, (t, d) in enumerate(itens)],
    )


def test_memoria_sem_relacao_nao_vai_para_o_contexto(monkeypatch):
    # Teste manual de 2026-12-04: o modelo de 3B respondia sobre a "lista de
    # tarefas" quando a pergunta era sobre arroz (distância ~0.88).
    _memorias(monkeypatch, ("lista diária de tarefas", 0.88))
    chamadas = _contextos_enviados(monkeypatch)
    orchestrator.handle_command("como faço arroz soltinho?")
    assert "lista diária de tarefas" not in chamadas[0]


def test_memoria_relacionada_continua_no_contexto(monkeypatch):
    _memorias(monkeypatch, ("ovo cozido: 10 minutos", 0.23), ("lista diária de tarefas", 0.81))
    chamadas = _contextos_enviados(monkeypatch)
    orchestrator.handle_command("quanto tempo deixo o ovo na água?")
    assert "ovo cozido: 10 minutos" in chamadas[0]
    assert "lista diária de tarefas" not in chamadas[0]


def test_limiar_de_contexto_e_configuravel(monkeypatch):
    config.set_setting("limiar_contexto_memoria", "0.9")
    _memorias(monkeypatch, ("lista diária de tarefas", 0.88))
    chamadas = _contextos_enviados(monkeypatch)
    orchestrator.handle_command("como faço arroz soltinho?")
    assert "lista diária de tarefas" in chamadas[0]


def test_claude_sem_chave_diz_o_que_fazer_em_vez_de_tente_de_novo(monkeypatch):
    # Teste manual de 2026-12-09: respondia "tente novamente em alguns
    # instantes", o que nunca resolve quando falta a chave.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    config.set_setting("motor_ia", "claude")
    chamadas = _motor_responde(monkeypatch)
    r = orchestrator.handle_command("quem pintou a mona lisa?")
    assert r["source"] == "claude_sem_chave"
    assert r["response"] == i18n.t("claude_sem_chave_resposta")
    assert "motor_ia" in r["response"] and "ollama" in r["response"]
    assert chamadas == []


@pytest.mark.parametrize("texto", ["configure MOTOR_IA para claude", "Configure Motor_IA para claude"])
def test_chave_de_configuracao_em_maiusculas_altera_a_chave_certa(texto):
    r = orchestrator.handle_command(texto)
    assert r["source"] == "config_set"
    assert config.get_setting("motor_ia") == "claude"
    assert "MOTOR_IA" not in config.get_all_settings()
    assert "Motor_IA" not in config.get_all_settings()


def test_leitura_de_configuracao_em_maiusculas_le_a_chave_certa():
    r = orchestrator.handle_command("qual a configuração MOTOR_IA")
    assert "ollama" in r["response"]


def _espioes(monkeypatch):
    chamados = []
    monkeypatch.setattr(
        self_critique, "review_response",
        lambda texto, rascunho, context="": chamados.append("autocritica") or {"final_response": rascunho, "revisado": False},
    )
    monkeypatch.setattr(
        intent_router, "classificar_intencao",
        lambda texto: chamados.append("roteador") or {"intencao": "outro"},
    )
    return chamados


def test_auto_desliga_autocritica_e_roteador_com_ollama(monkeypatch):
    # Teste manual de 2026-12-04/09: 52–126 s por pergunta com os dois ligados
    # num PC sem GPU (critério do spec: 30 s, decisão 8).
    config.set_setting("autocritica_ativa", "auto")
    config.set_setting("roteamento_inteligente_ativo", "auto")
    chamados = _espioes(monkeypatch)
    _motor_responde(monkeypatch)
    r = orchestrator.handle_command("quem descobriu o brasil?")
    assert r["source"] == "ia_local"
    assert chamados == []


def test_auto_mantem_autocritica_e_roteador_com_claude(monkeypatch):
    config.set_setting("motor_ia", "claude")
    config.set_setting("autocritica_ativa", "auto")
    config.set_setting("roteamento_inteligente_ativo", "auto")
    chamados = _espioes(monkeypatch)
    _motor_responde(monkeypatch)
    orchestrator.handle_command("quem descobriu o brasil?")
    assert chamados == ["roteador", "autocritica"]


def test_true_forca_autocritica_e_roteador_com_ollama(monkeypatch):
    config.set_setting("autocritica_ativa", "true")
    config.set_setting("roteamento_inteligente_ativo", "true")
    chamados = _espioes(monkeypatch)
    _motor_responde(monkeypatch)
    orchestrator.handle_command("quem descobriu o brasil?")
    assert chamados == ["roteador", "autocritica"]


def test_motor_local_nunca_chama_claude_em_falha(monkeypatch):
    config.set_setting("motor_ia", "openai_compativel")
    monkeypatch.setattr(external_ai, "get_client", lambda: pytest.fail("o Claude não pode ser chamado"))

    def falha(prompt, system, tools, historico=None):
        raise MotorIndisponivel("recusada")

    monkeypatch.setattr(motor_openai, "conversar", falha)
    r = orchestrator.handle_command("pergunta qualquer", "c1")
    assert (r["route"], r["source"]) == ("local", "erro_motor")
    assert r["response"] == i18n.t("erro_motor_servidor_indisponivel")


@pytest.mark.parametrize("motor", ["ollama", "openai_compativel"])
def test_resposta_de_motor_local_nao_vai_para_memoria_sem_joinha(monkeypatch, ambiente, motor):
    from app import response_cache
    config.set_setting("motor_ia", motor)
    monkeypatch.setattr(external_ai, "get_client", lambda: pytest.fail("o Claude não pode ser chamado"))
    _motor_responde(monkeypatch)
    r = orchestrator.handle_command("quem descobriu o brasil?", "c1")
    assert (r["route"], r["source"]) == ("local", "ia_local")
    assert ambiente == []
    assert response_cache.get_cached("quem descobriu o brasil?") is None


def test_limite_diario_nao_bloqueia_openai_compativel(monkeypatch):
    config.set_setting("motor_ia", "openai_compativel")
    config.set_setting("limite_chamadas_externas_dia", "1")
    database.log_command("antes", "external", "r", source="external")
    _motor_responde(monkeypatch)
    assert orchestrator.handle_command("pergunta nova")["source"] == "ia_local"


def test_log_guarda_o_modelo_do_motor_escolhido(monkeypatch):
    config.set_setting("motor_ia", "openai_compativel")
    config.set_setting("openai_modelo", "llama-3.2-3b")
    monkeypatch.setattr(motor_openai.requests, "get", lambda *a, **k: pytest.fail("o log não vai à rede"))
    _motor_responde(monkeypatch)
    r = orchestrator.handle_command("pergunta nova")
    with database.get_connection() as conn:
        linha = conn.execute("SELECT modelo FROM command_log WHERE id = ?", (r["command_id"],)).fetchone()
    assert linha[0] == "llama-3.2-3b"


@pytest.mark.parametrize("motor, erro, chave", [
    ("ollama", MotorIndisponivel("x"), "erro_motor_ollama_indisponivel"),
    ("ollama", ModeloNaoBaixado("x"), "erro_motor_modelo_nao_baixado"),
    ("ollama", TempoEsgotado("x"), "erro_motor_tempo_esgotado"),
    ("ollama", ChaveInvalida("x"), "erro_motor_chave_invalida"),
    ("ollama", ErroMotorIA("x"), "erro_motor_generico"),
    ("openai_compativel", MotorIndisponivel("x"), "erro_motor_servidor_indisponivel"),
    ("openai_compativel", ModeloNaoBaixado("x"), "erro_motor_modelo_nao_encontrado_servidor"),
    ("openai_compativel", TempoEsgotado("x"), "erro_motor_tempo_esgotado_servidor"),
    ("openai_compativel", ChaveInvalida("x"), "erro_motor_chave_invalida"),
    ("openai_compativel", ErroMotorIA("x"), "erro_motor_generico_servidor"),
    ("claude", MotorIndisponivel("x"), "erro_motor_claude_indisponivel"),
    ("claude", ModeloNaoBaixado("x"), "erro_motor_modelo_claude_invalido"),
    ("claude", TempoEsgotado("x"), "erro_motor_tempo_esgotado_claude"),
    ("claude", ChaveInvalida("x"), "erro_motor_chave_invalida"),
    ("claude", ErroMotorIA("x"), "erro_motor_generico_claude"),
])
def test_mensagem_de_erro_por_motor(motor, erro, chave):
    assert orchestrator.mensagem_erro_motor(erro, motor) == i18n.t(chave)
    config.set_setting("motor_ia", motor)
    assert orchestrator.mensagem_erro_motor(erro) == i18n.t(chave)


@pytest.mark.parametrize("chave", ["erro_motor_tempo_esgotado_servidor", "erro_motor_tempo_esgotado_claude",
                                   "erro_motor_generico_servidor", "erro_motor_generico_claude",
                                   "erro_motor_modelo_nao_encontrado_servidor", "erro_motor_modelo_claude_invalido"])
@pytest.mark.parametrize("idioma", ["pt-BR", "en"])
def test_mensagens_de_outros_motores_nao_citam_o_ollama(chave, idioma):
    texto = i18n.MENSAGENS[idioma][chave]
    assert "modelo_ollama" not in texto and "Ollama" not in texto


def test_textos_do_ollama_nao_mudaram():
    assert i18n.t("erro_motor_tempo_esgotado") == (
        "O modelo local demorou demais para responder. Tente uma pergunta mais curta ou um modelo menor "
        "(configuração modelo_ollama).")
    assert i18n.t("erro_motor_modelo_nao_baixado") == (
        "O modelo de IA ainda não foi baixado. Abra o painel do Zane para baixar.")
    assert i18n.t("erro_motor_generico") == "O modelo local falhou ao responder. Veja os detalhes em Diagnóstico."
