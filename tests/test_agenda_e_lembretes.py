"""Pedidos que tanto a agenda quanto os lembretes poderiam responder: "me lembra" é lembrete, "marca" é evento."""
from datetime import datetime

import pytest

from app import google_agenda, lembretes, orchestrator
from tests.test_desmarcar_evento import _ev
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)


@pytest.fixture
def cheio(modelo, monkeypatch):  # noqa: F811
    """Dentista e academia na agenda; luz e remédio nos lembretes."""
    agora = datetime.now().astimezone()
    eventos = [_ev("Dentista", 1, base=agora),
               *({**_ev("Academia", d, 7, base=agora), "id": f"a{d}", "serie": "s1"} for d in (2, 9))]
    monkeypatch.setattr(google_agenda, "conectado", lambda: True)
    monkeypatch.setattr(google_agenda, "listar_eventos", lambda *a, **k: eventos)
    for nome in ("criar_evento", "apagar_evento", "mover_evento"):
        monkeypatch.setattr(google_agenda, nome, lambda *a: pytest.fail("sem confirmação"))
    lembretes.criar_da_frase("pagar a luz amanhã às 10h", agora)
    lembretes.criar_da_frase("tomar remédio todo dia às 8h", agora)
    modelo["resposta"] = {"conteudo": "", "chamadas": [{"nome": "criar_evento", "argumentos": {
        "titulo": "Yoga", "inicio": agora.replace(hour=18, minute=0, second=0, microsecond=0).isoformat()}}]}
    return modelo


@pytest.mark.parametrize("texto,source,tipo", [
    ("me lembra de regar as plantas de segunda a sexta às 8h", "lembrete", None),
    ("me lembra do dentista amanhã às 14h", "lembrete", None),
    ("me lembra de remarcar o dentista amanhã às 9h", "lembrete", None),
    ("marca yoga toda terça e quinta às 18h", "acao_proposta", "criar_evento"),
    ("passa o dentista para daqui a 3 dias às 16h", "acao_proposta", "remarcar_evento"),
    ("adia o dentista em 1 hora", "acao_proposta", "remarcar_evento"),
    ("o dentista mudou para daqui a 3 dias às 16h", "acao_proposta", "remarcar_evento"),
    ("desmarca o dentista", "acao_proposta", "desmarcar_evento"),
    ("cancela o dentista de amanhã", "acao_proposta", "desmarcar_evento"),
    ("desmarca todas as academias", "acao_proposta", "desmarcar_evento"),
    ("adia o lembrete da luz para daqui a 2 dias", "lembrete", None),
    ("adia pagar a luz para daqui a 2 dias às 20h", "lembrete", None),
    ("muda o lembrete do remédio para as 9h", "lembrete", None),
    ("cancela o lembrete da luz", "lembrete", None),
])
def test_quem_responde(cheio, texto, source, tipo):
    r = orchestrator.handle_command(texto, "c1")
    assert (r["source"], (r.get("acao_pendente") or {}).get("tipo")) == (source, tipo), r["response"]


def test_o_que_tenho_amanha_traz_os_dois(cheio):
    r = orchestrator.handle_command("o que tenho amanhã?", "c1")["response"]
    assert "Dentista" in r and "pagar a luz" in r


@pytest.mark.parametrize("texto,source", [
    ("adia o dentista em 1 hora", "acao_proposta"),
    ("passa o dentista para daqui a 3 dias às 16h", "acao_proposta"),
    ("adia o lembrete do dentista para daqui a 3 dias", "lembrete"),
    ("adia ligar para o dentista para daqui a 3 dias", "lembrete"),
])
def test_mesmo_nome_nos_dois_vale_o_evento_e_pede_confirmacao(cheio, texto, source):
    agora = datetime.now().astimezone()
    lembretes.criar_da_frase("ligar para o dentista amanhã às 11h", agora)
    antes = lembretes.abertos(agora)
    assert orchestrator.handle_command(texto, "c1")["source"] == source
    assert (lembretes.abertos(agora) == antes) is (source == "acao_proposta")


def test_agenda_fora_do_ar_nao_atrapalha_os_lembretes(cheio, monkeypatch):
    def falha(*a, **k):
        raise google_agenda.SemConexao("x")
    monkeypatch.setattr(google_agenda, "listar_eventos", falha)
    assert orchestrator.handle_command("adia pagar a luz para daqui a 2 dias às 20h", "c1")["source"] == "lembrete"
