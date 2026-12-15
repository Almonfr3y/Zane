"""Testes do agendador do resumo de e-mails (sem thread real)."""
from datetime import datetime, timedelta, timezone

import pytest

from app import agendador, config, gmail_imap, resumo_email


def _agora(hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime.now().astimezone().replace(hour=h, minute=m, second=0, microsecond=0)


def _pode(**kw):
    base = dict(agora=_agora("08:00"), horario="06:00", ativo=True, configurado=True,
                ja_tem_ok_hoje=False, ultima_falha=None)
    base.update(kw)
    return agendador.precisa_gerar(**base)


@pytest.mark.parametrize("agora, esperado", [("05:59", False), ("06:00", True), ("08:30", True)])
def test_so_gera_depois_do_horario(agora, esperado):
    assert _pode(agora=_agora(agora)) is esperado


def test_nao_gera_se_ja_tem_resumo_ok_hoje():
    assert _pode(ja_tem_ok_hoje=True) is False


def test_espera_15_min_depois_de_uma_falha():
    agora = _agora("08:00")
    assert _pode(agora=agora, ultima_falha=(agora - timedelta(minutes=14)).astimezone(timezone.utc)) is False
    assert _pode(agora=agora, ultima_falha=(agora - timedelta(minutes=15)).astimezone(timezone.utc)) is True


def test_nao_gera_desativado_ou_sem_gmail():
    assert _pode(ativo=False) is False
    assert _pode(configurado=False) is False


def test_tique_chama_gerar_quando_precisa(monkeypatch, banco_temporario):
    chamadas = []
    monkeypatch.setattr(resumo_email, "gerar", lambda: chamadas.append(1) or {})
    monkeypatch.setattr(gmail_imap, "configurado", lambda: True)
    config.set_setting("resumo_email_ativo", "true")
    config.set_setting("resumo_email_horario", "06:00")
    agendador.tique(_agora("08:00"))
    assert chamadas == [1]
    config.set_setting("resumo_email_ativo", "false")
    agendador.tique(_agora("08:00"))
    assert chamadas == [1]


def test_iniciar_nao_cria_thread_nos_testes(monkeypatch):
    criadas = []
    monkeypatch.setattr(agendador.threading, "Thread", lambda *a, **k: criadas.append(1))
    monkeypatch.setenv("ZANE_AGENDADOR", "0")
    agendador.iniciar()
    assert criadas == []


def test_iniciar_e_idempotente(monkeypatch):
    class Falsa:
        def __init__(self, *a, **k): criadas.append(self)
        def start(self): pass
        def is_alive(self): return True
    criadas = []
    monkeypatch.setattr(agendador, "_thread", None)
    monkeypatch.setattr(agendador.threading, "Thread", Falsa)
    monkeypatch.setenv("ZANE_AGENDADOR", "1")
    agendador.iniciar()
    agendador.iniciar()
    assert len(criadas) == 1
