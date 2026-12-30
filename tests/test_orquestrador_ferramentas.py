"""
Testes das ferramentas no orquestrador: resumo dos e-mails e proposta de
evento com confirmação no chat. Ollama, Gmail e Google sempre simulados.
"""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import (acoes, config, conversation, external_ai, ferramentas, gmail_imap, google_agenda, i18n,
                 ia_local, licensing, memory, motor_claude, motor_ia, motor_openai, orchestrator, rate_limit, registro_treino, relogio, response_cache,
                 resumo_email, voice, web_research)
from app.database import get_connection

HEADERS = {"X-API-Key": "chave-ferramentas-teste"}


@pytest.fixture(autouse=True)
def ambiente(banco_temporario, monkeypatch):
    guardadas = []
    monkeypatch.setattr(memory, "recall", lambda *a, **k: [])
    monkeypatch.setattr(memory, "remember", lambda texto, metadata=None, pergunta=None: guardadas.append(texto) or "m1")
    monkeypatch.setattr(external_ai, "ask_external_ai", lambda *a, **k: pytest.fail("o Claude não pode ser chamado"))
    monkeypatch.setattr(motor_claude, "perguntar", lambda *a, **k: pytest.fail("o Claude não pode ser chamado"))
    monkeypatch.setattr(external_ai, "get_client", lambda: pytest.fail("o Claude não pode ser chamado"))
    monkeypatch.setattr(motor_ia, "perguntar", lambda *a, **k: pytest.fail("o chat usa conversar"))
    config.set_setting("autocritica_ativa", "false")
    config.set_setting("roteamento_inteligente_ativo", "false")
    return guardadas


@pytest.fixture
def modelo(monkeypatch):
    """Ollama simulado: `estado["resposta"]` é o que o próximo conversar devolve."""
    estado = {"resposta": {"conteudo": "resposta do modelo", "chamadas": []}, "chamadas": []}

    def conversar(prompt, system, tools, historico=None):
        estado["chamadas"].append({"prompt": prompt, "system": system, "tools": tools, "historico": historico})
        r = estado["resposta"]
        return r(prompt) if callable(r) else r

    monkeypatch.setattr(ia_local, "conversar", conversar)
    return estado


@pytest.fixture
def eventos_criados(monkeypatch):
    criados = []

    def criar(evento):
        criados.append(evento)
        return {"id": "g1", "link": "https://calendar.google.com/e/g1"}

    monkeypatch.setattr(google_agenda, "criar_evento", criar)
    return criados


def _daqui_a(dias=2, hora=15):
    agora = datetime.now().astimezone()
    return (agora + timedelta(days=dias)).replace(hour=hora, minute=0, second=0, microsecond=0)


def _chamada_evento(inicio=None, titulo="Dentista"):
    inicio = inicio or _daqui_a()
    return {"conteudo": "", "chamadas": [{"nome": "criar_evento",
                                          "argumentos": {"titulo": titulo, "inicio": inicio.isoformat()}}]}


CHAMADA_RESUMO = {"conteudo": "", "chamadas": [{"nome": "ver_resumo_emails", "argumentos": {}}]}


def _registros_treino():
    registro_treino.init_table()
    with get_connection() as conn:
        return [dict(l) for l in conn.execute("SELECT * FROM registro_treino ORDER BY id").fetchall()]


def _resumo_salvo(monkeypatch):
    monkeypatch.setattr(gmail_imap, "configurado", lambda: True)
    resumo_email._salvar("ok", itens=[{"remetente": "Banco X", "assunto": "Fatura", "data": "2026-12-09",
                                       "resumo": "SEGREDO-DO-EMAIL vence dia 15"}])
    return resumo_email.formatar(resumo_email.ultimo())


# ---------- proposta e confirmação ----------

def test_pedido_de_evento_vira_proposta_sem_criar(modelo, eventos_criados):
    modelo["resposta"] = _chamada_evento()
    r = orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    assert r["source"] == "acao_proposta" and r["acao_pendente"]["id"]
    assert "Dentista" in r["response"] and "Dentista" in r["acao_pendente"]["descricao"]
    assert eventos_criados == []
    assert acoes.pendente_mais_recente("c1")["id"] == r["acao_pendente"]["id"]
    reg = _registros_treino()
    assert [(x["ferramenta"], x["valido"], x["desfecho"]) for x in reg] == [("criar_evento", 1, "pendente")]


