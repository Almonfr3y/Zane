"""Dia e hora de reuniões escritas no texto do e-mail (app/convite_texto.py)."""
from datetime import datetime, timedelta, timezone

import pytest

from app import convite_texto as ct

BR = timezone(timedelta(hours=-3))
ENVIADO = datetime(2026, 12, 23, 9, 30, tzinfo=BR)  # quarta-feira


def _d(dia, h, m=0, mes=12, ano=2026):
    return datetime(ano, mes, dia, h, m, tzinfo=BR)


@pytest.mark.parametrize("texto,inicio,fim", [
    ("Vamos nos reunir amanhã às 15h?", _d(24, 15), _d(24, 16)),
    ("Reunião quinta às 15:30", _d(24, 15, 30), _d(24, 16, 30)),
    ("Reunião na quinta-feira, 24/12, às 10h30.", _d(24, 10, 30), _d(24, 11, 30)),
    ("Reunião quinta, 07/01, às 9h", _d(7, 9, mes=1, ano=2027), _d(7, 10, mes=1, ano=2027)),
    ("Encontro dia 28 de dezembro das 14h às 15h30", _d(28, 14), _d(28, 15, 30)),
    ("Encontro dia 28/12, 14:00 - 15:00", _d(28, 14), _d(28, 15)),
    ("Encontro dia 28/12 das 14 às 16h", _d(28, 14), _d(28, 16)),
    ("Reunião de 2h na segunda às 10h", _d(28, 10), _d(28, 11)),
    ("Reunião segunda às 10h, com duração de 2h. Responda em até 48h.", _d(28, 10), _d(28, 11)),
    ("Reunião segunda às 10h. Confirme até as 18h.", _d(28, 10), _d(28, 11)),
    ("Café amanhã às 3 da tarde", _d(24, 15), _d(24, 16)),
    ("Meeting tomorrow at 3pm", _d(24, 15), _d(24, 16)),
    ("Meeting on Monday from 10am to 11am", _d(28, 10), _d(28, 11)),
    ("Almoço amanhã ao meio-dia", _d(24, 12), _d(24, 13)),
    ("Reunião amanhã às 3h", _d(24, 15), _d(24, 16)),
    ("Reunião hoje, quarta, às 16h", _d(23, 16), _d(23, 17)),
    ("Reunião terça da semana que vem às 11h", _d(29, 11), _d(29, 12)),
    ("Reunião amanhã às 15h. Repito: amanhã, 15h!", _d(24, 15), _d(24, 16)),
    ("Reunião amanhã às 15h (horário de Brasília)", _d(24, 15), _d(24, 16)),
])
def test_dia_e_hora_claros(texto, inicio, fim):
    assert ct.quando(texto, ENVIADO) == (inicio, fim, None)


@pytest.mark.parametrize("texto,motivo", [
    ("Vamos marcar uma reunião?", ct.SEM_DIA), ("Reunião às 15h", ct.SEM_DIA), ("Reunião amanhã", ct.SEM_HORA),
    ("Reunião dia 31/02 às 10h", ct.SEM_DIA),
    ("Reunião amanhã, responda em 24h", ct.SEM_HORA), ("Reunião amanhã, com 2h de duração", ct.SEM_HORA),
    ("Reunião amanhã. Confirme até as 18h", ct.SEM_HORA),
    ("Pode ser quinta ou sexta às 15h?", ct.VARIOS_DIAS), ("Reunião quinta, 25/12, às 10h", ct.VARIOS_DIAS),
    ("Reunião quinta que vem às 15h", ct.VARIOS_DIAS), ("Reunião dia 28/12 ou 29/12 às 9h", ct.VARIOS_DIAS),
    ("Reunião amanhã às 14h ou às 16h", ct.VARIAS_HORAS), ("Reunião amanhã entre 14h e 16h", ct.VARIAS_HORAS),
    ("Reunião amanhã às 10h EST", ct.OUTRO_FUSO), ("Reunião amanhã às 10h, horário de Londres", ct.OUTRO_FUSO),
    ("Reunião amanhã às 6h", ct.HORA_DUVIDOSA), ("Reunião amanhã das 15h às 14h", ct.HORA_DUVIDOSA),
])
def test_o_que_nao_esta_claro_volta_com_o_motivo(texto, motivo):
    assert ct.quando(texto, ENVIADO) == (None, None, motivo)


def test_amanha_conta_da_data_do_email():
    ontem = ENVIADO - timedelta(days=1)
    assert ct.quando("Reunião amanhã às 15h", ontem)[0] == _d(23, 15)


@pytest.mark.parametrize("citacao", [
    "Em qua., 23 de dez. de 2026 às 10:00, Ana <ana@exemplo.com> escreveu:\n> amanhã às 9h?", "> amanhã às 9h?",
    "On Wed, Dec 23, 2026 at 10:00 AM Ana <ana@exemplo.com> wrote:\nx", "-----Mensagem original-----\nx",
    "De: Ana <ana@exemplo.com>\nEnviado: amanhã às 9h", "-- \nAna\nAtendimento das 8h às 18h"])
def test_respostas_anteriores_e_assinatura_ficam_de_fora(citacao):
    assert ct.sem_citacao("Fechado!\nReunião sexta às 15h.\n\n" + citacao) == "Fechado!\nReunião sexta às 15h."


@pytest.mark.parametrize("texto,parece", [
    ("Vamos nos reunir amanhã?", True), ("Entrevista marcada para sexta", True), ("Meeting tomorrow", True),
    ("Sua fatura vence amanhã", False), ("A reunião de amanhã foi cancelada", False),
    ("Precisamos remarcar a reunião", False), ("A reunião foi adiada para sexta às 15h", False)])
def test_parece_convite(texto, parece):
    assert ct.parece_convite(texto) is parece


@pytest.mark.parametrize("modelo,esperado", [
    ("Reunião do projeto", "Reunião do projeto"), ("Transferir dinheiro", "Projeto novo"), (None, "Projeto novo"), ("", "Projeto novo")])
def test_titulo_so_com_palavras_do_email(modelo, esperado):
    assert ct.titulo(modelo, "Re: RES: Projeto novo", "Vamos fazer a reunião amanhã") == esperado
