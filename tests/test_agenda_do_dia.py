"""Agenda no resumo da manhã e no chat. O Google é sempre simulado."""
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import agenda_do_dia, conversation, gmail_imap, google_agenda, i18n, main, orchestrator, resumo_email
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)

BR = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 16, 14, 0, tzinfo=BR)  # quarta-feira
HOJE = AGORA.date()


def _ev(titulo, dia, hora=15, duracao=1, base=AGORA, dia_inteiro=False):
    inicio = base.replace(hour=0 if dia_inteiro else hora, minute=0, second=0, microsecond=0) + timedelta(days=dia)
    fim = inicio + (timedelta(days=duracao) if dia_inteiro else timedelta(hours=duracao))
    return {"id": f"{titulo}{dia}", "titulo": titulo, "inicio": inicio, "fim": fim, "dia_inteiro": dia_inteiro}


def _agenda(base=AGORA):
    return [_ev("Médico", 0, 9, base=base), _ev("Festa", 0, 22, 4, base=base), _ev("Dentista", 1, base=base),
            _ev("Feriado", 2, dia_inteiro=True, base=base), _ev("Academia", 8, 19, base=base),
            _ev("Médico", 40, 10, base=base)]


@pytest.fixture
def google(monkeypatch):
    estado = {"base": AGORA, "erro": None, "pedidos": []}

    def listar(inicio, dias=365):
        estado["pedidos"].append((inicio, dias))
        if estado["erro"]:
            raise estado["erro"]
        ate = inicio + timedelta(days=dias)
        return [e for e in _agenda(estado["base"]) if e["fim"] > inicio and e["inicio"] < ate]
    monkeypatch.setattr(google_agenda, "listar_eventos", listar)
    monkeypatch.setattr(google_agenda, "conectado", lambda: True)
    return estado


def _d(*dias):
    return [date(2026, 12, d) for d in dias]


@pytest.mark.parametrize("texto,dias", [
    ("o que tenho amanhã?", _d(17)), ("o que tenho hoje", _d(16)), ("minha agenda de sexta", _d(18)),
    ("compromissos dessa semana", _d(16, 17, 18, 19, 20)), ("agenda da semana", _d(16, 17, 18, 19, 20)),
    ("agenda da semana que vem", _d(*range(21, 28))), ("sexta da semana que vem", _d(25)),
    ("o que tenho no fim de semana", _d(19, 20)), ("agenda deste mês", _d(*range(16, 32))),
    ("o que tive ontem", _d(15)), ("o que tenho nos próximos 3 dias", _d(16, 17, 18)),
    ("agenda dos próximos dias", None), ("what do I have in the next 2 days", _d(16, 17)), ("minha agenda", None), ("o que tenho hoje e amanhã", _d(16, 17)),
])
def test_periodo(texto, dias):
    assert agenda_do_dia.periodo(texto, HOJE) == dias


def test_evento_que_passa_da_meia_noite_aparece_nos_dois_dias():
    festa = [_ev("Festa", 0, 22, 4)]
    assert "22:00–… Festa" in agenda_do_dia.formatar(festa, _d(16))
    assert "…–02:00 Festa" in agenda_do_dia.formatar(festa, _d(17))
    assert agenda_do_dia.eventos_do_dia(festa, date(2026, 12, 18)) == []


def test_evento_de_dia_inteiro_nao_vaza_para_o_dia_seguinte():
    feriado = [_ev("Feriado", 0, dia_inteiro=True)]
    assert agenda_do_dia.eventos_do_dia(feriado, HOJE) and not agenda_do_dia.eventos_do_dia(feriado, date(2026, 12, 17))


def test_resposta_de_um_dia(google):
    assert agenda_do_dia.responder("o que tenho amanhã?", AGORA) == (
        "quinta, 17/12:\n• …–02:00 Festa\n• 15:00–16:00 Dentista")
    assert agenda_do_dia.responder("o que tenho hoje?", AGORA) == (
        "quarta, 16/12:\n• 09:00–10:00 Médico\n• 22:00–… Festa")  # inclui o que já passou hoje
    assert agenda_do_dia.responder("o que tenho sábado?", AGORA) == "Nada marcado para sábado, 19/12."