@pytest.mark.parametrize("texto", ["sim", "Sim!", "confirma.", "OK", "pode criar"])
def test_sim_digitado_confirma_e_cria_uma_vez(modelo, eventos_criados, texto):
    modelo["resposta"] = _chamada_evento()
    orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    r = orchestrator.handle_command(texto, "c1")
    assert r["source"] == "acao_confirmada"
    assert "calendar.google.com/e/g1" in r["response"]
    assert len(eventos_criados) == 1 and len(modelo["chamadas"]) == 1
    assert "acao_pendente" not in r or r["acao_pendente"] is None
    assert _registros_treino()[0]["desfecho"] == "confirmado"

    # Sem ação pendente, um novo "sim" segue o fluxo normal e não cria nada.
    modelo["resposta"] = {"conteudo": "sim o quê?", "chamadas": []}
    r2 = orchestrator.handle_command(texto, "c1")
    assert r2["source"] == "ia_local" and len(eventos_criados) == 1


@pytest.mark.parametrize("texto", ["não", "Nao", "cancela!", "n"])
def test_nao_digitado_cancela(modelo, eventos_criados, texto):
    modelo["resposta"] = _chamada_evento()
    orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    r = orchestrator.handle_command(texto, "c1")
    assert r["source"] == "acao_cancelada" and r["response"] == i18n.t("acao_cancelada")
    assert eventos_criados == [] and acoes.pendente_mais_recente("c1") is None
    assert _registros_treino()[0]["desfecho"] == "cancelado"


def test_sim_por_voz_nao_confirma(modelo, eventos_criados):
    modelo["resposta"] = _chamada_evento()
    orchestrator.handle_command("marca dentista sexta às 15h", "c1", origem="voz")
    r = orchestrator.handle_command("sim", "c1", origem="voz")
    assert r["source"] == "confirmar_por_voz" and r["response"] == i18n.t("confirmar_por_voz")
    assert eventos_criados == [] and acoes.pendente_mais_recente("c1") is not None
    assert len(modelo["chamadas"]) == 1


def test_sim_sem_acao_pendente_segue_o_fluxo_normal(modelo, eventos_criados):
    r = orchestrator.handle_command("sim", "c1")
    assert r["source"] == "ia_local" and r["response"] == "resposta do modelo"
    assert len(modelo["chamadas"]) == 1 and eventos_criados == []


def test_sim_depois_de_expirar_nao_cria_evento(modelo, eventos_criados, monkeypatch):
    # A ação vencida não é mais "pendente" (pendente_mais_recente a ignora):
    # o "sim" digitado segue o fluxo normal. A resposta "expirada" só aparece
    # quando a confirmação vem pelo botão (POST de confirmação da ação).
    modelo["resposta"] = _chamada_evento()
    proposta = orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    depois = relogio.agora_utc() + timedelta(minutes=11)
    monkeypatch.setattr(relogio, "agora_utc", lambda: depois)
    modelo["resposta"] = {"conteudo": "sim o quê?", "chamadas": []}
    r = orchestrator.handle_command("sim", "c1")
    assert r["source"] == "ia_local" and eventos_criados == []
    assert acoes.confirmar(proposta["acao_pendente"]["id"])["status"] == "expirada"
    assert eventos_criados == []


def test_acao_criada_com_ollama_pode_ser_confirmada_depois_de_trocar_para_claude(modelo, eventos_criados):
    modelo["resposta"] = _chamada_evento()
    orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    config.set_setting("motor_ia", "claude")
    r = orchestrator.handle_command("sim", "c1")
    assert r["source"] == "acao_confirmada" and len(eventos_criados) == 1


def test_falha_ao_criar_vira_acao_falhou(modelo, monkeypatch):
    def falha(evento):
        raise google_agenda.NaoConectado("sem token")

    monkeypatch.setattr(google_agenda, "criar_evento", falha)
    modelo["resposta"] = _chamada_evento()
    orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    r = orchestrator.handle_command("sim", "c1")
    assert r["source"] == "acao_falhou" and r["response"] == i18n.t("agenda_nao_conectada")


