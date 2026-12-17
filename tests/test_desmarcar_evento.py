"""Desmarcar evento pelo chat: busca por código, confirmação e remoção. A agenda é sempre simulada."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app import acoes, busca_evento, google_agenda, i18n, ia_local, orchestrator, self_improvement
from app.database import get_connection
from tests.test_google_agenda import Resp
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)

BR = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 16, 14, 0, tzinfo=BR)  # quarta-feira


def _ev(titulo, dia, hora=15, minuto=0, base=AGORA, **extra):
    inicio = base.replace(hour=hora, minute=minuto, second=0, microsecond=0) + timedelta(days=dia)
    return {"id": f"{titulo}-{dia}-{hora}", "titulo": titulo, "inicio": inicio, "fim": inicio + timedelta(hours=1),
            "dia_inteiro": False, **extra}


AGENDA = [_ev("Academia", 0, 19), _ev("Dentista", 1), _ev("Academia", 1, 19), _ev("Academia", 2, 19),
          _ev("Reunião com o João", 2, 10), _ev("Reunião com a Bia", 5, 10),
          _ev("Aniversário da Ana", 4, 0, dia_inteiro=True)]


def _achar(titulo, texto):
    situacao, achados = busca_evento.procurar(AGENDA, titulo, texto, AGORA)
    return situacao, [e["id"] for e in achados]


@pytest.mark.parametrize("titulo,texto,esperado", [
    ("Dentista", "cancele meu dentista que eu marquei para amanha", "Dentista-1-15"),
    ("Dentista", "desmarca ele", "Dentista-1-15"),
    ("", "desmarca o dentista", "Dentista-1-15"),
    ("Cancelamento", "desmarca o dentista", "Dentista-1-15"),
    ("Academia", "desmarca a academia de sexta", "Academia-2-19"),
    ("Academia", "cancela a academia de hoje às 19h", "Academia-0-19"),
    ("Reunião", "cancela a reunião de sexta", "Reunião com o João-2-10"),
    ("Reunião com o João", "cancela a reunião com o João", "Reunião com o João-2-10"),
    ("Reunião", "desmarca a reunião do dia 21", "Reunião com a Bia-5-10"),
    ("Reunião", "desmarca a reuniao de 21/12", "Reunião com a Bia-5-10"),
    ("Compromisso", "cancela o compromisso de amanhã às 3h", "Dentista-1-15"),
])
def test_acha_o_evento_certo(titulo, texto, esperado):
    assert _achar(titulo, texto) == ("um", [esperado])


@pytest.mark.parametrize("titulo,texto,situacao,qtd", [
    ("Academia", "desmarca a academia", "varios", 3),
    ("Dentista", "desmarca o dentista de sexta", "varios", 1),  # só existe em outro dia: mostra, não escolhe
    ("Dentista", "desmarca o dentista de amanhã às 9h", "varios", 1),
    ("Compromisso", "cancela meu compromisso de amanhã", "varios", 2),
    ("Psicólogo", "desmarca o psicólogo", "nenhum", 0),
    ("", "cancela o evento de terça", "nenhum", 0),
    ("Evento", "apaga o evento", "sem_criterio", 0),
])
def test_na_duvida_nao_escolhe(titulo, texto, situacao, qtd):
    achou, ids = _achar(titulo, texto)
    assert (achou, len(ids)) == (situacao, qtd)


@pytest.mark.parametrize("texto,dias", [
    ("hoje", [16]), ("amanhã", [17]), ("depois de amanhã", [18]), ("sexta", [18]), ("sexta que vem", [18, 25]),
    ("quarta", [16, 23]), ("terça-feira", [22]), ("dia 20", [20]), ("19/12", [19]), ("o de sempre", None),
])
def test_dias_no_texto(texto, dias):
    achados = busca_evento.dias_no_texto(texto, AGORA.date())
    assert achados == (None if dias is None else {date(2026, 12, d) for d in dias})


def test_datas_viram_o_ano_e_datas_impossiveis_nao_travam():
    hoje = AGORA.date()
    assert busca_evento.dias_no_texto("dia 5", hoje) == {date(2027, 1, 5)}
    assert busca_evento.dias_no_texto("10/01", hoje) == {date(2027, 1, 10)}
    assert busca_evento.dias_no_texto("29/02", hoje) == {date(2028, 2, 29)}
    assert busca_evento.dias_no_texto("45/13", hoje) is None
    assert busca_evento.dias_no_texto("dia 99", hoje) is None


# ---------- chat ----------

@pytest.fixture
def agenda(monkeypatch):
    agora = datetime.now().astimezone()
    estado = {"eventos": [_ev("Dentista", 1, base=agora), _ev("Academia", 1, 19, base=agora)], "apagados": []}
    monkeypatch.setattr(google_agenda, "listar_eventos", lambda agora, dias=365: estado["eventos"])
    monkeypatch.setattr(google_agenda, "apagar_evento", lambda i: estado["apagados"].append(i))
    monkeypatch.setattr(google_agenda, "criar_evento", lambda e: pytest.fail("não pode criar"))
    return estado


def _pedir(modelo, texto="não vou mais no dentista amanhã, tira da agenda", titulo="Dentista"):
    modelo["resposta"] = {"conteudo": "", "chamadas": [{"nome": "desmarcar_evento", "argumentos": {"titulo": titulo}}]}
    return orchestrator.handle_command(texto, "c1")


def test_pede_confirmacao_e_so_depois_apaga(modelo, agenda):
    r = _pedir(modelo)
    assert r["source"] == "acao_proposta" and "Dentista" in r["response"] and agenda["apagados"] == []
    assert r["acao_pendente"]["tipo"] == "desmarcar_evento"
    r = orchestrator.handle_command("sim", "c1")
    assert r["source"] == "acao_confirmada" and agenda["apagados"] == ["Dentista-1-15"]
    assert "Dentista" in r["response"]


def test_nao_mantem_o_evento(modelo, agenda):
    _pedir(modelo)
    assert orchestrator.handle_command("não", "c1")["response"] == i18n.t("desmarcar_cancelada")
    assert agenda["apagados"] == []


def test_cancela_e_ambiguo_e_nao_resolve_nada(modelo, agenda):
    a = _pedir(modelo)["acao_pendente"]
    r = orchestrator.handle_command("cancela", "c1")
    assert r["acao_pendente"]["id"] == a["id"] and agenda["apagados"] == []
    assert acoes.confirmar(a["id"])["status"] == "confirmada"


def test_por_voz_nao_apaga(modelo, agenda):
    _pedir(modelo)
    assert orchestrator.handle_command("sim", "c1", origem="voz")["source"] == "confirmar_por_voz"
    assert agenda["apagados"] == []


def test_varios_mostra_as_opcoes_sem_propor(modelo, agenda):
    agenda["eventos"] += [_ev("Dentista", d, base=datetime.now().astimezone()) for d in range(2, 9)]
    r = _pedir(modelo, "desmarca o dentista")
    assert "acao_pendente" not in r and r["response"].count("•") == 5
    assert i18n.t("desmarcar_mais_opcoes", qtd=3) in r["response"]


def test_nao_achou(modelo, agenda):
    assert _pedir(modelo, "desmarca o psicólogo", "Psicólogo")["response"] == i18n.t("desmarcar_nenhum")


@pytest.mark.parametrize("erro,chave", [
    (google_agenda.NaoConectado("x"), "agenda_nao_conectada"), (google_agenda.TokenRevogado("x"), "agenda_token_revogado"),
    (google_agenda.SemConexao("x"), "agenda_sem_conexao"), (google_agenda.ErroAgenda("x"), "agenda_leitura_falhou")])
def test_falha_ao_ler_a_agenda(modelo, agenda, monkeypatch, erro, chave):
    def falha(*a, **k):
        raise erro
    monkeypatch.setattr(google_agenda, "listar_eventos", falha)
    assert _pedir(modelo)["response"] == i18n.t(chave)


def test_falha_ao_apagar_diz_que_o_evento_continua(modelo, agenda, monkeypatch):
    a = _pedir(modelo)["acao_pendente"]

    def falha(_):
        raise google_agenda.ErroAgenda("x")
    monkeypatch.setattr(google_agenda, "apagar_evento", falha)
    r = acoes.confirmar(a["id"])
    assert (r["status"], r["response"]) == ("falhou", i18n.t("desmarcar_falhou"))


# ---------- o modelo diz que fez, mas não fez (respostas reais de 16/12) ----------

@pytest.mark.parametrize("mentira", [
    "O cancelamento do seu agendamento para o dentista foi realizado. Ele foi alterado para sexta-feira, 18/12.",
    "Se você pediu para cancelar o agendamento de dentista para amanhã, ele foi cancelado.",
    "Pronto, desmarquei sua consulta.",
    "Enviei o e-mail para a Ana.",
])
def test_avisa_quando_o_modelo_diz_que_fez(modelo, mentira):
    modelo["resposta"] = {"conteudo": mentira, "chamadas": []}
    r = orchestrator.handle_command("e o meu dentista?", "c1")
    assert r["response"].endswith(i18n.t("aviso_nada_foi_feito"))
    self_improvement.record_feedback(r["command_id"], 1)
    with get_connection() as conn:
        assert conn.execute("SELECT count(*) FROM response_cache").fetchone()[0] == 0


@pytest.mark.parametrize("resposta", [
    "A Copa de 1942 foi cancelada por causa da guerra.", "Seu dentista está marcado para amanhã às 15h.",
    "Para cancelar uma consulta, ligue para a clínica.", "Canberra é a capital da Austrália."])
def test_resposta_comum_fica_sem_aviso(modelo, resposta):
    modelo["resposta"] = {"conteudo": resposta, "chamadas": []}
    assert orchestrator.handle_command("uma pergunta", "c1")["response"] == resposta


@pytest.mark.parametrize("texto,nao_guarda", [
    ("confirma", True), ("Sim, pode!", True), ("não", True), ("confirme a capital da França", False),
    ("pode chover em Marte?", False)])
def test_confirmacao_solta_nao_vira_memoria(texto, nao_guarda):
    assert self_improvement.depende_da_anterior(texto) is nao_guarda


# ---------- Google ----------

@pytest.fixture
def conectada(banco_temporario, monkeypatch):
    monkeypatch.setattr(google_agenda, "_access_token", lambda: "tok")


def test_listar_junta_as_paginas_e_converte(conectada, monkeypatch):
    paginas = [
        {"nextPageToken": "p2", "items": [
            {"id": "1", "summary": "Dentista", "start": {"dateTime": "2026-12-17T18:00:00Z"}, "end": {"dateTime": "2026-12-17T19:00:00Z"}},
            {"id": "quebrado"}]},
        {"items": [{"id": "2", "start": {"date": "2026-12-20"}, "end": {"date": "2026-12-21"}}]}]
    pedidos = []

    def get(url, params=None, **k):
        pedidos.append(params)
        return Resp(200, paginas[len(pedidos) - 1])
    monkeypatch.setattr(google_agenda.requests, "get", get)
    a, b = google_agenda.listar_eventos(AGORA)
    assert a["inicio"].hour == 15 and not a["dia_inteiro"]
    assert b["titulo"] == "" and b["dia_inteiro"] and b["inicio"].date() == date(2026, 12, 20)
    assert pedidos[1]["pageToken"] == "p2" and pedidos[0]["singleEvents"] == "true"


@pytest.mark.parametrize("status", [204, 404, 410])
def test_apagar(conectada, monkeypatch, status):
    urls = []
    monkeypatch.setattr(google_agenda.requests, "delete", lambda url, **k: urls.append(url) or Resp(status))
    google_agenda.apagar_evento("a/b")
    assert urls == [google_agenda.URL_EVENTOS + "/a%2Fb"]


@pytest.mark.parametrize("status,erro", [(401, google_agenda.TokenRevogado), (403, google_agenda.ErroAgenda)])
def test_apagar_recusado(conectada, monkeypatch, status, erro):
    monkeypatch.setattr(google_agenda.requests, "delete", lambda url, **k: Resp(status))
    with pytest.raises(erro):
        google_agenda.apagar_evento("x")


# ---------- caminho sem modelo e resposta vazia ----------

@pytest.mark.parametrize("texto", [
    "cancele meu dentista que eu marquei para amanha", "Zane, desmarca o dentista", "pode cancelar o dentista de amanhã?",
    "apaga o dentista da minha agenda"])
def test_pedido_claro_nao_usa_o_modelo(modelo, agenda, texto):
    r = orchestrator.handle_command(texto, "c1")
    assert r["source"] == "acao_proposta" and modelo["chamadas"] == []
    orchestrator.handle_command("sim", "c1")
    assert agenda["apagados"] == ["Dentista-1-15"]


@pytest.mark.parametrize("texto", [
    "desmarca ele", "a de sexta", "Como cancelar uma assinatura da Netflix?", "apaga minha memória sobre gatos",
    "cancela a reunião e avisa ana@exemplo.com por e-mail", "por que cancelaram a série?", "cancela"])
def test_os_outros_pedidos_vao_para_o_modelo(modelo, agenda, texto):
    orchestrator.handle_command(texto, "c1")
    assert len(modelo["chamadas"]) == 1


def test_resposta_vazia_tenta_de_novo_so_uma_vez(modelo, agenda):
    def vazia(prompt):
        if len(modelo["chamadas"]) <= falhas:
            raise ia_local.RespostaVazia("x")
        return {"conteudo": "agora foi", "chamadas": []}
    modelo["resposta"], falhas = vazia, 1
    assert orchestrator.handle_command("oi", "c1")["response"] == "agora foi"
    modelo["chamadas"].clear()
    falhas = 9
    assert orchestrator.handle_command("oi", "c2")["source"] == "erro_motor" and len(modelo["chamadas"]) == 2