def test_sem_periodo_mostra_os_proximos_7_dias(google):
    texto = agenda_do_dia.responder("mostra minha agenda", AGORA)
    assert texto.startswith("Próximos 7 dias:") and "O dia todo: Feriado" in texto and "Academia" not in texto


def test_quando_e_procura_pelo_nome(google):
    texto = agenda_do_dia.responder("quando é o médico?", AGORA)
    assert texto.startswith("Na sua agenda:") and texto.count("Médico") == 1  # o de hoje já passou
    assert agenda_do_dia.responder("quando é meu psicólogo?", AGORA) == i18n.t("agenda_nao_encontrei")


def test_horario_e_quando_tenho_mostram_o_evento_certo(google):
    for texto in ("qual o horário do dentista?", "que dia eu tenho dentista?", "tem dentista essa semana?"):
        resposta = agenda_do_dia.responder(texto, AGORA)
        assert "Dentista — quinta, 17/12" in resposta and "Médico" not in resposta, texto


def test_tem_tal_coisa_na_semana_mostra_a_data_quando_e_em_outro_periodo(google):
    # A academia é só na semana que vem: a data aparece para a pessoa não ler como um "sim".
    resposta = agenda_do_dia.responder("tem academia essa semana?", AGORA)
    assert resposta.startswith("Nesse período não, mas encontrei:")
    assert "24/12" in resposta


def test_muitos_eventos_sao_cortados():
    eventos = [_ev(f"E{n}", 0, 10) for n in range(40)]
    texto = agenda_do_dia.formatar(eventos, _d(16))
    assert texto.count("•") == 30 and "mais 10" in texto


# ---------- chat ----------

@pytest.mark.parametrize("texto", [
    "o que tenho amanhã?", "O que eu tenho marcado para sexta?", "qual minha agenda de hoje", "mostra minha agenda",
    "quais são meus compromissos da semana que vem?", "Zane, o que tem na agenda amanhã?", "tenho compromisso hoje?",
    "tô livre sexta de manhã?", "tenho alguma coisa pra fazer sexta?", "quando é meu dentista?", "que horas é o dentista?",
    "tenho dentista amanhã?", "quando é minha prova?", "qual o horário do dentista?", "qual é a data do dentista?",
    "quando tenho academia?", "que dia eu tenho dentista?", "a que horas tenho dentista?", "quando vai ser o dentista?",
    "tem dentista essa semana?", "tem algo marcado amanhã?", "quais são meus compromissos dos próximos dias?",
    "o que tenho marcado?", "o que tenho nos próximos 7 dias?", "when do I have academia?", "what do I have scheduled?"])
def test_pergunta_clara_nao_usa_o_modelo(modelo, google, texto):
    google["base"] = datetime.now().astimezone()
    r = orchestrator.handle_command(texto, "c1")
    assert r["source"] == "agenda" and modelo["chamadas"] == []


@pytest.mark.parametrize("texto", [
    "o que tem de bom na TV hoje?", "marca dentista amanhã às 15h", "o que tenho que estudar para a prova de amanhã?",
    "o que chegou no meu e-mail hoje?", "como organizar uma agenda de estudos?", "que dia é hoje", "o que é uma agenda?",
    "que tipo de agenda você recomenda?", "tenho que estudar amanhã", "quantos dias tem este mês?",
    "tem como cancelar uma compra?", "tem dentista bom em Vitória?", "tem dentista amanhã", "quando tenho que declarar o imposto?"])
def test_outros_assuntos_vao_para_o_modelo(modelo, google, texto):
    orchestrator.handle_command(texto, "c1")
    assert len(modelo["chamadas"]) == 1 and google["pedidos"] == []


