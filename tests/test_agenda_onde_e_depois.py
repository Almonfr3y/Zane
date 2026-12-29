"""\"Onde é a reunião?\" e \"o que tem depois do dentista?\", lidos da agenda. Terça, 29/12/2026, 13h."""
from datetime import datetime, timedelta, timezone

import pytest

from app import agenda_do_dia, google_agenda

BR = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 29, 13, 0, tzinfo=BR)


def ev(titulo, dia, h, local=None):
    inicio = datetime(2026, 12, dia, h, tzinfo=BR)
    return {"id": f"{titulo}{dia}", "titulo": titulo, "inicio": inicio, "fim": inicio + timedelta(hours=1), "dia_inteiro": False, "local": local}


@pytest.fixture(autouse=True)
def agenda(banco_temporario, monkeypatch):
    monkeypatch.setattr(google_agenda, "conectado", lambda: True)
    monkeypatch.setattr(google_agenda, "listar_eventos", lambda *a, **k: [
        ev("Academia", 30, 7), ev("Dentista", 30, 15, "Rua Sete, 100"), ev("Mercado", 30, 17), ev("Reunião com o João", 31, 10)])


@pytest.mark.parametrize("texto,tem,nao_tem", [
    ("onde é o dentista?", "Rua Sete, 100", "não está anotado"),
    ("qual o endereço do dentista?", "Rua Sete, 100", "não está anotado"),
    ("onde vai ser a reunião com o João?", "não está anotado", "Rua"),
    ("o que tem depois do dentista?", "Mercado", "Academia"),
    ("o que eu tenho antes do dentista amanhã?", "Academia", "Mercado"),
    ("o que tenho depois do mercado?", "Nada marcado", "Academia"),
])
def test_responde_da_agenda(texto, tem, nao_tem):
    r = agenda_do_dia.responder(texto, AGORA)
    assert tem in r and nao_tem not in r


@pytest.mark.parametrize("texto", [
    "onde fica Vitória?", "onde é a Torre Eiffel?", "o que tem depois da morte?", "o que vem antes do número 5?", "qual o endereço da prefeitura?",
    "o que tem antes de Cristo na história?", "onde posso comprar pão?",
])
def test_o_que_nao_e_da_agenda_vai_para_o_modelo(texto):
    assert agenda_do_dia.responder(texto, AGORA) is None
