"""O jeito que se fala no dia a dia, sem o modelo: ele está fora do ar aqui.

Na agenda: dentista amanhã às 15h, academia em 2 dias às 7h, reunião com o João na sexta às 10h.
"""
from datetime import datetime, timedelta

import pytest

from app import google_agenda, lembretes, orchestrator
from prova import ambiente as da_prova
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)

FRASES = [
    ("daqui a 40 minutos me avisa pra desligar o forno", "lembrete", "desligar o forno"),
    ("sexta às 15h me lembra de buscar o terno", "lembrete", "buscar o terno"),
    ("hoje à noite me lembra de colocar o lixo pra fora", "lembrete", "lixo"),
    ("me acorda às 5h50", "lembrete", "05:50"),
    ("me chama daqui a 15 minutos", "lembrete", ""),
    ("coloca um alarme pras 7h", "lembrete", "07:00"),
    ("cria um timer de 25 minutos", "lembrete", ""),
    ("despertador amanhã às 6h", "lembrete", "06:00"),
    ("não esquece de me avisar da consulta às 16h", "lembrete", "consulta"),
    ("paguei a conta de luz", "lembrete", "Feito"),
    ("liguei pra vó", "lembrete", "Feito"),
    ("deixa a ração pra sexta", "lembrete", "ração"),
    ("empurra a luz pra sábado às 10h", "lembrete", "luz"),
    ("me lembra de renovar o seguro no mês que vem", "lembrete", "01/"),
    ("como está minha agenda amanhã?", "agenda", "Dentista"),
    ("amanhã tenho o quê?", "agenda", "Dentista"),
    ("agenda de amanhã", "agenda", "Dentista"),
    ("compromissos da semana", "agenda", "Academia"),
    ("como vai ser meu dia hoje?", "agenda", ""),
    ("que horas que é a academia?", "agenda", "07:00"),
    ("a reunião com o João é que dia?", "agenda", "sexta"),
    ("quanto falta pra academia?", "agenda", "Academia"),
    ("minha sexta tá livre?", "agenda", "João"),
    ("não vou poder ir no dentista", "acao_proposta", "Dentista"),
    ("a academia de quinta foi cancelada", "acao_proposta", "Academia"),
    ("cancelaram a reunião com o João", "acao_proposta", "João"),
    ("não vai ter mais academia", "acao_proposta", "Academia"),
    ("cancela tudo que tenho amanhã", "acao_proposta", "Dentista"),
    ("dá pra mudar a academia pra sábado às 10h?", "acao_proposta", "sábado"),
    ("atrasa o dentista em meia hora", "acao_proposta", "15:30"),
    ("adianta a reunião com o João pras 9h", "acao_proposta", "09:00"),
    ("a academia agora é às 8h", "acao_proposta", "08:00"),
    ("o dentista ficou pra sexta às 14h", "acao_proposta", "14:00"),
    ("não vou mais comer doce", None, ""),
    ("o jogo foi cancelado", None, ""),
    ("cancelaram minha série favorita", None, ""),
    ("me chama de Miguel", None, ""),
    ("como foi o seu dia?", None, ""),
    ("paguei a língua", None, ""),
    ("minha vida tá uma bagunça", None, ""),
    ("quanto falta pro Natal?", None, ""),
    ("a semana passada foi difícil", None, ""),
    ("liguei o computador", None, ""),
    ("o que é um timer?", None, ""),
    ("acorda!", None, ""),
    ("dá pra mudar o mundo?", None, ""),
    ("o tempo agora é de chuva", None, ""),
    ("deixa pra lá", None, ""),
    ("comprei um dentista de brinquedo", None, ""),
    ("meu dia foi ótimo", None, ""),
]
# None = é conversa: tem de chegar ao modelo sem criar, mudar nem apagar nada.


@pytest.fixture
def cheio(modelo, monkeypatch):  # noqa: F811
    hora_fixa = datetime(2026, 12, 29, 13, 0).astimezone()

    class Relogio(datetime):
        @classmethod
        def now(cls, tz=None):
            return hora_fixa.astimezone(tz) if tz else hora_fixa.replace(tzinfo=None)

    for modulo in (orchestrator, da_prova):
        monkeypatch.setattr(modulo, "datetime", Relogio)
    monkeypatch.setattr(google_agenda, "conectado", lambda: True)
    monkeypatch.setattr(google_agenda, "listar_eventos", lambda agora, dias=365: [
        e for e in da_prova.eventos_falsos(hora_fixa) if e["fim"] > agora and e["inicio"] < agora + timedelta(days=dias)])
    for nome in ("criar_evento", "apagar_evento", "mover_evento"):
        monkeypatch.setattr(google_agenda, nome, lambda *a: pytest.fail("sem confirmação"))
    for texto in ("pagar a luz amanhã às 10h", "comprar ração", "ligar para a vó hoje às 23h"):
        lembretes.criar_da_frase(texto, hora_fixa)
    modelo["resposta"] = {"conteudo": "conversa", "chamadas": []}
    return hora_fixa


@pytest.mark.parametrize("texto,source,trecho", FRASES)
def test_frase(cheio, texto, source, trecho):
    antes = lembretes.abertos(cheio)
    r = orchestrator.handle_command(texto, "c1")
    if source is None:
        assert r["response"] == "conversa" and lembretes.abertos(cheio) == antes
    else:
        assert r["source"] == source and trecho.lower() in r["response"].lower(), r["response"]