@pytest.mark.parametrize("texto", ["quando é o Natal?", "que horas são?", "que horas é o jogo do Brasil?",
                                   "tenho prova amanhã, me ajuda?", "qual o horário de Brasília?",
                                   "qual a data da Proclamação da República?", "quando tenho direito a férias?",
                                   "tem jogo do Brasil hoje?", "tem chuva essa semana?"])
def test_pergunta_com_nome_que_nao_esta_na_agenda_vai_para_o_modelo(modelo, google, texto):
    orchestrator.handle_command(texto, "c1")
    assert len(modelo["chamadas"]) == 1


def test_tenho_tal_coisa_mostra_o_evento_mesmo_em_outro_dia(google):
    assert "quinta, 17/12" in agenda_do_dia.responder("tenho dentista amanhã?", AGORA)
    assert "quinta, 17/12" in agenda_do_dia.responder("tenho dentista sexta?", AGORA)


def test_sem_agenda_conectada_pergunta_com_nome_vai_para_o_modelo(modelo, google, monkeypatch):
    monkeypatch.setattr(google_agenda, "conectado", lambda: False)
    orchestrator.handle_command("quando é meu dentista?", "c1")
    assert len(modelo["chamadas"]) == 1 and google["pedidos"] == []


def test_agenda_fica_fora_do_historico(modelo, google):
    google["base"] = datetime.now().astimezone()
    r = orchestrator.handle_command("quando é meu dentista?", "c1")
    assert "Dentista" in r["response"] and "_fora_do_historico" not in r
    assert "Dentista" not in conversation.montar_contexto("c1")


@pytest.mark.parametrize("erro,chave", [(google_agenda.NaoConectado("x"), "agenda_nao_conectada"),
                                        (google_agenda.SemConexao("x"), "agenda_sem_conexao"),
                                        (google_agenda.ErroAgenda("x"), "agenda_leitura_falhou")])
def test_erros_no_chat(modelo, google, erro, chave):
    google["erro"] = erro
    assert orchestrator.handle_command("o que tenho amanhã?", "c1")["response"] == i18n.t(chave)


def test_resumo_da_manha_traz_a_agenda_e_so_emails_nao(modelo, google, monkeypatch):
    google["base"] = datetime.now().astimezone()
    monkeypatch.setattr(gmail_imap, "configurado", lambda: True)
    resumo_email._salvar("ok", itens=[])
    modelo["resposta"] = {"conteudo": "", "chamadas": [{"nome": "ver_resumo_emails", "argumentos": {}}]}
    completo = orchestrator.handle_command("me mostra o resumo da manhã", "c1")["response"]
    assert "Médico" in completo and i18n.t("resumo_email_nada_novo") in completo
    google["erro"] = google_agenda.SemConexao("x")  # a agenda falhar não esconde os e-mails
    completo = orchestrator.handle_command("me mostra o resumo da manhã", "c1")["response"]
    assert i18n.t("agenda_sem_conexao") in completo and i18n.t("resumo_email_nada_novo") in completo
    google["erro"] = None
    assert "Médico" not in orchestrator.handle_command("o que chegou no meu e-mail?", "c1")["response"]


# ---------- painel ----------

def test_rota_do_cartao(google, monkeypatch, banco_temporario):
    monkeypatch.setenv("API_KEY", "chave-agenda")
    google["base"] = datetime.now().astimezone()
    cliente, h = TestClient(main.app), {"X-API-Key": "chave-agenda"}
    assert cliente.get("/agenda/hoje").status_code in (401, 403)
    d = cliente.get("/agenda/hoje", headers=h).json()
    assert d["conectada"] and [e["titulo"] for e in d["eventos"]] == ["Médico", "Festa"] and "id" not in d["eventos"][0]
    google["erro"] = google_agenda.SemConexao("x")
    assert cliente.get("/agenda/hoje", headers=h).json()["erro"] == i18n.t("agenda_sem_conexao")
    monkeypatch.setattr(google_agenda, "conectado", lambda: False)
    assert cliente.get("/agenda/hoje", headers=h).json() == {"conectada": False, "eventos": [], "erro": None}
