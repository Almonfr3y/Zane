"""Aviso antes do compromisso, conflitos de horário e duração que ninguém pediu. Nada chama o Google nem o modelo."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import agenda_do_dia, aviso_compromisso as av, config, corrige_evento, google_agenda, main, orchestrator
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)

AGORA = datetime.now().astimezone().replace(microsecond=0)


def ev(titulo, minutos, dura=60, **kw):
    inicio = AGORA + timedelta(minutes=minutos)
    return {"id": titulo, "titulo": titulo, "inicio": inicio, "fim": inicio + timedelta(minutes=dura), "dia_inteiro": False, **kw}


@pytest.fixture
def agenda(banco_temporario, monkeypatch):
    estado = {"eventos": [], "leituras": 0, "erro": None}

    def listar(agora, dias=365):
        estado["leituras"] += 1
        if estado["erro"]:
            raise estado["erro"]
        return [e for e in estado["eventos"] if e["fim"] > agora]
    monkeypatch.setattr(google_agenda, "conectado", lambda: True)
    monkeypatch.setattr(google_agenda, "listar_eventos", listar)
    monkeypatch.setattr(av, "_eventos", [])
    monkeypatch.setattr(av, "_tentou_em", None)
    return estado


def nomes(agora=AGORA):
    return [c["id"] for c in av.para_avisar(agora)]


def test_avisa_so_perto_da_hora_e_uma_vez(agenda):
    agenda["eventos"] = [ev("Dentista", 30), ev("Feriado", 5, dia_inteiro=True), ev("Começou", -5)]
    av.atualizar(AGORA)
    assert nomes() == []
    perto = AGORA + timedelta(minutes=20)
    (c,) = av.para_avisar(perto)
    assert c["id"] == "Dentista" and c["minutos"] == 10
    assert av.marcar_avisado(c["id"], c["inicio"]) and not av.marcar_avisado(c["id"], c["inicio"])
    assert nomes(perto) == []


def test_remarcado_avisa_de_novo_e_cancelado_nao_avisa(agenda):
    agenda["eventos"] = [ev("Dentista", 5)]
    av.atualizar(AGORA)
    av.marcar_avisado("Dentista", av.para_avisar(AGORA)[0]["inicio"])
    agenda["eventos"] = [ev("Dentista", 9)]
    av.atualizar(AGORA + timedelta(minutes=1))
    assert nomes(AGORA + timedelta(minutes=1)) == ["Dentista"]
    agenda["eventos"] = []
    av.atualizar(AGORA + timedelta(minutes=2))
    assert nomes(AGORA + timedelta(minutes=2)) == []


def test_nao_le_a_agenda_toda_hora_e_aguenta_ficar_sem_internet(agenda):
    agenda["eventos"] = [ev("Dentista", 60)]
    for m in range(5):
        av.atualizar(AGORA + timedelta(minutes=m))
    assert agenda["leituras"] == 1
    agenda["erro"] = google_agenda.SemConexao("x")
    av.atualizar(AGORA + timedelta(minutes=52))
    assert nomes(AGORA + timedelta(minutes=52)) == ["Dentista"]


def test_desligado_nao_le_nem_avisa(agenda):
    config.set_setting("aviso_compromisso_min", "0")
    agenda["eventos"] = [ev("Dentista", 5)]
    av.atualizar(AGORA)
    assert agenda["leituras"] == 0 and nomes() == []
    for ruim in ("-1", "121", "x"):
        with pytest.raises(ValueError):
            config.set_setting("aviso_compromisso_min", ruim)


def test_aviso_mostra_o_que_esta_no_mesmo_horario(agenda):
    agenda["eventos"] = [ev("Dentista", 5), ev("Reunião", 20)]
    av.atualizar(AGORA)
    assert "No mesmo horário: Reunião" in av.para_avisar(AGORA)[0]["texto"]


def test_api(agenda):
    c = TestClient(main.app, headers={"X-API-Key": "test-api-key"})
    assert TestClient(main.app).get("/agenda/avisos").status_code in (401, 403)
    agenda["eventos"] = [ev("Dentista", 5)]
    av.atualizar(AGORA)
    (a,) = c.get("/agenda/avisos").json()
    assert c.post("/agenda/avisos/avisado", json={"id": a["id"], "inicio": a["inicio"]}).json() == {"marcado": True}
    assert c.get("/agenda/avisos").json() == []


def test_o_dia_mostra_conflito_uma_vez(agenda):
    hoje = AGORA.replace(hour=10, minute=0, second=0)
    a, b = ({**ev(n, 0), "inicio": hoje + timedelta(minutes=m), "fim": hoje + timedelta(minutes=m + 60)} for n, m in (("Dentista", 0), ("Reunião", 30)))
    texto = agenda_do_dia.formatar([a, b], [hoje.date()])
    assert texto.count("mesmo horário") == 1 and "Dentista e Reunião" in texto
    assert "mesmo horário" not in agenda_do_dia.formatar([a], [hoje.date()])


@pytest.mark.parametrize("minutos,avisa", [(30, True), (60, False)])
def test_marcar_por_cima_avisa_e_ainda_pergunta(modelo, monkeypatch, minutos, avisa):  # noqa: F811
    amanha = (AGORA + timedelta(days=1)).replace(hour=15, minute=0, second=0)
    outro = {**ev("Dentista", 0), "inicio": amanha + timedelta(minutes=minutos), "fim": amanha + timedelta(minutes=minutos + 60)}
    monkeypatch.setattr(google_agenda, "conectado", lambda: True)
    monkeypatch.setattr(google_agenda, "listar_eventos", lambda *a, **k: [outro])
    modelo["resposta"] = {"conteudo": "", "chamadas": [{"nome": "criar_evento", "argumentos": {"titulo": "Yoga", "inicio": amanha.isoformat()}}]}
    r = orchestrator.handle_command("marca yoga amanhã às 15h", "c1")
    assert r["source"] == "acao_proposta" and ("você já tem: Dentista" in r["response"]) is avisa


@pytest.mark.parametrize("texto,fica", [
    ("marca vitamina amanhã às 7h30", False), ("coloca vitamina todo dia às 7h30", False), ("marca prova dia 10 às 9h", False),
    ("marca reunião amanhã às 15 horas", False),
    ("marca reunião amanhã das 7h às 8h", True), ("marca reunião amanhã 7-8", True), ("marca reunião amanhã às 7h por 30 minutos", True),
    ("marca reunião amanhã das 7 até as 8", True), ("marca reunião de 2 horas amanhã às 7h", True),
    ("schedule a meeting tomorrow from 7am to 8am", True),
])
def test_fim_so_se_a_pessoa_falou_dele(texto, fica):
    amanha = (AGORA + timedelta(days=1)).replace(hour=7, minute=30, second=0)
    args = {"titulo": "X", "inicio": amanha.isoformat(), "fim": (amanha + timedelta(minutes=5)).isoformat()}
    assert bool(corrige_evento.corrigir(args, texto, AGORA).get("fim")) is fica
