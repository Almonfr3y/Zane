"""Remarcar evento pelo chat: tudo por código, com confirmação. A agenda é sempre simulada."""
from datetime import datetime, timedelta

import pytest

from app import acoes, google_agenda, i18n, orchestrator, remarcar_evento
from tests.test_desmarcar_evento import AGORA, _ev
from tests.test_google_agenda import Resp
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)

# AGORA: quarta, 16/12/2026, 14h
AGENDA = [_ev("Dentista", 1), _ev("Academia", 1, 19), _ev("Academia", 2, 19), _ev("Reunião com o João", 2, 10),
          _ev("Aniversário da Ana", 4, 0, dia_inteiro=True)]


def _ler(texto, eventos=AGENDA):
    pedido = remarcar_evento.ler(texto)
    assert pedido, "não entendeu como remarcar"
    situacao, achados = remarcar_evento.achar(pedido, eventos, AGORA)
    assert situacao == "um", situacao
    novo, motivo = remarcar_evento.novo_horario(pedido, achados[0], AGORA)
    return achados[0]["titulo"], novo and (novo["inicio"].strftime("%d/%m %H:%M"), novo["fim"].strftime("%H:%M")), motivo


@pytest.mark.parametrize("texto,titulo,inicio,fim", [
    ("remarca o dentista para sexta às 16h", "Dentista", "18/12 16:00", "17:00"),
    ("passa o dentista pra sexta", "Dentista", "18/12 15:00", "16:00"),
    ("muda o dentista de amanhã para as 17h", "Dentista", "17/12 17:00", "18:00"),
    ("muda o dentista para as 4 da tarde", "Dentista", "17/12 16:00", "17:00"),
    ("Zane, pode adiar o dentista em 1 hora?", "Dentista", "17/12 16:00", "17:00"),
    ("adia o dentista meia hora", "Dentista", "17/12 15:30", "16:30"),
    ("antecipa o dentista em 30 minutos", "Dentista", "17/12 14:30", "15:30"),
    ("adia a reunião com o João uma semana", "Reunião com o João", "25/12 10:00", "11:00"),
    ("passa a academia de amanhã para sábado às 9h", "Academia", "19/12 09:00", "10:00"),
    ("transfere a reunião com o João para semana que vem", "Reunião com o João", "25/12 10:00", "11:00"),
    ("reagenda a reunião com o joão para dia 22 das 14h às 16h", "Reunião com o João", "22/12 14:00", "16:00"),
    ("preciso mudar o dentista para 20/12 às 10:30", "Dentista", "20/12 10:30", "11:30"),
    ("o dentista mudou para sexta às 15h", "Dentista", "18/12 15:00", "16:00"),
    ("minha reunião com o João foi adiada para segunda", "Reunião com o João", "21/12 10:00", "11:00"),
    ("muda o dentista para as 3h", "Dentista", None, None),  # 15h: é o horário em que já está
    ("remarca o dentista para o dia seguinte", "Dentista", "18/12 15:00", "16:00"),
    ("move the dentista to friday at 4pm", "Dentista", "18/12 16:00", "17:00"),
])
def test_acha_o_evento_e_o_novo_horario(texto, titulo, inicio, fim):
    achado, novo, motivo = _ler(texto)
    assert achado == titulo
    if inicio is None:
        assert motivo == "remarcar_igual"
    else:
        assert novo == (inicio, fim), motivo


def test_dia_inteiro_muda_de_dia_e_pode_ganhar_hora():
    evento = AGENDA[-1]
    evento = {**evento, "fim": evento["inicio"] + timedelta(days=1)}
    novo, _ = remarcar_evento.novo_horario(remarcar_evento.ler("passa o aniversário da Ana para dia 27"), evento, AGORA)
    assert novo["dia_inteiro"] and novo["inicio"].day == 27 and novo["fim"].day == 28
    novo, _ = remarcar_evento.novo_horario(
        remarcar_evento.ler("passa o aniversário da Ana para dia 27 às 19h"), evento, AGORA)
    assert not novo["dia_inteiro"] and novo["fim"] - novo["inicio"] == timedelta(hours=1)


@pytest.mark.parametrize("texto,motivo", [
    ("remarca o dentista para hoje às 9h", "evento_no_passado"),
    ("remarca o dentista", "remarcar_sem_quando"),
    ("remarca o dentista de amanhã", "remarcar_sem_quando"),
    ("passa o dentista para sexta ou sábado", "remarcar_sem_quando"),
    ("muda o dentista para toda terça às 8h", "remarcar_so_um_dia"),
])
def test_sem_novo_horario_valido(texto, motivo):
    assert _ler(texto)[1:] == (None, motivo)


