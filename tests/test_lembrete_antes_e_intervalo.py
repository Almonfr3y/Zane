"""Lembrete contado de um compromisso da agenda, e de tanto em tanto tempo. Quarta, 16/12/2026, 14h."""
from datetime import datetime, timedelta, timezone

import pytest

from app import google_agenda, lembretes, orchestrator
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)

BR = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 16, 14, 0, tzinfo=BR)


def ev(titulo, dia, h, dia_inteiro=False, dura=1):
    inicio = datetime(2026, 12, dia, h, tzinfo=BR)
    return {"id": f"{titulo}{dia}", "titulo": titulo, "inicio": inicio, "fim": inicio + timedelta(hours=dura), "dia_inteiro": dia_inteiro}


@pytest.fixture
def agenda(banco_temporario, monkeypatch):
    eventos = [ev("Dentista", 17, 15), ev("Academia", 18, 7), ev("Academia", 21, 7), ev("Reunião com o João", 18, 10),
               ev("Reunião com a Ana", 22, 10), ev("Aniversário da Bia", 20, 0, True, 24)]
    monkeypatch.setattr(google_agenda, "conectado", lambda: True)
    monkeypatch.setattr(google_agenda, "listar_eventos", lambda *a, **k: eventos)
    return eventos


def diz(texto, agora=AGORA):
    r = lembretes.responder(texto, agora)
    return r and r["response"]


def guardados(agora=AGORA):
    return [(l["texto"], l["quando"][:16]) for l in lembretes.abertos(agora) if l["quando"]]


@pytest.mark.parametrize("pedido,texto,quando", [
    ("me avisa 30 minutos antes do dentista", "Dentista", "2026-12-17T14:30"),
    ("me avisa meia hora antes do dentista de amanhã", "Dentista", "2026-12-17T14:30"),
    ("Zane, me lembra uma hora e meia antes do dentista", "Dentista", "2026-12-17T13:30"),
    ("me lembra de levar os exames 1 hora antes do dentista", "levar os exames", "2026-12-17T14:00"),
    ("me lembra 1 hora antes do dentista de levar os exames", "levar os exames", "2026-12-17T14:00"),
    ("me avisa antes do dentista", "Dentista", "2026-12-17T14:30"),
    ("me avisa 15 min antes da academia", "Academia", "2026-12-18T06:45"),
    ("me lembra na véspera da reunião com a Ana de imprimir o contrato", "imprimir o contrato", "2026-12-21T10:00"),
    ("me lembra 1 dia antes do aniversário da Bia de comprar o presente", "comprar o presente", "2026-12-19T09:00"),
    ("me avisa 10 minutinhos antes do dentista", "Dentista", "2026-12-17T14:50"),
    ("me avisa quando faltar 15 minutos para o dentista", "Dentista", "2026-12-17T14:45"),
    ("remind me 20 minutes before the dentista", "Dentista", "2026-12-17T14:40"),
])
def test_antes_do_compromisso(agenda, pedido, texto, quando):
    resposta = diz(pedido)
    assert guardados() == [(texto, quando)], resposta
    assert "O compromisso é" in resposta


@pytest.mark.parametrize("pedido,trecho", [
    ("me avisa 30 minutos antes do cinema", "Não encontrei"),
    ("me avisa 10 minutos antes da reunião", "mais de um"),
    ("me avisa 3 dias antes do dentista", "Falta menos"),
    ("me avisa 5 min antes de cada compromisso", "Já aviso antes"),
    ("me lembra de beber água de hora em hora até as 18h", "não sei repetir"),
    ("me lembra de ligar pra vó uma vez por semana", "não sei repetir"),
])
def test_sem_certeza_nao_guarda(agenda, pedido, trecho):
    assert trecho in diz(pedido) and lembretes.abertos(AGORA) == []


def test_antes_do_que_nao_esta_na_agenda_segue_como_antes(agenda):
    assert "Sem data" in diz("me lembra de tomar o remédio antes do almoço")
    assert "amanhã às 08:00" in diz("me lembra de tomar o remédio antes do café amanhã às 8h")
    assert diz("me avisa antes de chover") is None
    assert diz("me lembra o que tem antes do dentista") is None