# ---------- cache, memória e repetição ----------

def test_turno_de_ferramenta_nao_vai_para_cache_nem_memoria(modelo, eventos_criados, ambiente, monkeypatch):
    modelo["resposta"] = _chamada_evento()
    orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    orchestrator.handle_command("sim", "c1")
    _resumo_salvo(monkeypatch)
    modelo["resposta"] = CHAMADA_RESUMO
    orchestrator.handle_command("me mostra meus e-mails", "c1")
    assert ambiente == []
    for texto in ("marca dentista sexta às 15h", "sim", "me mostra meus e-mails"):
        assert response_cache.get_cached(texto) is None
    with get_connection() as conn:
        sources = [l[0] for l in conn.execute("SELECT source FROM command_log ORDER BY id").fetchall()]
    assert sources == ["acao_proposta", "acao_confirmada", "resumo_emails"]


def test_resposta_so_de_texto_no_caminho_com_ferramentas_nao_e_guardada(modelo, ambiente):
    # Resposta do modelo local só vai para cache/memória depois de um 👍 (test_aprovacao_memoria.py).
    modelo["resposta"] = {"conteudo": "Pronto, marquei!", "chamadas": []}
    r = orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    assert r["response"] == "Pronto, marquei!" and r["source"] == "ia_local"
    assert response_cache.get_cached("marca dentista sexta às 15h") is None
    assert ambiente == []
    r2 = orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    assert r2["source"] == "ia_local" and len(modelo["chamadas"]) == 2  # não voltou do cache


def test_resposta_do_claude_continua_cacheando(modelo, ambiente, monkeypatch):
    monkeypatch.setattr(external_ai, "chave_configurada", lambda: True)
    config.set_setting("motor_ia", "claude")
    monkeypatch.setattr(motor_claude, "conversar",
                        lambda prompt, system, tools, historico=None: {"conteudo": "resposta do claude", "chamadas": []})
    r = orchestrator.handle_command("qual a capital da França?", "c1")
    assert r["response"] == "resposta do claude"
    assert response_cache.get_cached("qual a capital da França?") is not None
    assert ambiente == ["resposta do claude"]


def test_repetir_o_pedido_nao_reaproveita_cache(modelo, eventos_criados):
    modelo["resposta"] = _chamada_evento()
    r1 = orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    r2 = orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    assert r1["source"] == r2["source"] == "acao_proposta"
    assert r1["acao_pendente"]["id"] != r2["acao_pendente"]["id"]
    assert len(modelo["chamadas"]) == 2 and eventos_criados == []


# ---------- resumo dos e-mails ----------

def test_ver_resumo_devolve_texto_salvo_sem_segunda_chamada_ao_modelo(modelo, monkeypatch):
    esperado = _resumo_salvo(monkeypatch)
    modelo["resposta"] = CHAMADA_RESUMO
    r = orchestrator.handle_command("me mostra meus e-mails", "c1")
    assert r["source"] == "resumo_emails" and r["response"] == esperado
    assert len(modelo["chamadas"]) == 1
    assert "_fora_do_historico" not in r


def test_ver_resumo_sem_gmail_configurado(modelo, monkeypatch):
    monkeypatch.setattr(gmail_imap, "configurado", lambda: False)
    modelo["resposta"] = CHAMADA_RESUMO
    r = orchestrator.handle_command("me mostra meus e-mails", "c1")
    assert r["source"] == "resumo_emails" and r["response"] == i18n.t("gmail_nao_configurado")


def test_ver_resumo_sem_nenhum_resumo_salvo(modelo, monkeypatch):
    monkeypatch.setattr(gmail_imap, "configurado", lambda: True)
    modelo["resposta"] = CHAMADA_RESUMO
    r = orchestrator.handle_command("me mostra meus e-mails", "c1")
    assert r["response"] == i18n.t("resumo_email_nenhum")