@pytest.mark.parametrize("texto", [
    "muda o tema para escuro", "passa o texto para inglês", "configure nome para Jarvis", "muda a voz para feminina",
    "manda um e-mail para ana@exemplo.com dizendo que a reunião mudou para sexta", "como remarcar uma passagem aérea?",
    "marca dentista amanhã às 15h", "quando a capital mudou para Brasília?", "traduz: a reunião mudou para sexta",
    "passa a reunião para sexta e avisa ana@exemplo.com", "me lembra de remarcar o dentista"])
def test_outros_pedidos_nao_sao_remarcar(texto):
    assert remarcar_evento.ler(texto) is None


def test_varios_com_o_mesmo_nome_nao_escolhe():
    situacao, achados = remarcar_evento.achar(remarcar_evento.ler("passa a academia para sábado"), AGENDA, AGORA)
    assert situacao == "varios" and len(achados) == 2


# ---------- chat ----------

@pytest.fixture
def agenda(monkeypatch):
    agora = datetime.now().astimezone()
    estado = {"eventos": [_ev("Dentista", 1, base=agora), _ev("Academia", 2, 19, base=agora)], "movidos": []}
    monkeypatch.setattr(google_agenda, "listar_eventos", lambda agora, dias=365: estado["eventos"])
    monkeypatch.setattr(google_agenda, "mover_evento", lambda i, e: estado["movidos"].append((i, e)))
    for proibida in ("criar_evento", "apagar_evento", "alterar_evento"):
        monkeypatch.setattr(google_agenda, proibida, lambda *a: pytest.fail("não pode"))
    return estado


def test_pede_confirmacao_e_so_depois_muda(modelo, agenda):
    r = orchestrator.handle_command("passa o dentista de amanhã para as 17h", "c1")
    assert r["source"] == "acao_proposta" and modelo["chamadas"] == [] and agenda["movidos"] == []
    assert r["acao_pendente"]["tipo"] == "remarcar_evento"
    assert "15:00" in r["response"] and "17:00" in r["response"]
    r = orchestrator.handle_command("sim", "c1")
    ((evento_id, novo),) = agenda["movidos"]
    assert r["source"] == "acao_confirmada" and "17:00" in r["response"]
    assert evento_id == "Dentista-1-15" and novo["inicio"].hour == 17 and novo["fim"].hour == 18


def test_avisa_quando_ja_ha_algo_no_horario(modelo, agenda):
    r = orchestrator.handle_command("passa o dentista de amanhã para daqui a 2 dias às 19h", "c1")
    assert r["source"] == "acao_proposta" and "Academia" in r["response"]


@pytest.mark.parametrize("resposta", ["não", "cancela"])
def test_nao_mantem_o_evento_como_estava(modelo, agenda, resposta):
    orchestrator.handle_command("passa o dentista de amanhã para as 17h", "c1")
    assert orchestrator.handle_command(resposta, "c1")["response"] == i18n.t("remarcar_cancelada")
    assert agenda["movidos"] == []


def test_sem_novo_horario_pergunta(modelo, agenda):
    r = orchestrator.handle_command("remarca o dentista", "c1")
    assert r["source"] == "acao_invalida" and r["response"] == i18n.t("remarcar_sem_quando")


def test_por_voz_nao_muda(modelo, agenda):
    orchestrator.handle_command("passa o dentista de amanhã para as 17h", "c1")
    assert orchestrator.handle_command("sim", "c1", origem="voz")["source"] == "confirmar_por_voz"
    assert agenda["movidos"] == []


def test_verbo_comum_sem_evento_na_agenda_segue_para_o_modelo(modelo, agenda):
    modelo["resposta"] = {"conteudo": "certo", "chamadas": []}
    assert orchestrator.handle_command("passa o prazo do relatório para sexta", "c1")["response"] == "certo"
    r = orchestrator.handle_command("remarca o psicólogo para sexta", "c1")
    assert r["response"] == i18n.t("remarcar_nenhum")


def test_falha_do_google_mantem_e_avisa(modelo, agenda, monkeypatch):
    acao = orchestrator.handle_command("passa o dentista de amanhã para as 17h", "c1")["acao_pendente"]

    def falha(*a):
        raise google_agenda.ErroAgenda("x")
    monkeypatch.setattr(google_agenda, "mover_evento", falha)
    assert acoes.confirmar(acao["id"]) == {"status": "falhou", "response": i18n.t("remarcar_falhou")}


def test_mover_so_mexe_no_horario(banco_temporario, monkeypatch):
    pedidos = []
    monkeypatch.setattr(google_agenda, "_access_token", lambda: "tok")
    monkeypatch.setattr(google_agenda.requests, "patch", lambda url, **k: pedidos.append((url, k)) or Resp(200, {}))
    google_agenda.mover_evento("a/b", {**AGENDA[0], "local": "Rua X"})
    ((url, k),) = pedidos
    assert url.endswith("/a%2Fb") and set(k["json"]) == {"start", "end"}
    assert k["json"]["start"] == {"dateTime": AGENDA[0]["inicio"].isoformat(), "date": None}
