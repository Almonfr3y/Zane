"""Eventos que se repetem ("academia toda segunda e quarta às 7h"): leitura por código, sem rede."""
from datetime import datetime, timedelta

import pytest

from app import corrige_evento, ferramentas, google_agenda, i18n, orchestrator, repeticao
from tests.test_desmarcar_evento import AGORA, _ev
from tests.test_google_agenda import Resp
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)

HOJE = AGORA.date()  # quarta, 16/12/2026, 14h


@pytest.mark.parametrize("texto,regra", [
    ("marca academia toda segunda às 7h", "FREQ=WEEKLY;BYDAY=MO"),
    ("marca academia toda segunda e quarta às 7h", "FREQ=WEEKLY;BYDAY=MO,WE"),
    ("marca academia todas as segundas, quartas e sextas às 7h", "FREQ=WEEKLY;BYDAY=MO,WE,FR"),
    ("agenda inglês às terças e quintas às 19h", "FREQ=WEEKLY;BYDAY=TU,TH"),
    ("marca remédio todo dia às 8h", "FREQ=DAILY"),
    ("marca remédio todos os dias às 8h", "FREQ=DAILY"),
    ("marca daily de segunda a sexta às 9h", "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"),
    ("marca daily todo dia útil às 9h", "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"),
    ("marca pagar aluguel todo dia 5 às 9h", "FREQ=MONTHLY;BYMONTHDAY=5"),
    ("marca pagar aluguel dia 5 de todo mês às 9h", "FREQ=MONTHLY;BYMONTHDAY=5"),
    ("marca terapia sexta às 15h a cada 15 dias", "FREQ=WEEKLY;INTERVAL=2;BYDAY=FR"),
    ("marca terapia toda sexta às 15h por 8 semanas", "FREQ=WEEKLY;BYDAY=FR;COUNT=8"),
    ("marca aula toda terça e quinta às 15h por 2 semanas", "FREQ=WEEKLY;BYDAY=TU,TH;COUNT=4"),
    ("marca fisioterapia toda sexta às 15h, 10 vezes", "FREQ=WEEKLY;BYDAY=FR;COUNT=10"),
    ("marca aula toda sexta às 15h até 30/06", "FREQ=WEEKLY;BYDAY=FR;UNTIL=20270701T025959Z"),
    ("book gym every monday at 7am", "FREQ=WEEKLY;BYDAY=MO"),
])
def test_regra(texto, regra):
    assert repeticao.ler(texto, AGORA)["regra"] == "RRULE:" + regra


@pytest.mark.parametrize("texto", [
    "marca dentista sexta às 15h", "marca reunião com todos na segunda às 9h", "marca viagem de segunda às 9h até sexta às 18h",
    "marca reunião com toda a equipe terça às 10h", "marca almoço segunda às 12h", "marca segunda reunião de vendas amanhã às 10h",
    "marca curso por 3 dias a partir de segunda às 9h", "marca o evento o dia todo na sexta"])
def test_sem_repeticao(texto):
    assert repeticao.ler(texto, AGORA) is None


@pytest.mark.parametrize("texto,do_modelo,titulo,inicio", [
    ("marca academia toda segunda e quarta às 7h", "2026-12-17T07:00:00-03:00", "Academia", "21/12 07:00"),
    ("marca academia toda segunda e quarta às 19h", "2026-12-21T19:00:00-03:00", "Academia", "16/12 19:00"),
    ("marca remédio todo dia às 8h", "2026-12-16T08:00:00-03:00", "Remédio", "17/12 08:00"),
    ("marca remédio todo dia às 20h", "2026-12-17T20:00:00-03:00", "Remédio", "16/12 20:00"),
    ("marca pagar aluguel todo dia 5 às 9h", "2026-12-17T09:00:00-03:00", "Pagar aluguel", "05/01 09:00"),
    ("marca terapia sexta às 15h a cada 15 dias", "2026-12-17T15:00:00-03:00", "Terapia", "18/12 15:00"),
    ("marca aula de inglês toda terça às 19h a partir de 10/01", "2026-12-17T19:00:00-03:00", "Aula de inglês", "12/01 19:00"),
    ("marca aula toda sexta às 15h até 30/06", "2027-06-30T15:00:00-03:00", "Aula", "18/12 15:00"),
])
def test_primeiro_dia_e_nome(texto, do_modelo, titulo, inicio):
    args = corrige_evento.corrigir({"titulo": "Compromisso", "inicio": do_modelo}, texto, AGORA)
    evento, motivo = ferramentas.validar_evento(args, AGORA)
    assert motivo is None and evento["titulo"] == titulo
    assert evento["inicio"].strftime("%d/%m %H:%M") == inicio
    assert evento["fim"] - evento["inicio"] == timedelta(hours=1)
    assert evento["repeticao"][0].startswith("RRULE:") and evento["fuso"]