def test_resumo_fica_fora_do_historico_curto(modelo, monkeypatch):
    _resumo_salvo(monkeypatch)
    modelo["resposta"] = CHAMADA_RESUMO
    orchestrator.handle_command("me mostra meus e-mails", "c1")
    historico = conversation.obter_historico_recente("c1")
    assert not any("SEGREDO-DO-EMAIL" in m["content"] for m in historico)
    assert any(m["content"] == i18n.t("historico_resumo_omitido") for m in historico)

    modelo["resposta"] = {"conteudo": "ok", "chamadas": []}
    orchestrator.handle_command("e agora?", "c1")
    assert "SEGREDO-DO-EMAIL" not in modelo["chamadas"][-1]["prompt"]


def test_registro_de_treino_sem_conteudo_de_email(modelo, monkeypatch):
    _resumo_salvo(monkeypatch)
    modelo["resposta"] = CHAMADA_RESUMO
    orchestrator.handle_command("me mostra meus e-mails", "c1")
    reg = _registros_treino()
    assert len(reg) == 1
    assert (reg[0]["ferramenta"], reg[0]["desfecho"], reg[0]["argumentos"]) == ("ver_resumo_emails", "executado", "{}")
    assert reg[0]["texto_usuario"] == "me mostra meus e-mails"
    assert not any("SEGREDO-DO-EMAIL" in str(v) for v in reg[0].values())


def test_historico_do_registro_de_treino_e_o_enviado_ao_modelo(modelo):
    orchestrator.handle_command("oi", "c1")
    contexto = conversation.montar_contexto("c1")
    modelo["resposta"] = _chamada_evento()
    orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    assert _registros_treino()[0]["historico"] == contexto and contexto


# ---------- validação ----------

def test_data_no_passado_pede_correcao_sem_acao(modelo, eventos_criados):
    modelo["resposta"] = _chamada_evento(inicio=_daqui_a(dias=-2))
    r = orchestrator.handle_command("marca dentista anteontem", "c1")
    assert r["source"] == "acao_invalida"
    assert r["response"] == i18n.t("evento_pedir_correcao", motivo=i18n.t("evento_no_passado"))
    assert not r.get("acao_pendente") and acoes.pendente_mais_recente("c1") is None
    reg = _registros_treino()
    assert [(x["valido"], x["motivo_invalido"], x["desfecho"]) for x in reg] == [(0, "evento_no_passado", "invalido")]


def test_ferramenta_desconhecida_usa_o_texto(modelo):
    modelo["resposta"] = {"conteudo": "texto do modelo", "chamadas": [{"nome": "apagar_tudo", "argumentos": {}}]}
    r = orchestrator.handle_command("faz algo", "c1")
    assert r["source"] == "ia_local" and r["response"] == "texto do modelo"
    assert _registros_treino() == []


def test_ferramenta_desconhecida_sem_texto_da_erro_generico(modelo):
    modelo["resposta"] = {"conteudo": "", "chamadas": [{"nome": "apagar_tudo", "argumentos": {}}]}
    r = orchestrator.handle_command("faz algo", "c1")
    assert r["response"] == i18n.t("erro_motor_generico")


# ---------- motor, system e pesquisa web ----------

def _adaptador_falso(monkeypatch, modulo, resposta):
    chamadas = []

    def conversar(prompt, system, tools, historico=None):
        chamadas.append({"prompt": prompt, "system": system, "tools": tools, "historico": historico})
        return resposta

    monkeypatch.setattr(modulo, "conversar", conversar)
    monkeypatch.setattr(ia_local, "conversar", lambda *a, **k: pytest.fail("o motor escolhido não é o Ollama"))
    return chamadas


def test_claude_usa_ferramentas_e_propoe_evento(monkeypatch, eventos_criados):
    config.set_setting("motor_ia", "claude")
    chamadas = _adaptador_falso(monkeypatch, motor_claude, _chamada_evento())
    r = orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    assert r["source"] == "acao_proposta" and r["acao_pendente"]["id"]
    assert "Dentista" in r["response"] and eventos_criados == []
    assert chamadas[0]["tools"] == orchestrator.ferramentas_do_chat()
    assert chamadas[0]["system"] == orchestrator.system_chat()


