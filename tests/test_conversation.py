"""
Testes da memória de curto prazo (app/conversation.py e a integração
com app/orchestrator.py).
"""
import pytest

from app import conversation, config, orchestrator, motor_ia, memory, i18n, ia_local


@pytest.fixture(autouse=True)
def memoria_vetorial_isolada(monkeypatch, banco_temporario):
    """
    Estes testes são sobre o histórico de CONVERSA, não sobre a memória
    vetorial (que tem sua própria suíte e exige rede para o modelo de
    embeddings). Sem isso, os testes de integração tentariam baixar o
    modelo de verdade a cada execução - lento e dependente de internet.
    """
    monkeypatch.setattr(memory, "recall", lambda *a, **k: [])
    monkeypatch.setattr(memory, "remember", lambda *a, **k: None)
    config.set_setting("roteamento_inteligente_ativo", "false")


def test_conversa_sem_historico_monta_contexto_vazio(banco_temporario):
    assert conversation.montar_contexto("conversa-nova") == ""


def test_adicionar_e_recuperar_mensagens(banco_temporario):
    conversation.adicionar_mensagem("conv-1", "usuario", "oi")
    conversation.adicionar_mensagem("conv-1", "zane", "olá! como posso ajudar?")
    historico = conversation.obter_historico_recente("conv-1")
    assert len(historico) == 2
    assert historico[0] == {"role": "usuario", "content": "oi"}
    assert historico[1]["role"] == "zane"


def test_contexto_formatado_para_prompt(banco_temporario):
    conversation.adicionar_mensagem("conv-2", "usuario", "qual a capital da França?")
    conversation.adicionar_mensagem("conv-2", "zane", "Paris.")
    texto = conversation.montar_contexto("conv-2")
    assert "Usuário: qual a capital da França?" in texto
    assert "Zane: Paris." in texto


def test_conversas_diferentes_nao_se_misturam(banco_temporario):
    conversation.adicionar_mensagem("conv-a", "usuario", "mensagem de A")
    conversation.adicionar_mensagem("conv-b", "usuario", "mensagem de B")
    contexto_a = conversation.montar_contexto("conv-a")
    assert "mensagem de A" in contexto_a
    assert "mensagem de B" not in contexto_a


def test_respeita_limite_configurado_de_mensagens(banco_temporario):
    config.set_setting("memoria_curto_prazo_qtd_mensagens", "2")
    for i in range(5):
        conversation.adicionar_mensagem("conv-limite", "usuario", f"mensagem {i}")
    historico = conversation.obter_historico_recente("conv-limite")
    assert len(historico) == 2
    # deve manter as MAIS RECENTES, não as primeiras
    assert historico[-1]["content"] == "mensagem 4"


def test_qtd_zero_desativa_a_funcionalidade(banco_temporario):
    config.set_setting("memoria_curto_prazo_qtd_mensagens", "0")
    conversation.adicionar_mensagem("conv-desativada", "usuario", "alguma coisa")
    assert conversation.montar_contexto("conv-desativada") == ""
    assert conversation.obter_historico_recente("conv-desativada") == []


def test_limpar_conversa_remove_tudo(banco_temporario):
    conversation.adicionar_mensagem("conv-limpar", "usuario", "msg 1")
    conversation.adicionar_mensagem("conv-limpar", "zane", "resp 1")
    removidas = conversation.limpar_conversa("conv-limpar")
    assert removidas == 2
    assert conversation.obter_historico_recente("conv-limpar") == []


def test_novo_conversation_id_gera_valores_diferentes():
    a = conversation.novo_conversation_id()
    b = conversation.novo_conversation_id()
    assert a != b
    assert len(a) > 0


# ---------- Integração com o orquestrador ----------

def test_handle_command_gera_conversation_id_quando_nao_informado(banco_temporario, monkeypatch):
    monkeypatch.setattr(motor_ia, "perguntar", lambda *a, **k: "resposta qualquer")
    resultado = orchestrator.handle_command("configure idioma para ingles")
    assert resultado.get("conversation_id")


def test_segunda_mensagem_recebe_historico_da_primeira(banco_temporario, monkeypatch):
    contextos_recebidos = []

    # Com o Ollama o histórico vai como turnos de conversa (historico) em ia_local.conversar.
    def fake_conversar(prompt, system, tools, historico=None):
        contextos_recebidos.append(prompt + "\n" + "\n".join(m["content"] for m in historico or []))
        return {"conteudo": "resposta da IA externa", "chamadas": []}

    monkeypatch.setattr(ia_local, "conversar", fake_conversar)
    config.set_setting("autocritica_ativa", "false")
    config.set_setting("pesquisa_web_ativa", "false")

    r1 = orchestrator.handle_command("pergunta sobre fotossíntese")
    conv_id = r1["conversation_id"]
    assert i18n.t("contexto_historico_label") not in contextos_recebidos[0]  # primeira mensagem, sem histórico ainda

    orchestrator.handle_command("e sobre isso, me explique mais", conversation_id=conv_id)
    assert "pergunta sobre fotossíntese" in contextos_recebidos[1]
    assert "resposta da IA externa" in contextos_recebidos[1]


def test_conversation_id_diferente_nao_traz_contexto_de_outra(banco_temporario, monkeypatch):
    contextos_recebidos = []

    def fake_conversar(prompt, system, tools, historico=None):
        contextos_recebidos.append(prompt + "\n" + "\n".join(m["content"] for m in historico or []))
        return {"conteudo": "resposta qualquer", "chamadas": []}

    monkeypatch.setattr(ia_local, "conversar", fake_conversar)
    config.set_setting("autocritica_ativa", "false")
    config.set_setting("pesquisa_web_ativa", "false")

    orchestrator.handle_command("mensagem na conversa X", conversation_id="conversa-x")
    orchestrator.handle_command("mensagem na conversa Y", conversation_id="conversa-y")

    assert i18n.t("contexto_historico_label") not in contextos_recebidos[1]  # conversa Y não viu nada da X
    assert "mensagem na conversa X" not in contextos_recebidos[1]