def test_agenda_fora_do_ar_diz_e_nao_guarda(ambiente, monkeypatch):  # noqa: F811
    def falha(*a, **k):
        raise google_agenda.SemConexao("x")
    monkeypatch.setattr(google_agenda, "listar_eventos", falha)
    r = orchestrator.handle_command("me avisa 30 minutos antes do dentista", "c1")
    assert r["source"] == "lembrete" and lembretes.abertos(datetime.now().astimezone()) == []


@pytest.mark.parametrize("pedido,texto,quando,descricao", [
    ("me lembra de beber água de 2 em 2 horas", "beber água", "2026-12-16T16:00", "a cada 2 horas"),
    ("me lembra de beber água de duas em duas horas das 8h às 20h", "beber água", "2026-12-16T16:00", "a cada 2 horas, das 08:00 às 20:00"),
    ("me lembra de tomar o antibiótico de 8 em 8 horas a partir das 22h", "tomar o antibiótico", "2026-12-16T22:00", "a cada 8 horas"),
    ("me lembra a cada 30 minutos de levantar", "levantar", "2026-12-16T14:30", "a cada 30 minutos"),
    ("me lembra de tomar dipirona de 6 em 6h", "tomar dipirona", "2026-12-16T20:00", "a cada 6 horas"),
    ("me lembra de tomar amoxicilina de 8/8h", "tomar amoxicilina", "2026-12-16T22:00", "a cada 8 horas"),
    ("me lembra de alongar de meia em meia hora", "alongar", "2026-12-16T14:30", "a cada 30 minutos"),
    ("me lembra de regar a horta em dias alternados às 7h", "regar a horta", "2026-12-17T07:00", "a cada 2 dias"),
    ("me lembra de hora em hora de levantar", "levantar", "2026-12-16T15:00", "a cada hora"),
    ("me lembra de beber água a cada hora entre 9h e 18h", "beber água", "2026-12-16T15:00", "a cada hora, das 09:00 às 18:00"),
    ("me lembra de trocar o curativo dia sim dia não", "trocar o curativo", "2026-12-18T09:00", "a cada 2 dias"),
    ("me lembra de alongar toda hora", "alongar", "2026-12-16T15:00", "a cada hora"),
    ("me lembra de regar as plantas a cada 2 dias", "regar as plantas", "2026-12-18T09:00", "a cada 2 dias"),
    ("me lembra de regar as plantas a cada 3 dias às 18h", "regar as plantas", "2026-12-16T18:00", "a cada 3 dias"),
    ("me lembra de trocar a lente a cada 15 dias a partir de amanhã às 7h", "trocar a lente", "2026-12-17T07:00", "a cada 15 dias"),
])
def test_intervalo(banco_temporario, pedido, texto, quando, descricao):
    resposta = diz(pedido)
    assert guardados() == [(texto, quando)] and descricao in resposta


def test_janela_pula_a_noite_e_atraso_nao_empurra(banco_temporario):
    diz("me lembra de beber água de 2 em 2 horas das 8h às 20h")
    (l,) = lembretes.abertos(AGORA)
    as_20 = datetime(2026, 12, 16, 20, 10, tzinfo=BR)
    assert lembretes.concluir(l["id"], as_20)["quando"][:16] == "2026-12-17T08:00"
    diz("me lembra de tomar o antibiótico de 8 em 8 horas a partir das 22h")
    (r,) = [x for x in lembretes.abertos(AGORA) if "antib" in x["texto"]]
    tarde = datetime(2026, 12, 16, 22, 40, tzinfo=BR)
    assert lembretes.concluir(r["id"], tarde)["quando"][:16] == "2026-12-17T06:00"


def test_pc_desligado_avisa_uma_vez_so(banco_temporario):
    diz("me lembra de beber água de 2 em 2 horas")
    depois = AGORA + timedelta(days=30, minutes=5)
    (aviso,) = lembretes.para_avisar(depois)
    assert aviso["quando"][:16] == "2027-01-15T14:00"