def test_claude_responde_texto_pelo_caminho_com_ferramentas(monkeypatch, ambiente):
    config.set_setting("motor_ia", "claude")
    chamadas = _adaptador_falso(monkeypatch, motor_claude, {"conteudo": "resposta do claude", "chamadas": []})
    orchestrator.handle_command("Qual a capital da Austrália?", "c1")
    r = orchestrator.handle_command("E a do Canadá?", "c1")
    assert (r["route"], r["source"], r["response"]) == ("external", "external", "resposta do claude")
    assert chamadas[1]["historico"] == [
        {"role": "user", "content": "Qual a capital da Austrália?"},
        {"role": "assistant", "content": "resposta do claude"},
    ]
    assert i18n.t("contexto_historico_label") not in chamadas[1]["prompt"]


def test_openai_compativel_usa_ferramentas(monkeypatch, eventos_criados, ambiente):
    config.set_setting("motor_ia", "openai_compativel")
    chamadas = _adaptador_falso(monkeypatch, motor_openai, _chamada_evento())
    r = orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    assert r["source"] == "acao_proposta" and eventos_criados == []
    assert chamadas[0]["tools"] == orchestrator.ferramentas_do_chat()

    chamadas_texto = _adaptador_falso(monkeypatch, motor_openai, {"conteudo": "olá", "chamadas": []})
    r = orchestrator.handle_command("oi", "c2")
    assert (r["route"], r["source"], r["response"]) == ("local", "ia_local", "olá")
    assert chamadas_texto[0]["system"] == orchestrator.system_chat()
    assert ambiente == []