def test_modelo_nao_inventa_repeticao():
    args = corrige_evento.corrigir({"titulo": "Dentista", "inicio": "2026-12-18T15:00:00-03:00", "repeticao": ["RRULE:FREQ=DAILY"]},
                                   "marca dentista sexta às 15h", AGORA)
    evento, _ = ferramentas.validar_evento(args, AGORA)
    assert not evento.get("repeticao")


def test_descricao_diz_que_repete():
    r = repeticao.ler("marca academia toda segunda e quarta às 7h até 30/06", AGORA)
    assert repeticao.descrever(r["regra"], "pt-BR", AGORA.tzinfo) == "toda segunda e quarta, até 30/06/2027"
    assert repeticao.descrever("RRULE:FREQ=MONTHLY;BYMONTHDAY=5", "pt-BR") == "todo dia 5"
    assert repeticao.descrever("RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=SA;COUNT=4", "pt-BR") == "sábado, a cada 2 semanas, 4 vezes"
    assert repeticao.descrever("RRULE:FREQ=WEEKLY;BYDAY=SA,SU", "pt-BR") == "todo sábado e domingo"
    assert repeticao.descrever("RRULE:FREQ=DAILY", "en") == "every day"


def test_proposta_mostra_e_cria_a_serie(modelo, monkeypatch):
    criados = []
    monkeypatch.setattr(google_agenda, "criar_evento", lambda e: criados.append(e) or {"id": "1", "link": None})
    inicio = (datetime.now().astimezone() + timedelta(days=1)).replace(hour=7, minute=0, second=0, microsecond=0)
    modelo["resposta"] = {"conteudo": "", "chamadas": [
        {"nome": "criar_evento", "argumentos": {"titulo": "Academia", "inicio": inicio.isoformat()}}]}
    r = orchestrator.handle_command("marca academia toda segunda e quarta às 7h", "c1")
    assert "toda segunda e quarta" in r["response"]
    orchestrator.handle_command("sim", "c1")
    assert criados[0]["repeticao"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO,WE"]


def test_google_recebe_a_regra_e_o_fuso(banco_temporario, monkeypatch):
    pedidos = []
    monkeypatch.setattr(google_agenda, "_access_token", lambda: "tok")
    monkeypatch.setattr(google_agenda.requests, "post", lambda url, **k: pedidos.append(k["json"]) or Resp(200, {"id": "1"}))
    evento = {**_ev("Academia", 1), "repeticao": ["RRULE:FREQ=DAILY"], "fuso": "America/Sao_Paulo"}
    google_agenda.criar_evento(evento)
    assert pedidos[0]["recurrence"] == ["RRULE:FREQ=DAILY"]
    assert pedidos[0]["start"]["timeZone"] == pedidos[0]["end"]["timeZone"] == "America/Sao_Paulo"


# ---------- desmarcar a série ----------

@pytest.mark.parametrize("texto,apagado", [
    ("desmarca todas as academias", "serie-1"),
    ("cancela a academia de sempre, todas", "serie-1"),
    ("desmarca a academia de amanhã", "a1"),
])
def test_desmarcar_a_serie_ou_so_um_dia(modelo, monkeypatch, texto, apagado):
    agora, apagados = datetime.now().astimezone(), []
    eventos = [{**_ev("Academia", d, 7, base=agora), "id": f"a{d}", "serie": "serie-1"} for d in (1, 3, 8)]
    monkeypatch.setattr(google_agenda, "listar_eventos", lambda agora, dias=365: eventos)
    monkeypatch.setattr(google_agenda, "apagar_evento", apagados.append)
    r = orchestrator.handle_command(texto, "c1")
    assert r["source"] == "acao_proposta", r["response"]
    assert (i18n.t("desmarcar_serie") in r["response"]) is (apagado == "serie-1")
    orchestrator.handle_command("sim", "c1")
    assert apagados == [apagado]