def _muda(monkeypatch, evento):
    monkeypatch.setattr(google_agenda, "ler_evento", lambda i, agora: evento)
    lembretes.acompanhar_agenda(AGORA)
    (l,) = lembretes.abertos(AGORA)
    return l["texto"], l["quando"][:16]


def test_lembrete_acompanha_o_compromisso(agenda, monkeypatch):
    diz("me avisa 30 minutos antes do dentista")
    assert _muda(monkeypatch, agenda[0]) == ("Dentista", "2026-12-17T14:30")
    assert _muda(monkeypatch, ev("Dentista", 18, 16)) == ("Dentista", "2026-12-18T15:30")
    # Antecipado para dali a pouco: avisa já.
    cedo = {**ev("Dentista", 16, 14), "inicio": AGORA + timedelta(minutes=10)}
    assert _muda(monkeypatch, cedo) == ("Dentista", "2026-12-16T14:00")
    assert len(lembretes.para_avisar(AGORA)) == 1


def test_compromisso_cancelado_o_lembrete_fica_e_diz(agenda, monkeypatch):
    diz("me lembra de levar os exames 1 hora antes do dentista")
    esperado = ("levar os exames (o compromisso foi cancelado)", "2026-12-17T14:00")
    assert _muda(monkeypatch, None) == esperado == _muda(monkeypatch, None)


def test_adiado_pela_pessoa_deixa_de_acompanhar(agenda, monkeypatch):
    diz("me avisa 30 minutos antes do dentista")
    diz("adia o lembrete do dentista para amanhã às 10h")
    assert _muda(monkeypatch, ev("Dentista", 18, 16)) == ("Dentista", "2026-12-17T10:00")


def test_tabela_antiga_ganha_as_colunas(banco_temporario):
    from app.database import get_connection
    with get_connection() as conn:
        conn.execute("DROP TABLE IF EXISTS lembretes")
        conn.execute("CREATE TABLE lembretes (id INTEGER PRIMARY KEY AUTOINCREMENT, texto TEXT NOT NULL, quando REAL, tem_hora INTEGER NOT NULL DEFAULT 0, "
                     "avisar INTEGER NOT NULL DEFAULT 1, repete TEXT, hora TEXT, situacao TEXT NOT NULL DEFAULT 'aberto', avisado_em TEXT, "
                     "criado_em TEXT NOT NULL, atualizado_em TEXT NOT NULL)")
        conn.execute("INSERT INTO lembretes (texto, criado_em, atualizado_em) VALUES ('antigo', 'x', 'x')")
        conn.commit()
    assert [l["texto"] for l in lembretes.abertos(AGORA)] == ["antigo"]
    lembretes.acompanhar_agenda(AGORA)


@pytest.mark.parametrize("status,corpo,espera", [
    (404, {}, None), (200, {"id": "a", "status": "cancelled"}, None),
    (200, {"id": "a", "status": "confirmed", "summary": "Dentista", "start": {"dateTime": "2026-12-17T15:00:00-03:00"},
           "end": {"dateTime": "2026-12-17T16:00:00-03:00"}}, "Dentista"),
])
def test_ler_evento_do_google(monkeypatch, status, corpo, espera):
    class Resp:
        status_code = status
        def json(self): return corpo  # noqa: E704
    monkeypatch.setattr(google_agenda, "_access_token", lambda: "t")
    monkeypatch.setattr(google_agenda, "_pedir", lambda *a, **k: Resp())
    e = google_agenda.ler_evento("a", AGORA)
    assert (e and e["titulo"]) == espera


def test_recusado_nao_avisa(monkeypatch):
    item = {"id": "a", "summary": "Festa", "start": {"dateTime": "2026-12-16T14:05:00-03:00"}, "end": {"dateTime": "2026-12-16T15:00:00-03:00"},
            "attendees": [{"self": True, "responseStatus": "declined"}]}
    assert google_agenda._ler_evento(item, BR)["recusado"]
    assert not google_agenda._ler_evento({**item, "attendees": [{"responseStatus": "declined"}]}, BR)["recusado"]