def test_claude_sem_chave_no_caminho_com_ferramentas(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    config.set_setting("motor_ia", "claude")
    monkeypatch.setattr(motor_claude, "conversar", lambda *a, **k: pytest.fail("sem chave não chama o Claude"))
    r = orchestrator.handle_command("marca dentista sexta às 15h", "c1")
    assert (r["route"], r["source"]) == ("local", "claude_sem_chave")
    assert r["response"] == i18n.t("claude_sem_chave_resposta")


def test_data_atual_vai_no_comeco_da_mensagem_e_nao_no_system(modelo):
    orchestrator.handle_command("que dia é hoje?", "c1")
    chamada = modelo["chamadas"][0]
    agora = datetime.now().astimezone()
    data = f"{agora.day:02d}/{agora.month:02d}/{agora.year}"
    assert data not in chamada["system"]
    assert chamada["prompt"].startswith(ferramentas.linha_data_atual(agora)[:20])
    assert data in chamada["prompt"]
    assert chamada["prompt"].rstrip().endswith("que dia é hoje?")
    assert chamada["tools"] == orchestrator.ferramentas_do_chat()


def test_system_nao_muda_de_um_minuto_para_outro(modelo, monkeypatch):
    """O Ollama reaproveita a leitura do prefixo (system + tools) só se ele for idêntico."""
    relogio_da_vez = {"agora": datetime(2026, 12, 14, 10, 0).astimezone()}

    class Relogio(datetime):
        @classmethod
        def now(cls, tz=None):
            return relogio_da_vez["agora"]

    monkeypatch.setattr(orchestrator, "datetime", Relogio)
    orchestrator.handle_command("oi", "c1")
    relogio_da_vez["agora"] = datetime(2026, 12, 15, 23, 59).astimezone()
    orchestrator.handle_command("tudo bem?", "c2")
    primeira, segunda = modelo["chamadas"]
    assert primeira["system"] == segunda["system"] == orchestrator.system_chat()
    assert "14/12/2026" in primeira["prompt"] and "15/12/2026" in segunda["prompt"]


def test_com_pesquisa_web_nao_usa_ferramentas(monkeypatch):
    config.set_setting("pesquisa_web_ativa", "true")
    monkeypatch.setattr(ia_local, "conversar", lambda *a, **k: pytest.fail("pesquisa web não usa tools"))
    monkeypatch.setattr(web_research, "pesquisar_e_concluir",
                        lambda texto: {"resposta": "da web", "fontes": [], "confianca": "alta"})
    r = orchestrator.handle_command("quem ganhou a copa?", "c1")
    assert r["source"] == "ia_local" and r["response"] == "da web"


# ---------- API ----------

@pytest.fixture
def cliente(banco_temporario, monkeypatch):
    monkeypatch.setattr(licensing, "verificar_licenca_do_ambiente",
                        lambda: {"valida": True, "motivo": "ok", "cliente": "t", "expira_em": None})
    monkeypatch.setenv("API_KEY", HEADERS["X-API-Key"])
    from app import main
    rate_limit._historico.clear()
    with TestClient(main.app) as c:
        yield c
    rate_limit._historico.clear()


def test_resposta_da_api_traz_acao_pendente(cliente, modelo, eventos_criados):
    modelo["resposta"] = _chamada_evento()
    r = cliente.post("/command", headers=HEADERS, json={"text": "marca dentista sexta às 15h", "conversation_id": "c1"})
    assert r.status_code == 200
    dados = r.json()
    assert dados["source"] == "acao_proposta"
    assert set(dados["acao_pendente"]) == {"id", "tipo", "descricao", "expira_em"}
    assert eventos_criados == []


def test_voice_command_nao_confirma(cliente, modelo, eventos_criados, monkeypatch):
    modelo["resposta"] = _chamada_evento()
    cliente.post("/command", headers=HEADERS, json={"text": "marca dentista sexta às 15h", "conversation_id": "c1"})
    monkeypatch.setattr(voice, "_whisper_disponivel", True)
    monkeypatch.setattr(voice, "transcribe_audio", lambda b, **k: "Sim.")
    r = cliente.post("/voice-command", headers=HEADERS, data={"conversation_id": "c1"},
                     files={"audio": ("a.webm", b"audio simulado", "audio/webm")})
    assert r.status_code == 200
    assert r.json()["source"] == "confirmar_por_voz"
    assert eventos_criados == [] and acoes.pendente_mais_recente("c1") is not None


# ---------- inglês ----------

@pytest.mark.parametrize("texto, source", [("yes", "acao_confirmada"), ("Y", "acao_confirmada"),
                                            ("confirm.", "acao_confirmada"), ("No!", "acao_cancelada"),
                                            ("cancel", "acao_cancelada")])
def test_em_ingles_yes_confirma_e_no_cancela(modelo, eventos_criados, texto, source):
    config.set_setting("idioma", "en")
    modelo["resposta"] = _chamada_evento()
    proposta = orchestrator.handle_command("schedule dentist friday 3pm", "c1")
    assert "sim" not in proposta["response"].lower()
    r = orchestrator.handle_command(texto, "c1")
    assert r["source"] == source
    assert len(eventos_criados) == (1 if source == "acao_confirmada" else 0)


def test_em_ingles_mensagem_de_voz_pede_yes_e_nao_sim(modelo, eventos_criados):
    config.set_setting("idioma", "en")
    modelo["resposta"] = _chamada_evento()
    orchestrator.handle_command("schedule dentist friday 3pm", "c1", origem="voz")
    r = orchestrator.handle_command("yes", "c1", origem="voz")
    assert r["source"] == "confirmar_por_voz"
    assert "sim" not in r["response"].lower() and '"yes"' in r["response"]
    assert eventos_criados == []


def test_system_do_ollama_usa_o_nome_e_o_idioma_configurados(modelo):
    config.set_setting("nome", "Jarvis")
    orchestrator.handle_command("oi", "c1")
    system = modelo["chamadas"][0]["system"]
    assert system.startswith("Você é Jarvis")
    assert "português do Brasil" in system
    config.set_setting("idioma", "en")
    orchestrator.handle_command("hi", "c2")
    assert modelo["chamadas"][1]["system"].startswith("You are Jarvis")



def test_historico_vai_ao_ollama_como_turnos_de_conversa(modelo):
    modelo["resposta"] = {"conteudo": "Canberra.", "chamadas": []}
    orchestrator.handle_command("Qual a capital da Austrália?", "c1")
    orchestrator.handle_command("E a do Canadá?", "c1")
    primeira, segunda = modelo["chamadas"]
    assert primeira["historico"] == []
    assert segunda["historico"] == [
        {"role": "user", "content": "Qual a capital da Austrália?"},
        {"role": "assistant", "content": "Canberra."},
    ]
    assert "Canberra" not in segunda["prompt"]  # não vai duplicado no texto
    assert i18n.t("contexto_historico_label") not in segunda["prompt"]
    assert segunda["prompt"].rstrip().endswith("E a do Canadá?")
